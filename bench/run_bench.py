"""把评测录音按真实速度喂给 LiveTrans 全流程（Apple 流式 → Whisper 精校 → Claude 翻译），存下 .jsonl。

用法：
  python run_bench.py LABEL [--src 源码目录] [--helper apple-asr 路径] [--cond front,middle,back]
                     [--config-json '{"input_gain": "auto"}'] [--glossary 术语表.txt 或 auto]
  LABEL 是这次跑的名字（结果在 .cache/runs/LABEL/）。--src 默认是仓库里的 src/。
  --glossary auto：每段录音用 corpus.json 里的 slide_terms（模拟「课件术语表」）。

全程不开网页、不开悬浮窗、不碰他的个人配置（用临时 config.json）。按 1 倍速喂，因为 Whisper 积压时会退回
Apple 原文，这是真实上课时的行为，加速会让结果失真。
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parent
APP = Path.home() / "Library/Application Support/实时翻译"
PYTHON = APP / ".venv/bin/python"


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("label")
    parser.add_argument("--src", type=Path, default=REPO / "src")
    parser.add_argument("--helper", type=Path, default=REPO / "native/apple_asr/apple-asr")
    parser.add_argument("--cond", default="front,middle,back")
    parser.add_argument("--python", type=Path, default=PYTHON,
                        help="Python of the install to run (e.g. an Intel/x86_64 test install)")
    parser.add_argument("--config-json", default="{}")
    parser.add_argument("--glossary", default=None)
    parser.add_argument("--engine", default="claude")
    parser.add_argument("--audio-dir", type=Path, default=None,
                        help="换一套同名录音（比如整体 +0.5 dB 的扰动版，用来量「音频稍一变、结果漂多少」的噪声带）")
    args = parser.parse_args()

    manifest = json.loads((HERE / ".cache/manifest.json").read_text())
    out = HERE / ".cache/runs" / args.label
    out.mkdir(parents=True, exist_ok=True)
    config = {"target": "zh-Hans", "ui_lang": "zh-Hans", "source": "en", "overlay": False,
              **json.loads(args.config_json)}
    glossary_file = None
    if args.glossary == "auto":
        corpus = json.loads((HERE / "corpus.json").read_text())
        terms = sorted({t for lec in corpus["lectures"] for t in lec["slide_terms"]}, key=str.lower)
        glossary_file = out / "glossary.txt"
        glossary_file.write_text("\n".join(terms) + "\n")
    elif args.glossary:
        glossary_file = Path(args.glossary).resolve()
    if glossary_file:
        config["glossary_file"] = str(glossary_file)
    config_path = out / "config.json"
    config_path.write_text(json.dumps(config, ensure_ascii=False, indent=1))
    (out / "run.json").write_text(json.dumps({"label": args.label, "src": str(args.src), "helper": str(args.helper), "python": str(args.python),
                                              "audio_dir": str(args.audio_dir or ""),
                                              "config": config, "started": time.strftime("%Y-%m-%d %H:%M:%S")},
                                             ensure_ascii=False, indent=1))
    env = {**os.environ, "LIVETRANS_CONFIG": str(config_path), "LIVETRANS_APPLE_HELPER": str(args.helper),
           "NO_COLOR": "1", "PYTHONDONTWRITEBYTECODE": "1"}
    for cond in args.cond.split(","):
        audio = HERE / manifest["conditions"][cond]["file"]
        if args.audio_dir:
            audio = args.audio_dir / audio.name
        folder = out / cond
        folder.mkdir(exist_ok=True)
        for old in folder.glob("*"):
            old.unlink()
        cmd = [str(args.python), "-B", str(args.src / "livetrans.py"), "--input-file", str(audio), "--file-speed", "1",
               "--no-web", "--engine", args.engine, "--source", "en", "--target", "zh-Hans",
               "--title", f"bench-{cond}", "--archive-dir", str(folder)]
        if glossary_file:
            cmd += ["--glossary", str(glossary_file)]
        started = time.time()
        with (folder / "stdout.txt").open("w") as log:
            code = subprocess.run(cmd, env=env, stdout=log, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL).returncode
        print(f"{args.label}/{cond}: exit {code}, {time.time() - started:.0f}s", flush=True)
        if code:
            return code
    return 0


if __name__ == "__main__":
    sys.exit(main())
