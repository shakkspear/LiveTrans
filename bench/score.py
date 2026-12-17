"""给一次评测打分，或比较两次。

  python score.py LABEL                 单次：每个座位的 WER、术语命中率、漏句、术语误报
  python score.py BASE NEW [BASE2]      比较：NEW 相对 BASE 的配对差 + 自助法 95% 置信区间
                                        给了 BASE2（同配置重跑）时，再报两次基线之间的差当「噪声带」

口径：
- WER（词错误率）= (替换+删除+插入)/标准答案词数，用编辑距离（Levenshtein）对齐，不用 difflib
  （ClassLive 实测 difflib 会高估 13–31 个百分点）。
- 先做对称归一化：小写、去标点、连字符变空格、数字转英文词、英美拼写归一（haem→hem、-ise→-ize 等），
  标准答案和识别结果走同一个函数。
- 只算「最终」＝存档里看到的那版（Whisper 精校/续句合并后）。不单算 Apple 原文：续句合并会改写 .jsonl，
  被合并句子的 Apple 原文不再保留，算出来会虚高。
- 术语命中率 = Σ min(识别里出现次数, 答案里出现次数) / Σ 答案里出现次数。
- 术语误报：课件术语表里有、但这段根本没讲的词，却出现在识别结果里（术语表最怕的副作用）。
- 判定：两次配置的差，95% 置信区间跨过 0，或者落在两次基线之间的差（噪声带）以内 → 「测不出」。
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
RUNS = HERE / ".cache/runs"

ONES = "zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen".split()
TENS = "_ _ twenty thirty forty fifty sixty seventy eighty ninety".split()


def number_words(n: int) -> str:
    if n < 20:
        return ONES[n]
    if n < 100:
        return TENS[n // 10] + ("" if n % 10 == 0 else " " + ONES[n % 10])
    if n < 1000:
        rest = n % 100
        return ONES[n // 100] + " hundred" + ("" if rest == 0 else " " + number_words(rest))
    if n < 1000000:
        rest = n % 1000
        return number_words(n // 1000) + " thousand" + ("" if rest == 0 else " " + number_words(rest))
    return str(n)


def spell(word: str) -> str:
    """英美/澳拼写归一，只用于比较。两边同一规则，碰撞无害。"""
    w = word
    w = w.replace("ae", "e").replace("oe", "e")
    w = re.sub(r"is(e|ed|es|er|ers|ing|ation|ations)$", r"iz\1", w)
    w = re.sub(r"yse$", "yze", w)
    w = re.sub(r"our$", "or", w)
    w = re.sub(r"tre$", "ter", w)
    w = re.sub(r"ll(ed|ing)$", r"l\1", w)
    return w


ALIASES = {"ok": "okay", "alright": "all right", "mg": "milligrams", "percent": "percent", "%": " percent"}


def normalize(text: str) -> list[str]:
    t = text.lower().replace("’", "'")
    t = t.replace("%", " percent ")
    t = re.sub(r"(\d+)\.(\d+)", lambda m: f"{number_words(int(m.group(1)))} point {' '.join(ONES[int(d)] for d in m.group(2))}", t)
    t = re.sub(r"(?<![a-z0-9])(\d{1,6})(?![a-z0-9])", lambda m: number_words(int(m.group(1))), t)
    t = re.sub(r"[-–—/]", " ", t)
    t = re.sub(r"[^a-z0-9' ]", " ", t)
    words = []
    for w in t.split():
        w = w.strip("'")
        if w.endswith("'s"):
            w = w[:-2]
        if not w:
            continue
        w = ALIASES.get(w, w)
        words.extend(spell(x) for x in w.split())
    return words


def edit_ops(ref: list[str], hyp: list[str]):
    """返回 (替换, 删除, 插入)。"""
    n, m = len(ref), len(hyp)
    d = np.zeros((n + 1, m + 1), dtype=np.int32)
    d[:, 0] = np.arange(n + 1)
    d[0, :] = np.arange(m + 1)
    for i in range(1, n + 1):
        for j in range(1, m + 1):
            d[i, j] = min(d[i - 1, j] + 1, d[i, j - 1] + 1, d[i - 1, j - 1] + (ref[i - 1] != hyp[j - 1]))
    i, j, s, dl, ins = n, m, 0, 0, 0
    while i or j:
        if i and j and d[i, j] == d[i - 1, j - 1] + (ref[i - 1] != hyp[j - 1]):
            s += ref[i - 1] != hyp[j - 1]
            i, j = i - 1, j - 1
        elif i and d[i, j] == d[i - 1, j] + 1:
            dl += 1
            i -= 1
        else:
            ins += 1
            j -= 1
    return s, dl, ins


def entries(path: Path):
    """按 session.Journal.entries() 的规则重放：final/en 覆盖、discard 删除。另记 Apple 原始 final。"""
    rows, apple = {}, {}
    for line in path.read_text().splitlines():
        if not line.strip():
            continue
        e = json.loads(line)
        kind, key = e.get("type"), e.get("id")
        if kind in ("final", "en"):
            rows[key] = {**rows.get(key, {}), **e}
            if kind == "final":
                apple.setdefault(key, e)
        elif kind == "translation" and key in rows:
            rows[key]["translation"] = e.get("translation", "")
        elif kind == "discard":
            rows.pop(key, None)
    return sorted(rows.values(), key=lambda r: r["offset"]), sorted(apple.values(), key=lambda r: r["offset"])


def assign(rows, spans):
    """按开始时间把句子分给讲稿；句子跨两段时按开始时间算。"""
    out = {s["id"]: [] for s in spans}
    for r in rows:
        for s in spans:
            if s["start"] - 1.0 <= r["offset"] <= s["end"] + 1.5:
                out[s["id"]].append(r)
                break
    return out


def term_counts(words, terms):
    norm_terms = [" ".join(normalize(t)) for t in terms]
    text = " " + " ".join(words) + " "
    return {t: text.count(" " + t + " ") for t in norm_terms if t}


def score_run(label: str):
    manifest = json.loads((HERE / ".cache/manifest.json").read_text())
    corpus = {lec["id"]: lec for lec in json.loads((HERE / "corpus.json").read_text())["lectures"]}
    units = []
    for cond, info in manifest["conditions"].items():
        folder = RUNS / label / cond
        journals = list(folder.glob("*.jsonl"))
        if not journals:
            continue
        rows, apple = entries(journals[0])
        final_by = assign(rows, info["spans"])
        for span in info["spans"]:
            lec = corpus[span["id"]]
            ref = normalize(lec["text"])
            unit = {"cond": cond, "lecture": span["id"], "ref_words": len(ref)}
            hyp = normalize(" ".join(r["en"] for r in final_by[span["id"]]))
            s, d, i = edit_ops(ref, hyp)
            unit["final"] = {"S": s, "D": d, "I": i, "wer": (s + d + i) / len(ref)}
            hyp = normalize(" ".join(r["en"] for r in final_by[span["id"]]))
            ref_terms, hyp_terms = term_counts(ref, lec["terms"]), term_counts(hyp, lec["terms"])
            unit["term_ref"] = sum(ref_terms.values())
            unit["term_hit"] = sum(min(hyp_terms[t], c) for t, c in ref_terms.items())
            unit["term_missed"] = sorted(t for t, c in ref_terms.items() if hyp_terms[t] < c)
            # 课件里有、但这段没讲的术语（逐词拆开，只看 ≥5 个字母、答案里一次都没有的词）
            spoken = set(ref)
            others = {w for t in lec["slide_terms"] for w in normalize(t) if len(w) >= 5 and w not in spoken}
            unit["false_terms"] = sorted(w for w in hyp if w in others)
            unit["lines"] = len(final_by[span["id"]])
            unit["glossed_lines"] = sum(1 for r in final_by[span["id"]] if re.search(r"[（(][A-Za-z]", r.get("translation", "")))
            units.append(unit)
    return units


def summarize(units):
    by = {}
    for u in units:
        by.setdefault(u["cond"], []).append(u)
    by["全部"] = units
    table = {}
    for cond, us in by.items():
        ref = sum(u["ref_words"] for u in us)
        table[cond] = {
            "WER最终": sum(u["final"]["S"] + u["final"]["D"] + u["final"]["I"] for u in us) / ref,
            "替换率": sum(u["final"]["S"] for u in us) / ref,
            "插入率": sum(u["final"]["I"] for u in us) / ref,
            "删除率": sum(u["final"]["D"] for u in us) / ref,
            "术语命中": sum(u["term_hit"] for u in us) / max(1, sum(u["term_ref"] for u in us)),
            "术语误报": sum(len(u["false_terms"]) for u in us),
        }
    return table


def paired(base_units, new_units, metric, rng):
    key = lambda u: (u["cond"], u["lecture"])
    b = {key(u): u for u in base_units}
    pairs = [(b[key(u)], u) for u in new_units if key(u) in b]
    get = {"wer": lambda u: u["final"]["S"] + u["final"]["D"] + u["final"]["I"],
           "term": lambda u: u["term_hit"]}[metric]
    denom = {"wer": lambda u: u["ref_words"], "term": lambda u: u["term_ref"]}[metric]
    diffs = np.array([get(n) - get(o) for o, n in pairs], float)
    dens = np.array([denom(o) for o, _ in pairs], float)
    point = diffs.sum() / dens.sum()
    boots = []
    for _ in range(4000):
        idx = rng.integers(0, len(pairs), len(pairs))
        boots.append(diffs[idx].sum() / dens[idx].sum())
    lo, hi = np.percentile(boots, [2.5, 97.5])
    return point, lo, hi, len(pairs)


def pct(x):
    return f"{x * 100:5.1f}%"


def main(argv):
    if len(argv) == 1:
        units = score_run(argv[0])
        print(f"== {argv[0]}")
        for cond, row in summarize(units).items():
            print(f"{cond:7s} WER {pct(row['WER最终'])}（替换 {pct(row['替换率'])} 删除 {pct(row['删除率'])} 插入 {pct(row['插入率'])}）"
                  f"  术语命中 {pct(row['术语命中'])}  术语误报 {row['术语误报']}")
        missed = {}
        for u in units:
            for t in u["term_missed"]:
                missed[t] = missed.get(t, 0) + 1
        print("常漏术语：", ", ".join(f"{t}×{n}" for t, n in sorted(missed.items(), key=lambda x: -x[1])[:15]))
        false = [w for u in units for w in u["false_terms"]]
        if false:
            print("术语误报：", ", ".join(false))
        (RUNS / argv[0] / "score.json").write_text(json.dumps({"summary": summarize(units), "units": units}, ensure_ascii=False, indent=1))
        return 0
    rng = np.random.default_rng(0)
    base, new = score_run(argv[0]), score_run(argv[1])
    band = {}
    if len(argv) > 2:
        base2 = score_run(argv[2])
        for metric in ("wer", "term"):
            band[metric] = abs(paired(base, base2, metric, rng)[0])
    print(f"== {argv[1]} 相对 {argv[0]}（负数＝WER 降低；术语命中正数＝变好）")
    for cond in ("front", "middle", "back", None):
        b = [u for u in base if cond is None or u["cond"] == cond]
        n = [u for u in new if cond is None or u["cond"] == cond]
        for metric, name in (("wer", "WER"), ("term", "术语命中")):
            point, lo, hi, count = paired(b, n, metric, rng)
            noise = band.get(metric)
            if lo <= 0 <= hi or (noise is not None and abs(point) <= noise):
                verdict = "测不出"
            else:
                better = point < 0 if metric == "wer" else point > 0
                verdict = "变好" if better else "变差"
            extra = f"  噪声带 ±{noise * 100:.1f}" if noise is not None else ""
            print(f"{cond or '全部':7s} {name:5s} {point * 100:+5.1f} 个点  95%CI [{lo * 100:+.1f}, {hi * 100:+.1f}]  n={count}{extra}  → {verdict}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
