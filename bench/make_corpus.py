"""生成评测录音：macOS `say` 合成讲稿（只写文件，不外放）→ 模拟教室声学 → 每个座位一条长录音。

模拟的东西（全部合成，固定随机种子，可复现）：
- 混响：指数衰减噪声当房间冲激响应（RT60），直达声/混响声比（DRR）随座位变远而变小；
- 距离：越往后语音越小（电脑麦克风离讲台越远）；
- 噪声：同学闲聊（另几个 TTS 声音念闲聊句、加重混响）、空调粉噪声、自己笔记本的键盘声、麦克风底噪。
局限：TTS 比真人清楚、语速均匀，所以这里的绝对错误率会比真课低；它只适合做「同一把尺子下的前后对比」。

用法：python make_corpus.py            （输出到 bench/.cache/audio/）
"""
from __future__ import annotations

import json
import subprocess
import sys
import wave
from pathlib import Path

import numpy as np
from scipy.signal import fftconvolve, butter, sosfilt

RATE = 16000
HERE = Path(__file__).resolve().parent
CACHE = HERE / ".cache"
TTS = CACHE / "tts"
OUT = CACHE / "audio"

# 座位 → 声学参数。speech_dbfs 是语音段（不含停顿）的 RMS 电平。
CONDITIONS = {
    "front":  dict(speech_dbfs=-24, rt60=0.40, drr_db=8,  babble_snr=22, hvac_snr=32),
    "middle": dict(speech_dbfs=-32, rt60=0.60, drr_db=0,  babble_snr=12, hvac_snr=26),
    "back":   dict(speech_dbfs=-40, rt60=0.85, drr_db=-5, babble_snr=6,  hvac_snr=20),
}
KEYBOARD_PEAK_DBFS = -30   # 自己的笔记本键盘就在麦克风旁边，跟座位无关
MIC_FLOOR_DBFS = -72
GAP_SECONDS = 3.0
LEAD_SECONDS = 2.0


def db(x):
    return 10 ** (x / 20)


def read_wav(path):
    with wave.open(str(path)) as w:
        assert w.getframerate() == RATE and w.getnchannels() == 1 and w.getsampwidth() == 2, path
        return np.frombuffer(w.readframes(w.getnframes()), "<i2").astype(np.float32) / 32768


def write_wav(path, audio):
    path.parent.mkdir(parents=True, exist_ok=True)
    pcm = (np.clip(audio, -1, 1) * 32767).astype("<i2")
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(RATE)
        w.writeframes(pcm.tobytes())


def tts(text, voice, name):
    """`say -o` 只写文件，不经过扬声器。"""
    path = TTS / f"{name}.wav"
    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        subprocess.run(["say", "-v", voice, "-r", "165", "-o", str(path), "--data-format=LEI16@16000", text], check=True)
    return read_wav(path)


def active_rms(x, frame=480):
    """语音段 RMS：取能量最高的 60% 帧，排除停顿。"""
    n = len(x) // frame
    energies = np.sort((x[: n * frame].reshape(n, frame) ** 2).mean(1))
    top = energies[int(n * 0.4):]
    return float(np.sqrt(top.mean())) if len(top) else 1e-9


def room_ir(rng, rt60, drr_db):
    length = int(RATE * min(1.6, rt60 * 1.5))
    t = np.arange(length) / RATE
    tail = rng.standard_normal(length) * np.exp(-6.908 * t / rt60)
    tail[: int(0.004 * RATE)] = 0  # 早期反射前的空隙
    tail = sosfilt(butter(2, 5000, "low", fs=RATE, output="sos"), tail)
    ir = np.zeros(length)
    ir[0] = 1.0
    tail *= np.sqrt(1.0 / (np.sum(tail ** 2) * db(drr_db) ** 2))
    return ir + tail


def pink(rng, n):
    spectrum = np.fft.rfft(rng.standard_normal(n))
    f = np.fft.rfftfreq(n, 1 / RATE)
    f[0] = f[1]
    out = np.fft.irfft(spectrum / np.sqrt(f), n)
    out = sosfilt(butter(2, [40, 4000], "band", fs=RATE, output="sos"), out)
    return out / (np.sqrt(np.mean(out ** 2)) + 1e-12)


def keyboard(rng, n):
    """打字串：每串 2–6 秒、每秒约 6 键，覆盖约 15% 的时间。"""
    out = np.zeros(n)
    hp = butter(2, 1500, "high", fs=RATE, output="sos")
    click_len = int(0.012 * RATE)
    env = np.exp(-np.arange(click_len) / (0.0025 * RATE))
    pos = int(rng.uniform(5, 20) * RATE)
    while pos < n:
        burst_end = pos + int(rng.uniform(2, 6) * RATE)
        while pos < min(burst_end, n - click_len):
            click = sosfilt(hp, rng.standard_normal(click_len)) * env * rng.uniform(0.5, 1.0)
            out[pos:pos + click_len] += click
            pos += int(rng.uniform(0.08, 0.3) * RATE)
        pos = burst_end + int(rng.uniform(10, 30) * RATE)
    peak = np.max(np.abs(out)) or 1
    return out / peak * db(KEYBOARD_PEAK_DBFS)


def babble_track(rng, corpus, n):
    """4 路闲聊叠在一起，各自随机起点循环。"""
    voices = corpus["babble_voices"]
    streams = []
    for v_i, voice in enumerate(voices[:4]):
        pieces = []
        for s_i, sentence in enumerate(corpus["babble"]):
            pieces.append(tts(sentence, voice, f"babble_{v_i}_{s_i}"))
            pieces.append(np.zeros(int(RATE * rng.uniform(0.3, 1.2)), np.float32))
        loop = np.concatenate(pieces)
        loop = loop / (active_rms(loop) + 1e-12)
        reps = int(np.ceil((n + len(loop)) / len(loop)))
        tiled = np.tile(loop, reps)
        start = rng.integers(0, len(loop))
        streams.append(tiled[start:start + n])
    babble = np.sum(streams, axis=0)
    babble = fftconvolve(babble, room_ir(rng, 0.9, -8))[:n]
    return babble / (np.sqrt(np.mean(babble ** 2)) + 1e-12)


def main():
    corpus = json.loads((HERE / "corpus.json").read_text())
    lectures = corpus["lectures"]
    clean = [tts(lec["text"], lec["voice"], lec["id"]) for lec in lectures]
    manifest = {"rate": RATE, "conditions": {}, "lectures": [lec["id"] for lec in lectures]}
    for c_i, (name, p) in enumerate(CONDITIONS.items()):
        rng = np.random.default_rng(20261118 + c_i)
        parts, spans, cursor = [np.zeros(int(LEAD_SECONDS * RATE))], [], LEAD_SECONDS * RATE
        for lec, dry in zip(lectures, clean):
            wet = fftconvolve(dry, room_ir(rng, p["rt60"], p["drr_db"]))[: len(dry) + int(0.5 * RATE)]
            wet = wet / active_rms(dry) * db(p["speech_dbfs"])  # 以干声电平定标，混响能量另算
            spans.append({"id": lec["id"], "start": cursor / RATE, "end": (cursor + len(dry)) / RATE})
            parts += [wet, np.zeros(int(GAP_SECONDS * RATE) - int(0.5 * RATE))]
            cursor += len(wet) + int(GAP_SECONDS * RATE) - int(0.5 * RATE)
        speech = np.concatenate(parts)
        n = len(speech)
        speech_level = db(p["speech_dbfs"])
        mix = (speech
               + babble_track(rng, corpus, n) * speech_level * db(-p["babble_snr"])
               + pink(rng, n) * speech_level * db(-p["hvac_snr"])
               + keyboard(rng, n)
               + rng.standard_normal(n) * db(MIC_FLOOR_DBFS))
        peak = np.max(np.abs(mix))
        if peak > 0.99:
            raise SystemExit(f"{name} 会削波（峰值 {peak:.2f}），调低电平")
        path = OUT / f"{name}.wav"
        write_wav(path, mix)
        manifest["conditions"][name] = {"file": str(path.relative_to(HERE)), "params": p, "spans": spans,
                                        "seconds": round(n / RATE, 2)}
        print(f"{name}: {n / RATE:.1f}s  峰值 {20 * np.log10(peak):.1f} dBFS → {path}")
    (CACHE / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    sys.exit(main())
