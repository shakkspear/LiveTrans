"""课程术语表（v0.4.0）：一门课一份纯文本，喂给三处——Apple 识别、Whisper 精校、Claude 翻译。

文件格式（UTF-8，一行一个）：
    metoprolol
    furosemide = 呋塞米          # 旧格式：指定默认译法
    sensor | ko-KR=센서 | zh-Hans=传感器
    # 井号开头是注释
默认位置：<存档目录>/术语表/<课程名>.txt（同名课程自动用上）；也可以 --glossary 或 config 的 glossary_file 指定。

每句怎么挑词：整份术语表可能上百个，全塞进 Whisper 提示会稀释、还可能诱发「凭空写出术语」。所以先看 Apple
已经听到的这句英文，按拼写相似度挑出最像的几个（Apple 常把生僻词听成近音词，比如 metoprolol → metro pull all），
再加上前两句用过的词，最多 MAX_PROMPT_TERMS 个；一个都不像就不给提示。
"""
from __future__ import annotations

from dataclasses import dataclass
from difflib import SequenceMatcher
from pathlib import Path
import re

DOCUMENT_TYPES = (".pdf", ".pptx", ".docx", ".txt", ".md")
MAX_PROMPT_TERMS = 20
MAX_APPLE_TERMS = 100        # Apple 对 contextualStrings 没公开上限；SFSpeech 文档建议 100 以内
MATCH_RATIO = 0.74
_WORD = re.compile(r"[a-z0-9]+")


@dataclass(frozen=True)
class Term:
    text: str
    translation: str | None = None
    fixed: tuple[tuple[str, str], ...] = ()

    def translation_for(self, target: str) -> str | None:
        return dict(self.fixed).get(target, self.translation)

    @property
    def key(self):
        return "".join(_WORD.findall(self.text.lower()))

    @property
    def words(self):
        return len(_WORD.findall(self.text.lower())) or 1


def safe_name(title: str) -> str:
    return re.sub(r'[\\/:*?"<>|\x00-\x1f]', "_", title.strip()) or "课程"


def course_path(archive_dir: Path, title: str) -> Path:
    return Path(archive_dir).expanduser() / "术语表" / f"{safe_name(title)}.txt"


def parse(text: str) -> list[Term]:
    terms, seen = [], set()
    for line in text.splitlines():
        line = line.split("#", 1)[0].strip()
        if not line:
            continue
        entry, *locales = line.split("|")
        source, _, translation = entry.partition("=")
        fixed = {}
        for item in locales:
            locale, sep, value = map(str.strip, item.partition("="))
            if sep and value and re.fullmatch(r"[a-z]{2,3}(?:-[A-Za-z0-9]{2,8})*", locale):
                fixed.setdefault(locale, value)
        term = Term(source.strip(), translation.strip() or None, tuple(fixed.items()))
        if len(term.key) < 2 or term.key in seen:
            continue
        seen.add(term.key)
        terms.append(term)
    return terms


def load(path: Path | None) -> list[Term]:
    if not path:
        return []
    try:
        return parse(Path(path).expanduser().read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError):
        return []


def resolve_path(cli_path, config: dict, archive_dir: Path, title: str) -> Path | None:
    """优先级：命令行 --glossary > config 的 glossary_file > 同名课程的术语表（存在才用）。"""
    for candidate in (cli_path, config.get("glossary_file")):
        if candidate:
            return Path(candidate).expanduser()
    path = course_path(archive_dir, title)
    return path if path.is_file() else None


class Selector:
    """按 Apple 原文挑这一句要提示的术语；记住前两句用过的词，同一话题会连着说。"""

    def __init__(self, terms: list[Term]):
        self.terms = [t for t in terms if t.key]
        self.recent: list[list[Term]] = []

    def match(self, heard: str) -> list[tuple[float, Term]]:
        tokens = _WORD.findall(heard.lower())
        if not tokens:
            return []
        scored = []
        for term in self.terms:
            key = term.key
            best = 0.0
            # 窗口：术语词数 −1 … +1 个连续词，拼起来比拼写（Apple 常把一个长词拆成几个短词）
            for size in range(max(1, term.words - 1), term.words + 3):
                for i in range(0, max(1, len(tokens) - size + 1)):
                    window = "".join(tokens[i:i + size])
                    if abs(len(window) - len(key)) > max(3, len(key) // 2):
                        continue
                    ratio = SequenceMatcher(None, key, window, autojunk=False).ratio()
                    if ratio > best:
                        best = ratio
                        if best == 1.0:
                            break
                if best == 1.0:
                    break
            # 短词（≤4 个字母，如 INR、VRE）只认完全一致，近似匹配太容易误中
            if best >= (1.0 if len(key) <= 4 else MATCH_RATIO):
                scored.append((best, term))
        scored.sort(key=lambda x: (-x[0], -len(x[1].key)))
        return scored

    def pick(self, heard: str) -> list[Term]:
        chosen = [t for _, t in self.match(heard)[:MAX_PROMPT_TERMS]]
        for previous in reversed(self.recent):
            for term in previous:
                if len(chosen) >= MAX_PROMPT_TERMS:
                    break
                if term not in chosen:
                    chosen.append(term)
        return chosen

    def remember(self, text: str):
        used = [t for t in self.terms if contains(text, t)]
        self.recent = (self.recent + [used])[-2:]


def contains(text: str, term: Term) -> bool:
    return re.search(r"(?<![A-Za-z0-9])" + re.escape(term.text) + r"(?![A-Za-z0-9])", text, re.I) is not None


def whisper_prompt(terms: list[Term]) -> str | None:
    if not terms:
        return None
    return "Lecture vocabulary: " + ", ".join(t.text for t in terms) + "."


def translation_hints(text: str, terms: list[Term]) -> list[Term]:
    return [t for t in terms if contains(text, t)]


def apple_strings(terms: list[Term]) -> list[str]:
    # 先放多词短语和长词：它们最容易被 Apple 拆错
    ordered = sorted(terms, key=lambda t: (-t.words, -len(t.key)))
    return [t.text for t in ordered[:MAX_APPLE_TERMS]]


# ---------- 从课件导入（PDF / PPTX / DOCX / TXT / MD） ----------

def read_document(path: Path) -> str:
    """PDF 用系统自带 PDFKit（经 osascript 的 JavaScript 桥，免装任何库）；PPTX/DOCX 直接解压读 XML。"""
    import subprocess, zipfile
    path = Path(path).expanduser()
    suffix = path.suffix.lower()
    if suffix in (".txt", ".md"):
        return path.read_text(encoding="utf-8", errors="replace")
    if suffix == ".pdf":
        script = ('function run(argv){ObjC.import("PDFKit");'
                  'var d=$.PDFDocument.alloc.initWithURL($.NSURL.fileURLWithPath(argv[0]));'
                  'if(!d||d.isNil())return "";var s=d.string;return (s&&!s.isNil())?s.js:"";}')
        result = subprocess.run(["osascript", "-l", "JavaScript", "-e", script, str(path)],
                                capture_output=True, text=True, timeout=120)
        if result.returncode:
            raise RuntimeError(result.stderr.strip()[:300] or "PDF 读取失败")
        return result.stdout
    if suffix in (".pptx", ".docx"):
        prefix = "ppt/slides/slide" if suffix == ".pptx" else "word/document"
        texts = []
        with zipfile.ZipFile(path) as archive:
            names = sorted((n for n in archive.namelist() if n.startswith(prefix) and n.endswith(".xml")),
                           key=lambda n: int(re.sub(r"\D", "", n) or 0))
            if suffix == ".pptx":
                names += sorted(n for n in archive.namelist() if n.startswith("ppt/notesSlides/") and n.endswith(".xml"))
            for name in names:
                xml = archive.read(name).decode("utf-8", errors="replace")
                xml = re.sub(r"</a:p>|</w:p>", "\n", xml)
                texts.append(re.sub(r"<[^>]+>", " ", xml))
        import html
        return html.unescape("\n".join(texts))
    raise ValueError(f"不支持的课件格式：{suffix}（支持 PDF / PPTX / DOCX / TXT / MD）")


EXTRACT_PROMPT = (
    "From these lecture slides, list the domain-specific terms a lecturer would say aloud and that a speech recogniser "
    "could mishear: technical terms, drug and disease names, anatomy, assessment tools, acronyms, and multi-word "
    "technical phrases (keep phrases as they appear, at most 5 words). Exclude everyday words, people's names unless they "
    "name a tool or scale, slide headings like 'Learning objectives', and anything not in the slides. Keep the slides' "
    "spelling. Output one term per line, no numbering, no commentary, at most 200 lines.")


def extract_terms(text: str, client=None, model: str = "claude-haiku-5-5") -> list[str]:
    """有 key 用 Claude Haiku 从课件里挑术语；没有 key 用保守的规则兜底。"""
    text = re.sub(r"[ \t]+", " ", text).strip()
    if not text:
        return []
    if client is not None:
        response = client.messages.create(
            model=model, max_tokens=4000, thinking={"type": "disabled"}, output_config={"effort": "low"},
            system=EXTRACT_PROMPT,
            messages=[{"role": "user", "content": f"<slides>\n{text[:120000]}\n</slides>"}])
        lines = "".join(b.text for b in response.content if getattr(b, "type", "") == "text").splitlines()
        candidates = [re.sub(r"^[-*•\d.)\s]+", "", line).strip() for line in lines]
        # 只收课件里真出现过的词，防止模型自己补
        flat = text.lower()
        return [c for c in candidates if 1 < len(c) <= 60 and c.lower() in flat]
    return heuristic_terms(text)


_MEDICAL_SUFFIX = re.compile(r"(?:itis|a?emia|ectomy|otomy|ostomy|ology|olol|pril|sartan|azole|mycin|cillin|statin|"
                             r"oxacin|parin|ase|osis|algia|pathy|plasia|trophy|cardia|pnoea|pnea|uria|ceutical)$", re.I)


def heuristic_terms(text: str) -> list[str]:
    words = re.findall(r"[A-Za-z][A-Za-z'-]+[A-Za-z0-9]|[A-Z]{2,6}\d?", text)
    counts: dict[str, int] = {}
    for w in words:
        counts[w] = counts.get(w, 0) + 1
    common = set()
    try:
        common = {w.strip().lower() for w in Path("/usr/share/dict/connectives").read_text().splitlines()}
    except OSError:
        pass
    picked = []
    for w, n in counts.items():
        lower = w.lower()
        if lower in common:
            continue
        acronym = w.isupper() and 2 <= len(w) <= 6
        if acronym or _MEDICAL_SUFFIX.search(w) or (len(w) >= 10 and n >= 2):
            picked.append(w)
    return sorted(set(picked), key=str.lower)[:200]


def merge_into(path: Path, new_terms: list[str]) -> tuple[int, int]:
    """把新术语追加进术语表文件（已有的词和手写译法都保留）。返回 (新增, 总数)。"""
    path = Path(path).expanduser()
    existing_text = path.read_text(encoding="utf-8") if path.is_file() else ""
    known = {t.key for t in parse(existing_text)}
    added = []
    for raw in new_terms:
        term = Term(raw.strip())
        if len(term.key) >= 2 and term.key not in known:
            known.add(term.key)
            added.append(term.text)
    if added or not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        header = "" if existing_text else ("# 一行一个术语。可写 sensor | ko-KR=센서 | zh-Hans=传感器（旧格式：术语 = 默认译法）。井号开头是注释。\n"
                                           "# LiveTrans 上课时会用它帮识别和翻译认准这些词。\n")
        with path.open("a", encoding="utf-8") as out:
            if existing_text and not existing_text.endswith("\n"):
                out.write("\n")
            out.write(header + "".join(t + "\n" for t in added))
    return len(added), len(known)
