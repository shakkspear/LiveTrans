"""Apple PCM streaming, terminal rendering and Whisper final verification."""
from __future__ import annotations

from collections import deque
from difflib import SequenceMatcher
import json
import math
import os
from pathlib import Path
import queue
import re
import select
import shutil
import subprocess
import sys
import threading
import time
import unicodedata
import wave

import numpy as np


def clean_line(text):
    return " ".join(re.sub(r"[\x00-\x1f\x7f-\x9f]", " ", text).split())


def _web():
    main = sys.modules.get("__main__")
    return getattr(main, "WEB", None)


class LiveDisplay:
    """Keep one volatile line below all committed output, including translations."""
    def __init__(self, lock):
        self.lock = lock
        self.partial = ""
        self.partial_start = 0.0
        self.committed_end = 0.0
        self.tty = sys.stdout.isatty()
        import os
        self.color = self.tty and "NO_COLOR" not in os.environ

    def clear(self):
        if self.tty and self.partial:
            sys.stdout.write("\r\033[K")

    def redraw(self):
        if not self.tty or not self.partial:
            return
        # Leave one column unused to avoid terminal auto-wrap at the right edge.
        budget = max(0, shutil.get_terminal_size((80, 24)).columns - 1)
        tail = []
        width = 0
        for char in reversed(self.partial):
            cells = 0 if unicodedata.combining(char) else 2 if unicodedata.east_asian_width(char) in ("W", "F") else 1
            if width + cells > budget:
                break
            tail.append(char)
            width += cells
        text = "".join(reversed(tail))
        sys.stdout.write(("\033[90m" + text + "\033[0m") if self.color else text)
        sys.stdout.flush()

    def update(self, text, start, end):
        with self.lock:
            if end <= self.committed_end + 0.01:
                return
            self.clear()
            self.partial = clean_line(text)
            self.partial_start = start
            self.redraw()
            web = _web()
            if web is not None:
                web.push({"type": "partial", "text": self.partial}, keep=False)

    def finish(self, end, line=None):
        with self.lock:
            self.clear()
            self.committed_end = max(self.committed_end, end)
            if self.partial_start < end + 0.01:
                self.partial = ""
            if line is not None:
                print(line, flush=True)
            self.redraw()

    def permanent(self, line):
        with self.lock:
            self.clear()
            print(line, flush=True)
            self.redraw()

    def close(self):
        with self.lock:
            self.clear()
            self.partial = ""
            sys.stdout.flush()


class AudioRing:
    def __init__(self, rate, seconds=180):
        self.rate = rate
        self.limit = rate * seconds
        self.blocks = deque()
        self.position = 0
        self.lock = threading.Lock()

    def append(self, block):
        with self.lock:
            self.blocks.append((self.position, block))
            self.position += len(block)
            while self.blocks and self.blocks[0][0] + len(self.blocks[0][1]) < self.position - self.limit:
                self.blocks.popleft()

    def slice(self, start, end):
        with self.lock:
            left = max(0, int((start - 0.06) * self.rate))
            # Apple may finalize at a boundary inside continuous speech. Extending
            # past that boundary can transcribe the beginning of the next word.
            right = min(self.position, math.ceil(end * self.rate))
            if not self.blocks or left < self.blocks[0][0]:
                raise RuntimeError("Apple result exceeded the 180-second audio ring")
            pieces = [block[max(0, left - offset):min(len(block), right - offset)]
                      for offset, block in self.blocks if offset < right and offset + len(block) > left]
            return np.concatenate(pieces) if pieces else np.empty(0, dtype=np.float32)


class InputGain:
    """门控自动增益（v0.4.0）：后排离讲台远，问题是声音小、不是噪声多（ClassLive 实测降噪反而丢词），所以只补电平。

    - 只在「像在说话」的帧上更新增益：帧 RMS 高于最近 10 秒底噪（第 10 百分位）×2（+6 dB）；停顿时增益保持不动，
      不会在安静时把底噪越抬越高（门控 AGC 的经典坑：抽吸 / pumping）。
    - 目标：说话段 RMS ≈ −23 dBFS；增益只放大不衰减，上限 +24 dB；上调每秒最多 6 dB，下调立即（防削波）。
    - 每块内线性插值增益，避免拉链噪声；最后按峰值限幅到 0.9。
    Whisper 精校和 Apple 识别吃的是同一份放大后的音频；存的 .wav 录音仍是原始音频。
    """
    TARGET = 10 ** (-23 / 20)
    MAX_GAIN = 10 ** (24 / 20)
    UP_DB_PER_SECOND = 6.0

    def __init__(self, rate):
        self.rate = rate
        self.gain = 1.0
        self.frames = deque(maxlen=int(10 * rate / 480))   # 约 10 秒的帧 RMS
        self.speech = deque(maxlen=int(3 * rate / 480))    # 最近约 3 秒说话帧的能量
        self.max_gain_seen = 1.0

    def process(self, block):
        if not len(block):
            return block
        rms = float(np.sqrt(np.mean(np.square(block, dtype=np.float64))))
        self.frames.append(rms)
        floor = float(np.percentile(self.frames, 10)) if len(self.frames) >= 20 else rms
        target_gain = self.gain
        if rms > max(floor * 2.0, 1e-4) and len(self.frames) >= 20:
            self.speech.append(rms * rms)
            level = float(np.sqrt(np.mean(self.speech)))
            target_gain = min(self.MAX_GAIN, max(1.0, self.TARGET / max(level, 1e-6)))
        seconds = len(block) / self.rate
        if target_gain > self.gain:
            new_gain = min(target_gain, self.gain * 10 ** (self.UP_DB_PER_SECOND * seconds / 20))
        else:
            new_gain = target_gain
        peak = float(np.max(np.abs(block)))
        if peak * new_gain > 0.9:
            new_gain = max(1.0, 0.9 / peak)
        ramp = np.linspace(self.gain, new_gain, len(block), dtype=np.float32)
        self.gain = new_gain
        self.max_gain_seen = max(self.max_gain_seen, new_gain)
        return np.clip(block * ramp, -0.95, 0.95).astype(np.float32)


# Audio-time pause between recognized words. Apple emits its own final first;
# a boundary inside this gap is provisional when the text has a continuation cue.
SENTENCE_PAUSE = 1.05
_WORDS = re.compile(r"[A-Za-z]+(?:['’][A-Za-z]+)?|\d+")
_BACKCHANNEL = re.compile(r"(?:okay|all right|right|yeah|yep|yes|no|well done|so great|so good|thank(?:s| you)|same(?: (?:here|for (?:you|me|us)))?|(?:you|me|us) too)[.!? ]*$", re.I)
_DANGLING_WORD = re.compile(r"\b(?:and|or|but|because|to|of|the|that|with|for|from)\b[.!?]*$", re.I)
_SUBJECT_START = re.compile(r"(?:i|we|you|they|he|she|it|there)(?:'(?:m|re|ve|ll|d|s))?\s+\w", re.I)
_END_PUNCTUATION = ".?!"
_QUESTION_COMPLEMENTS = {
    "from": re.compile(r"\b(?:different|distinct|separate|apart|differ)\?$", re.I),
    "than": re.compile(r"\b(?:more|less|better|worse|higher|lower|earlier|later|faster|slower)\?$", re.I),
    "with": re.compile(r"\b(?:consistent|compatible|associated|familiar|compared)\?$", re.I),
    "to": re.compile(r"\b(?:similar|related|comparable|equivalent|relative)\?$", re.I),
}
_TRAILING_COORDINATOR = re.compile(r"\b(?:and|or|but)[.!?]*$", re.I)



def _overlap_end(left, right, gap):
    left_words = [word.casefold() for word in _WORDS.findall(left)]
    right_words = list(_WORDS.finditer(right))
    right_folded = [word.group().casefold() for word in right_words]
    for count in range(min(len(left_words), len(right_words), 6), 0, -1):
        if left_words[-count:] != right_folded[:count]:
            continue
        if count == 1 and (gap > .20 or not re.match(r"\w+[.!?](?:\s|$)", right)):
            continue
        return right_words[count - 1].end()
    return 0


def continuation_text(previous, following):
    """Rejoin nearby verified English without replacing or reordering words."""
    gap = following["start"] - previous["end"]
    if (gap < -.12 or gap > SENTENCE_PAUSE + 1e-6
            or previous["scope"] != following["scope"]
            or previous["end"] - previous["start"] >= 24):
        return None
    left, right = previous["english"], following["english"]
    if not left or not right or _BACKCHANNEL.fullmatch(left) or _BACKCHANNEL.fullmatch(right):
        return None

    if left.endswith("?"):
        first = right.split(maxsplit=1)[0].casefold()
        complement = _QUESTION_COMPLEMENTS.get(first)
        if complement and complement.search(left) and not re.search(r"[.!?]\s", right):
            return left[:-1] + " " + right[0].lower() + right[1:].rstrip(_END_PUNCTUATION) + "?"
    if gap > .40 and right[0].isupper() and _SUBJECT_START.match(right) and _TRAILING_COORDINATOR.search(left):
        return None

    # 小写开头是最强的续句信号，但问句后、或句号后跟「主语＋谓语」的新分句不算。
    lower = (right[0].islower() and not left.endswith("?")
             and not (left[-1] in ".!" and _SUBJECT_START.match(right)))
    # 只有逗号/冒号/破折号或悬空功能词结尾才算「话没说完」；单纯缺句末标点或省略号不算
    # （Apple 常漏标点，讲者也常说半句就换话题）。
    open_end = left[-1] in ",:;—-" or (not left.endswith("?") and _DANGLING_WORD.search(left) is not None)
    overlap = _overlap_end(left, right, gap)
    if not (lower or open_end or overlap):
        return None

    if lower:
        left = left.rstrip(_END_PUNCTUATION)
    if overlap:
        # Drop the repeated words and an identical separator. Keep the original spacing
        # and punctuation of the remaining text.
        tail = right[overlap:]
        if left and left[-1] in ".!?,:;…":
            tail = tail.removeprefix(left[-1])
        return left + tail
    return f"{left} {right}"


def preserve_apple_fragment(apple, whisper, segments, terms=()):
    """Protect narrow, meaning-changing disagreements when Whisper's evidence is weak."""
    if not apple or not whisper or not any(
        segment.get("avg_logprob", 0) <= -0.45 or segment.get("no_speech_prob", 0) >= 0.25
        or segment.get("compression_ratio", 0) >= 2.1 for segment in segments
    ):
        return whisper

    if terms:
        from glossary import contains
        gains = any(contains(whisper, term) and not contains(apple, term) for term in terms)
        if gains:
            return whisper
        if any(contains(apple, term) and not contains(whisper, term) for term in terms):
            return apple

    original_whisper = whisper
    old, new = list(_WORDS.finditer(apple)), list(_WORDS.finditer(whisper))
    old_words = [word.group().casefold().replace("’", "'") for word in old]
    new_words = [word.group().casefold().replace("’", "'") for word in new]
    edits = SequenceMatcher(None, old_words, new_words, autojunk=False).get_opcodes()
    for action, i, j, a, b in reversed(edits):
        if action != "replace" or b != a + 1:
            continue
        replacement = new[a].group()
        contracted_phrase = j == i + 2 and "'" in old_words[i] and any(c.isupper() for c in replacement[1:])
        adverb_suffix = j == i + 1 and len(new_words[a]) >= 4 and old_words[i] == new_words[a] + "ly"
        if contracted_phrase or adverb_suffix:
            # Preserve the punctuation from Apple when this is the end of the fragment.
            start = new[a].start()
            end = len(whisper) if b == len(new) else new[a].end()
            original_end = len(apple) if j == len(old) and b == len(new) else old[j - 1].end()
            whisper = whisper[:start] + apple[old[i].start():original_end] + whisper[end:]
    if whisper != original_whisper and [word.casefold().replace("’", "'") for word in _WORDS.findall(whisper)] == old_words:
        return apple
    return whisper


class ApplePipeline:
    def __init__(self, api, args, translator, archive, errors, stats):
        self.api = api
        self.args = args
        self.translator = translator
        self.archive = archive
        self.errors = errors
        self.stats = stats
        self.display = LiveDisplay(api.PRINT_LOCK)
        archive.display = self.display
        self.ring = AudioRing(api.RATE)
        self.process = None
        self.input_closed = threading.Event()
        self.shutdown_lock = threading.Lock()
        self.finals = queue.Queue()
        self.started = 0.0
        self.first_partial = False
        from session import load_config
        import glossary
        settings = load_config()
        # 默认关：评测里单开增益测不出好处（Apple 和 Whisper 本身对电平不敏感，数字放大也不改信噪比），
        # 留着给 config 里 "input_gain": "auto" 手动打开。
        self.gain = InputGain(api.RATE) if settings.get("input_gain", "off") == "auto" else None
        self.terms = glossary.load(getattr(args, "glossary_path", None))
        self.selector = glossary.Selector(self.terms) if self.terms else None
        self.prompted = 0

    def metric(self, kind, **values):
        self.api.diag("STREAM " + json.dumps(dict(event=kind, wall=round(time.perf_counter() - self.started, 4), **values), ensure_ascii=False))

    def stop_helper(self):
        # Either the reader or the audio writer can observe a helper failure first.
        with self.shutdown_lock:
            if self.process is None or self.process.poll() is not None:
                return
            self.process.terminate()
            try:
                self.process.wait(timeout=2)
            except subprocess.TimeoutExpired:
                self.process.kill()
                self.process.wait(timeout=2)

    def worker(self, ready):
        api = self.api
        reader = stderr = None
        try:
            asr = api.WhisperASR()
            helper = Path(os.environ.get("LIVETRANS_APPLE_HELPER", str(Path(__file__).parent / "apple_asr/apple-asr")))
            # Apple SpeechAnalyzer locale follows the lecture language (ja-JP assets are installed by the installer).
            locale = ["--locale", "ja-JP"] if api.SOURCE == "ja" else []
            if self.terms:
                import glossary, tempfile
                strings = glossary.apple_strings(self.terms)
                context = tempfile.NamedTemporaryFile("w", suffix=".txt", prefix="livetrans-terms-", delete=False, encoding="utf-8")
                with context:
                    context.write("\n".join(strings) + "\n")
                self.context_file = context.name
                locale += ["--context-file", context.name]
                api.diag(f"术语表：{len(self.terms)} 个（{getattr(self.args, 'glossary_path', '')}），给 Apple {len(strings)} 个")
            self.process = subprocess.Popen([str(helper)] + locale, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                            stderr=subprocess.PIPE, bufsize=0, start_new_session=True)
            handshake = queue.Queue()

            def read_errors():
                for line in self.process.stderr:
                    api.diag("Apple " + line.decode(errors="replace").rstrip())

            def read_results():
                initialized = False
                last_final_end = -1.0
                final_sequence = 0
                try:
                    for line in self.process.stdout:
                        event = json.loads(line)
                        kind = event.get("type")
                        if kind == "ready":
                            initialized = True
                            api.diag(f"Apple backend={event['backend']} PCM=16k/mono/int16")
                            handshake.put(True)
                            continue
                        if kind not in ("partial", "final"):
                            continue
                        start, end = float(event["start"]), float(event["end"])
                        if not (math.isfinite(start) and math.isfinite(end) and 0 <= start <= end):
                            raise ValueError("Invalid Apple timestamps")
                        event["text"] = clean_line(event["text"])
                        if not event["text"]:
                            continue
                        if kind == "partial":
                            self.display.update(event["text"], start, end)
                            if not self.first_partial:
                                self.first_partial = True
                                self.metric("first_partial", start=start, end=end)
                        elif end > last_final_end + 0.01:
                            last_final_end = end
                            final_sequence += 1
                            event["id"] = f"apple-{final_sequence}"
                            # Commit on receipt, before audio extraction or queued Whisper work.
                            event["scope"] = self.archive.preview_english(start, event["text"], event["id"], end=end)
                            try:
                                event["audio"] = self.ring.slice(start, end)
                            except Exception:
                                self.archive.discard_english(event["id"], preserve=True)
                                raise
                            event["received"] = time.perf_counter()
                            self.metric("apple_final", start=start, end=end, pending=self.finals.qsize())
                            self.finals.put(event)
                except Exception as exc:
                    self.errors.append(f"Apple 输出失败：{type(exc).__name__}: {exc}")
                    api.diag(self.errors[-1])
                    self.args.stop.set()
                finally:
                    if not initialized:
                        handshake.put(False)
                    elif not self.input_closed.is_set() and not self.args.stop.is_set():
                        # No further writes may arrive while paused to expose a broken pipe.
                        self.errors.append("Apple 识别进程在音频输入结束前意外停止")
                        self.args.stop.set()
                    self.finals.put(api.STOP)

            stderr = threading.Thread(target=read_errors, name="apple-diagnostics")
            reader = threading.Thread(target=read_results, name="apple-results")
            stderr.start()
            reader.start()
            try:
                initialized = handshake.get(timeout=30)
            except queue.Empty:
                initialized = False
            if not initialized:
                raise RuntimeError("Apple ASR 启动失败或需要系统权限，详见 .log")
            ready.set()
            self.verify_and_translate(asr)
        except Exception as exc:
            self.errors.append(f"Apple 流式识别失败：{type(exc).__name__}: {exc}")
            api.diag(self.errors[-1])
            self.args.stop.set()
        finally:
            ready.set()
            if self.process:
                self.stop_helper()
                if reader:
                    reader.join()
                if stderr:
                    stderr.join()
                self.process.stdout.close()
                self.process.stderr.close()
                if self.process.stdin and not self.process.stdin.closed:
                    self.process.stdin.close()
            self.display.close()
            if getattr(self, "context_file", None):
                Path(self.context_file).unlink(missing_ok=True)
            if self.gain:
                api.diag(f"自动增益：本节最大 +{20 * math.log10(self.gain.max_gain_seen):.1f} dB")
            if self.selector:
                api.diag(f"术语提示：{self.prompted} 句用了 Whisper 术语提示")

    def feed(self, raw):
        api = self.api
        wav = wav_file = None
        self.started = time.perf_counter()
        self.metric("capture_start", speed=self.args.file_speed)
        first_block = True
        try:
            if self.args.save_audio:
                audio_path = self.archive.path.with_suffix(".wav")
                if audio_path.exists():
                    audio_path = self.archive.path.with_name(self.archive.path.stem + "-" + self.archive.run[:8] + ".wav")
                wav_file = audio_path.open("xb")
                wav = wave.open(wav_file, "wb")
                wav.setnchannels(1)
                wav.setsampwidth(2)
                wav.setframerate(api.RATE)
            while True:
                block = raw.get()
                if block is api.STOP:
                    break
                if block is api.RESET:
                    continue
                if first_block:
                    # A stuck reader can fill the pipe before we reach the end-of-input wait.
                    os.set_blocking(self.process.stdin.fileno(), False)
                    self.metric("first_audio", duration=len(block) / api.RATE)
                    first_block = False
                if wav:
                    # 录音存原始音频（增益前），课后回听和重新识别都以原声为准。
                    wav.writeframes((np.clip(block, -1, 1) * 32767).astype("<i2").tobytes())
                if self.gain:
                    block = self.gain.process(block)
                self.ring.append(block)
                pcm = (np.clip(block, -1, 1) * 32767).astype("<i2").tobytes()
                # FileIO on a pipe may write fewer bytes than requested.
                remaining = memoryview(pcm)
                while remaining:
                    count = self.process.stdin.write(remaining)
                    if count is None:
                        _, writable, _ = select.select([], [self.process.stdin], [], 8 if api.QUIT_REQUESTED else 30)
                        if not writable:
                            raise TimeoutError("Apple PCM pipe stalled")
                        continue
                    if not count:
                        raise BrokenPipeError("Apple PCM pipe closed")
                    remaining = remaining[count:]
            self.metric("input_end", audio_end=self.ring.position / api.RATE)
            self.input_closed.set()
            self.process.stdin.close()
            try:
                # On App quit the last partial is less important than finishing the save quickly.
                limit = 8 if api.QUIT_REQUESTED else 30
                code = self.process.wait(timeout=limit)
            except subprocess.TimeoutExpired:
                raise RuntimeError(f"Apple 结束输入后 {limit} 秒未完成") from None
            if code:
                raise RuntimeError(f"Apple helper exited {code}")
        except Exception as exc:
            self.errors.append(f"Apple 音频输入失败：{type(exc).__name__}: {exc}")
            self.args.stop.set()
            self.stop_helper()
            api.diag(self.errors[-1])
        finally:
            if wav:
                wav.close()
            if wav_file:
                wav_file.close()

    def verify_and_translate(self, asr):
        api = self.api
        jobs = queue.Queue()
        context = deque(maxlen=3)

        def translate():
            while True:
                event = jobs.get()
                if event is api.STOP:
                    return
                with self.archive.lock:
                    recent = event.pop("context")
                    if event.get("superseded") or api.drain_expired():
                        continue
                    history = [(line["english"], line.get("translation", ""))
                               for line in recent if line["scope"][1] == event["scope"][1]]
                requested = time.perf_counter()
                try:
                    chinese = api.translate_for(self.translator, event["english"],
                                                [line["english"] for line in recent], event["scope"][1], history)
                except Exception as exc:
                    api.diag(f"翻译失败，保留原文：{type(exc).__name__}: {exc}")
                    chinese = api.FAILED
                finally:
                    self.metric("translation_timing", id=event["id"], start=event["start"], end=event["end"],
                                queue_seconds=round(requested - event["queued_at"], 4),
                                request_seconds=round(time.perf_counter() - requested, 4))
                try:
                    with self.archive.lock:
                        # A continuation can arrive while the previous request is in flight.
                        if event.get("superseded"):
                            continue
                        if chinese == api.FAILED:
                            self.stats["translation_failures"] += 1
                        self.archive.append(event["start"], event["english"], chinese, web_key=event["id"])
                        event["translation"] = chinese
                        self.metric("chinese", start=event["start"], end=event["end"])
                except Exception as exc:
                    self.errors.append(f"写存档失败：{exc}")
                    api.diag(self.errors[-1])

        translation = threading.Thread(target=translate, name="apple-translation")
        translation.start()
        last_asr = 0.0
        try:
            while True:
                event = self.finals.get()
                if event is api.STOP:
                    return
                begin = time.perf_counter()
                committed = False
                preserve = False
                rejected = []
                def discarded(reason, **details):
                    self.metric("asr_discard", id=event["id"], start=event["start"], end=event["end"],
                                reason=reason, **details)
                try:
                    gate_only = not api.WHISPER_REFINE
                    backlog = gate_only or (begin - event["received"] > 2 or self.finals.qsize() >= 2 or (last_asr > 3 and self.finals.qsize() > 0)
                               or api.QUIT_REQUESTED)
                    if len(event["audio"]) < api.RATE * 0.2:
                        discarded("short_audio", samples=len(event["audio"]), minimum_samples=int(api.RATE * 0.2))
                        self.display.finish(event["end"])
                        continue
                    language_started = time.perf_counter()
                    probabilities = asr.detect_language(event["audio"])
                    self.metric("language_timing", id=event["id"], start=event["start"],
                                seconds=round(time.perf_counter() - language_started, 4))
                    src = api.SOURCE
                    allowed = api.source_allowed(probabilities, src)
                    language = max(probabilities, key=probabilities.get) if isinstance(probabilities, dict) else probabilities
                    if not allowed:
                        discarded("language_gate", **api.language_scores(probabilities, src))
                        self.display.finish(event["end"])
                        continue
                    if backlog:
                        text = api.filter_asr({"segments": [{"text": event["text"]}]}, src, rejected=rejected)
                        if not gate_only:
                            api.diag("Whisper 积压，保留语种检查，使用 Apple final 英文")
                    else:
                        prompt = None
                        if self.selector and src == "en":
                            import glossary
                            prompt = glossary.whisper_prompt(self.selector.pick(event["text"]))
                            self.prompted += prompt is not None
                        decode_started = time.perf_counter()
                        result = asr.recognize(event["audio"], language=None, prompt=prompt)
                        passes = 1
                        if result.get("language") != src:
                            result = asr.recognize(event["audio"], language=src, prompt=prompt)
                            passes += 1
                        self.metric("decode_timing", id=event["id"], start=event["start"],
                                    seconds=round(time.perf_counter() - decode_started, 4), passes=passes)
                        text = api.filter_asr(result, src, rejected=rejected)
                        if src == "en" and re.search(r"[\u4e00-\u9fff\u3040-\u30ff\uac00-\ud7af]", result.get("text", "")):
                            language = "zh"
                    self.stats["asr"] += 1
                    last_asr = time.perf_counter() - begin
                    self.metric("whisper", start=event["start"], end=event["end"], language=language,
                                seconds=round(last_asr, 4), fallback=backlog)
                    if (language != "ja") if src == "ja" else (language in ("zh", "yue", "ja", "ko")):
                        api.diag(f"ASR #{self.stats['asr']} 语种={language} → 不是授课语言（{src}），已屏蔽")
                        discarded("language_gate", result_language=language, **api.language_scores(probabilities, src))
                        self.display.finish(event["end"])
                        continue
                    if not text:
                        discarded(rejected[0]["reason"] if rejected else "empty_result", segments=rejected,
                                  **api.language_scores(probabilities, src))
                        self.display.finish(event["end"])
                        continue
                    if not backlog and src == "en":
                        protected = preserve_apple_fragment(api.filter_asr({"segments": [{"text": event["text"]}]}, src),
                                                            text, result.get("segments", []), self.terms)
                        if protected != text:
                            self.metric("apple_protected", start=event["start"], end=event["end"])
                            text = protected
                    # Verified English and the first translation job stay on the existing fast path.
                    self.display.finish(event["end"])
                    event["english"] = text
                    if self.selector:
                        self.selector.remember(text)
                    previous = context[-1] if context and src == "en" else None
                    joined = continuation_text(previous, event) if previous else None
                    with self.archive.lock:
                        if joined:
                            self.archive.merge_english(previous, event, joined)
                            previous["superseded"] = True
                            context.pop()
                            self.metric("continuation", start=previous["start"], end=event["end"],
                                        joined_start=event["start"], kept_id=previous["id"], removed_id=event["id"])
                            event = {**event, "id": previous["id"], "start": previous["start"],
                                     "english": joined}
                        else:
                            self.archive.show_english(event["start"], text, web_key=event["id"], end=event["end"])
                        committed = True
                    self.metric("english", start=event["start"], end=event["end"])
                    event.pop("audio", None)
                    event["context"] = list(context)
                    event["queued_at"] = time.perf_counter()
                    jobs.put(event)
                    context.append(event)
                except Exception as exc:
                    preserve = True
                    if not committed:
                        discarded("verification_error", exception=type(exc).__name__, preserved=True)
                    self.errors.append(f"本段校正失败（{event['start']:.2f}s）：{type(exc).__name__}: {exc}")
                    api.diag(self.errors[-1])
                    self.display.finish(event["end"])
                finally:
                    # Covers short audio, language/filter rejection and correction errors.
                    if not committed:
                        self.archive.discard_english(event["id"], preserve=preserve)
        finally:
            jobs.put(api.STOP)
            translation.join()
