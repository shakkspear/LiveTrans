#!/usr/bin/env python3
"""课堂语音（英语或日语）→ 所选目标语言译文；麦克风与文件共用流式切段、识别和归档流程。"""
from __future__ import annotations

import argparse
from collections import deque
from dataclasses import dataclass
from datetime import datetime, timedelta
from difflib import SequenceMatcher
from html import escape
import importlib
import json
import math
import os
from pathlib import Path
import queue
import re
import shutil
import signal
import subprocess
import sys
import threading
import time
from typing import Protocol
import urllib.error
import urllib.parse
import urllib.request
import wave
import unicodedata

from claude_key import HAIKU_MODEL, Keychain, KeychainError, keychain_identity, redact_key
from i18n import tr, set_language, UI_LANGUAGES, system_language
from model_cache import INTEL, cached_model
import numpy as np

from session import (VERSION, TARGETS, DIRECTIONS, Journal, SessionState, AudioGate,
                     KeepAwake, load_config, find_previous, translate_for, summarize,
                     microphone_source, canonical_target, TERM_RULE, FAILED, SOURCES, targets_for,
                     default_target, term_rule, record_source)
RESET = object()
RATE = 16000
FRAME = 480  # 30 ms
ARCHIVES = Path.home() / "Documents/实时翻译记录"
GOOGLE_URL = "https://translate.googleapis.com/translate_a/single"
STOP = object()
PRINT_LOCK = threading.Lock()
HALLUCINATIONS = {
    "thank you", "thanks", "thank you very much", "thanks for watching",
    "thank you for watching", "thanks for listening", "thank you for listening",
    "please subscribe", "subscribe to my channel", "like and subscribe",
    "see you next time", "bye bye", "you", "the end", "subtitles by",
    "amara org", "music", "applause", "silence",
}


def log(message: str) -> None:
    with PRINT_LOCK:
        print(message, file=sys.stderr, flush=True)


DIAG_PATH: Path | None = None
SOURCE = "en"  # lecture language of this process (--source)
WEB = None  # 网页提词器（webview.WebView）


def diag(message: str) -> None:
    """诊断信息写到旁边的 .log 文件，不刷主屏。"""
    if DIAG_PATH is None:
        log(message)
        return
    with PRINT_LOCK:
        with DIAG_PATH.open("a", encoding="utf-8") as f:
            f.write(f"{datetime.now():%H:%M:%S} {message}\n")


class Translator(Protocol):
    def translate(self, text: str, context: list[str]) -> str: ...


GOOGLE_TARGETS = {"zh-Hans": "zh-CN", "zh-Hant-TW": "zh-TW", "yue-HK": "yue", "yue-CN": "yue", "fr-FR": "fr", "fr-CA": "fr-CA",
                  "es": "es", "es-419": "es-419", "ko-KR": "ko", "ja-JP": "ja", "en": "en"}


class GoogleTranslator:
    def __init__(self, url: str = GOOGLE_URL, opener=None, diagnostic=diag):
        self.url = url
        self.opener = opener or urllib.request.urlopen
        self.diagnostic = diagnostic

    def translate(self, text: str, context: list[str]) -> str:
        params = urllib.parse.urlencode(dict(client="gtx", sl=getattr(self, "source", "en"), tl=GOOGLE_TARGETS[canonical_target(getattr(self,"target","zh-Hans"))], dt="t", q=text))
        request = urllib.request.Request(self.url + "?" + params,
                                         headers={"User-Agent": "livetrans/1.0"})
        for attempt in range(2):
            try:
                with self.opener(request, timeout=5) as response:
                    result = json.loads(response.read().decode("utf-8"))
                translation = "".join(part[0] for part in result[0] if part and part[0])
                if not translation.strip():
                    raise ValueError("空译文")
                target = getattr(self, "target", "zh-Hans")
                # 2026-11-18: fr-CA and es-419 both returned HTTP 200. fr-CA differed from fr;
                # es-419 matched es in two probes, so regional Spanish is best effort.
                from session import normalize_script
                translation = normalize_script(translation,target)
                return translation.strip()
            except Exception as exc:
                self.diagnostic(f"Google 翻译失败（{attempt + 1}/2）：{type(exc).__name__}: {exc}")
                if isinstance(exc, urllib.error.HTTPError) and exc.code == 429:
                    break
                if attempt == 0:
                    time.sleep(0.3)
        return FAILED


def load_anthropic_key() -> str | None:
    """Read the explicit CLI override, then the macOS Keychain."""
    key = os.environ.get("ANTHROPIC_API_KEY")
    if key:
        return key
    try:
        return Keychain(*keychain_identity()).read()
    except KeychainError:
        return None


def source_glosses(result: str, source: str) -> str:
    """Keep Latin-script term glosses anchored to the literal English source.

    This does not infer missing terms. It prevents invented synonym/abbreviation
    glosses (e.g. acetaminophen for source paracetamol) from masquerading as originals.
    """
    source_words=list(re.finditer(r"[A-Za-z][A-Za-z'-]*",source))
    def folded(text):
        return ''.join(c for c in unicodedata.normalize('NFD',text).lower() if not unicodedata.combining(c))
    def replace(match):
        kept=resolve(match)
        # "VPN(VPN)": a gloss that merely repeats the word right before it adds nothing.
        inner=kept.strip('()（） ')
        if inner and result[:match.start()].rstrip().lower().endswith(inner.lower()): return ''
        return kept
    def resolve(match):
        gloss=match.group(1).strip()
        if not re.fullmatch(r"[A-Za-z][A-Za-z0-9 /'’&.,+-]{2,}",gloss): return match.group(0)
        if re.fullmatch(r"some(?:one|body|thing)|any(?:one|body|thing)|you(?:'re| are)? (?:need(?:ing)?|want) to .+|where|what|here|there", gloss, re.I):
            return ""
        direct=re.search(r"(?<![A-Za-z])"+re.escape(gloss)+r"(?![A-Za-z])",source,re.I)
        if direct: return '('+direct.group(0)+')'
        # A standard unit abbreviation may replace the full unit only when that unit was actually spoken.
        units={'mmhg':('millimetres of mercury','millimeters of mercury')}
        for unit in units.get(gloss.lower(),()):
            found=re.search(re.escape(unit),source,re.I)
            if found:return '('+found.group(0)+')'
        words=re.findall(r"[A-Za-z][A-Za-z'-]*",gloss)
        if len(words)>1 and words[0].lower()!=words[-1].lower():
            found=re.search(r"\b"+re.escape(words[0])+r"\b[^.;!?]{0,80}?\b"+re.escape(words[-1])+r"\b",source,re.I)
            if found:return '('+found.group(0)+')'
        # Accented French cognates such as paracétamol can identify the exact spoken original.
        preceding=re.search(r"([\w'-]+)\s*$",result[:match.start()])
        if preceding:
            candidates=[w.group(0) for w in source_words if folded(w.group(0))==folded(preceding.group(1))]
            if len(set(candidates))==1:return '('+candidates[0]+')'
        # No source evidence: omit the unverified gloss, retaining its translated term.
        return ''
    return re.sub(r"[（(]([^()（）]+)[）)]",replace,result).strip()


def source_glosses_ja(result: str, source: str) -> str:
    """Japanese lectures: a bracketed gloss must quote the spoken Japanese verbatim; anything else is removed."""
    flat = unicodedata.normalize("NFKC", source).replace(" ", "")

    def replace(match):
        gloss = unicodedata.normalize("NFKC", match.group(1)).strip()
        if gloss and gloss.replace(" ", "") in flat and not result[:match.start()].rstrip().endswith(match.group(1).strip()):
            return match.group(0)
        return ""
    out = re.sub(r"[（(]([^()（）]+)[）)]", replace, result)
    return re.sub(r"\s+([.,;:!?])", r"\1", re.sub(r" {2,}", " ", out)).strip()


TARGET_LANGUAGE_NAMES = {"en": "English", "ko-KR": "Korean", "ja-JP": "Japanese", "fr-FR": "French", "fr-CA": "French",
                         "es": "Spanish", "es-419": "Spanish"}


def wrong_script(result: str, target: str) -> bool:
    """True when the output is plainly not in the target language (e.g. Chinese text for an English target).
    Bracketed glosses are ignored, since they quote the source on purpose."""
    body = re.sub(r"[（(][^()（）]*[）)]", "", result)
    han = len(re.findall(r"[\u3400-\u9fff]", body))
    kana = len(re.findall(r"[\u3040-\u30ff]", body))
    hangul = len(re.findall(r"[\uac00-\ud7af]", body))
    latin = len(re.findall(r"[A-Za-z]", body))  # short outputs such as "Moodle。" or "5.3" are never rejected
    if target in ("en", "fr-FR", "fr-CA", "es", "es-419"):
        return han + kana + hangul >= 2
    if target == "ko-KR":
        hangul = re.search(r"[가-힣ᄀ-ᇿㄱ-ㆎꥠ-꥿ힰ-퟿]", body)
        ideograph = han or any(unicodedata.name(c, "").startswith(("CJK UNIFIED IDEOGRAPH", "CJK COMPATIBILITY IDEOGRAPH"))
                               for c in body)
        return kana >= 2 or (not hangul and (bool(ideograph) or latin >= 8))
    if target == "ja-JP":
        return hangul >= 2 or (kana + han == 0 and latin >= 8)
    return kana >= 2 or hangul >= 2 or (han == 0 and latin >= 8)  # Chinese and Cantonese targets


FEWSHOT_EXAMPLES_JA = (
    (("看護師", "脈拍"), "护士（看護師）为患者测量脉搏（脈拍）。"),
    (("日銀", "政策金利"), "The Bank of Japan (日銀) kept its policy interest rate (政策金利) unchanged."),
    (("賃借人", "解除"), "임차인(賃借人)은 계약을 해지(解除)할 수 있습니다."),
)


def leaked_fewshot_ja(result: str, source: str) -> bool:
    """Same two echo shapes as leaked_fewshot(), for the Japanese-source examples in TERM_RULE_JA."""
    for gloss in re.findall(r"[（(]([^()（）]{1,40})[）)]", result):
        term = gloss.strip()
        if any(term in terms for terms, _ in FEWSHOT_EXAMPLES_JA) and term not in source:
            return True
    flat = _squash(result)
    for terms, output in FEWSHOT_EXAMPLES_JA:
        if any(term in source for term in terms):
            continue
        sample = _squash(output)
        size = 8 if re.search(r"[\u3040-\u30ff\u3400-\u9fff\uac00-\ud7af]", sample) else 18
        if any(sample[i:i + size] in flat for i in range(0, max(0, len(sample) - size) + 1)):
            return True
    return False


# The translation prompt carries five few-shot examples (TERM_RULE). v0.2.2 flagged any output containing an
# example's English term or its localized rendering, which also rejected ordinary words (French "avoir tort",
# Spanish "tortuga", 房东 for "owner of the flat"). v0.2.3 only treats two shapes as an echo:
#   1. a parenthesized gloss of an example term that the speaker never said, e.g. "（tort）" for a nursing sentence;
#   2. a long verbatim run of an example's output while the source shares none of that example's terms.
FEWSHOT_EXAMPLES = (
    (("respondent", "tort", "damages"), "答辩人（respondent）须就侵权行为（tort）支付损害赔偿金（damages）。"),
    (("interest rate",), "银行维持利率（interest rate）不变。"),
    (("landlord", "tenant", "termination notice"), "房东（landlord）向租户（tenant）发出了终止通知（termination notice）。"),
    (("wound dressing", "pulse oximeter"), "Appliquez un pansement (wound dressing) et notez la valeur de l’oxymètre de pouls (pulse oximeter)."),
    (("firewall", "network perimeter"), "El cortafuegos (firewall) bloquea el tráfico no autorizado en el perímetro de la red (network perimeter)."),
)
FEWSHOT_TERMS = {term for terms, _ in FEWSHOT_EXAMPLES for term in terms}


def _said(term: str, source: str) -> bool:
    return re.search(r"(?<![a-z])" + re.escape(term) + r"(?![a-z])", source.lower()) is not None


def _squash(text: str) -> str:
    text = re.sub(r"[（(][^()（）]*[）)]", "", text.lower())
    return re.sub(r"[\W_]+", "", text)


def leaked_fewshot(result: str, source: str) -> bool:
    for gloss in re.findall(r"[（(]([^()（）]{2,60})[）)]", result):
        term = " ".join(gloss.lower().split())
        if term in FEWSHOT_TERMS and not _said(term, source):
            return True
    flat = _squash(result)
    for terms, output in FEWSHOT_EXAMPLES:
        if any(_said(term, source) for term in terms):
            continue
        sample = _squash(output)
        # CJK runs carry more meaning per character than Latin ones.
        size = 8 if re.search(r"[\u3040-\u30ff\u3400-\u9fff\uac00-\ud7af]", sample) else 18
        if any(sample[i:i + size] in flat for i in range(0, max(0, len(sample) - size) + 1)):
            return True
    return False


# Non-Chinese targets must not inherit Chinese instructions or mixed-language examples.
TARGET_STYLES = {
    "fr-FR": "Use idiomatic French from France and terminology used in France (e-mail, parking, week-end), not Quebec usage.",
    "fr-CA": "Use idiomatic Canadian French with Quebec/OQLF terminology (courriel, stationnement, fin de semaine, cellulaire, clavardage), without excessive slang or France-specific substitutions.",
    "es": "Use clear, idiomatic international Spanish and standard professional terminology. Use ustedes and tú; prefer equipo, teléfono and vehículo over regional alternatives.",
    "es-419": "Use natural neutral Latin American Spanish with shared Mexican/Latin American terminology (computadora, celular, estacionamiento, auto). Use ustedes and tú, never vosotros or voseo; avoid country-specific slang and Spain-specific substitutions.",
    "ko-KR": "Use natural standard South Korean classroom Korean with correct spelling and spacing. Use 합니다체 (-습니다/-ㅂ니다/-습니까) for statements and questions, including casual student dialogue, with -(으)세요 or -(으)십시오 allowed for requests and instructions. Never end statements or questions in 해요체 (-아요/-어요/-해요/-나요/-죠 and other -요 endings), even in informal dialogue. Preserve actual fragments without adding a sentence ending. Use natural Korean word order while preserving every detail and the relationships between clauses, including all medicine names and each action in instructions. Put each exact source-term gloss directly after its Korean equivalent in ASCII parentheses and before any Korean particle or ending.",
    "ja-JP": "Use natural Japanese for a university lecture in Japan, consistently using desu/masu endings and terminology customary in Japan. Preserve every detail in source order, including medicine names. Use Japanese punctuation and full-width parentheses for original terms.",
    "en": "Use natural, idiomatic, clear and fluent English for an international university lecture; avoid stilted word-for-word translation.",
}
TARGET_EXAMPLES = {
    "fr-FR": "L’infirmière (nurse) mesure le pouls (pulse).",
    "fr-CA": "L’infirmière (nurse) mesure le pouls (pulse).",
    "es": "La enfermera (nurse) mide el pulso (pulse).",
    "es-419": "La enfermera (nurse) mide el pulso (pulse).",
    "ja-JP": "看護師（nurse）は脈拍（pulse）を測定します。",
}
KOREAN_EXAMPLES = (
    ("Although the supplier replaced the sensor after the first test, we kept the original readings "
     "because the calibration error did not affect the results.",
     "공급업체는 첫 번째 시험이 끝난 뒤 센서(sensor)를 교체했지만, 교정 오차(calibration error)가 "
     "결과에 영향을 미치지 않았기 때문에 저희는 기존 측정값을 그대로 보관했습니다."),
    ("Hello, everyone. Thanks for joining us today.",
     "여러분, 안녕하십니까? 오늘 함께해 주셔서 감사합니다."),
    ("Open the floor plan, circle the emergency exit, then write your name at the top.",
     "평면도(floor plan)를 열고 비상구(emergency exit)에 동그라미를 친 다음, 맨 위에 이름을 적으세요."),
    ("The landlord returned the security deposit after the inspection.",
     "임대인(landlord)은 점검이 끝난 뒤 보증금(security deposit)을 돌려줬습니다."),
    ('I highlighted “Run the test and save the file” in the guide.',
     "안내서에서 ‘시험을 실행하고 파일을 저장하세요’라는 부분을 강조 표시했습니다."),
)
TARGET_EXAMPLES_JA = {
    "en": "The nurse (看護師) measures the pulse (脈拍).",
    "ko-KR": "간호사(看護師)는 맥박(脈拍)을 측정합니다.",
}


FRAGMENT_RULE = (
    "Treat <current> as the entire unit to translate, even if it begins or ends mid-sentence. "
    "Keep an unfinished sentence unfinished, including dependent phrases. Context can clarify a word or reference "
    "but cannot supply a missing subject, verb, action, conclusion or continuation. "
    "Reorder words when natural, without adding information. Use an ellipsis when the thought trails off."
)
FRAGMENT_EXAMPLES = {
    # One dependent phrase and one unfinished causal clause in each supported target.
    "zh-Hans": ("在第二次会议之后……", "因为本人想……"),
    "zh-Hant-TW": ("在第二次會議之後……", "因為當事人想……"),
    "yue-HK": ("第二次開會之後……", "因為本人想……"),
    "yue-CN": ("第二次开会之后……", "因为本人想……"),
    "fr-FR": ("Après la deuxième réunion…", "Parce que la personne le souhaitait…"),
    "fr-CA": ("Après la deuxième réunion…", "Parce que la personne le souhaitait…"),
    "es": ("Después de la segunda reunión…", "Porque la persona así lo quería…"),
    "es-419": ("Después de la segunda reunión…", "Porque la persona así lo quería…"),
    "ko-KR": ("두 번째 리허설이 끝난 뒤에…", "파일을 아직 업로드하는 중이어서…"),
    "ja-JP": ("2回目の会議の後に…", "本人が希望したので…"),
    "en": ("After the second meeting…", "Because the person wanted to…"),
}


def fragment_prompt(source, target):
    originals = (("二回目の会議の後に。", "本人が希望したので、") if source == "ja" else
                 ("after the second meeting.", "because the person wanted to…"))
    if target == "ko-KR":
        originals = (("二回目のリハーサルの後に。", "ファイルをまだアップロードしていたので…") if source == "ja" else
                     ("after the second rehearsal.", "because the file was still being uploaded…"))
    pairs = (f'"{original}" -> "{translation}"' for original, translation in zip(originals, FRAGMENT_EXAMPLES[target]))
    return FRAGMENT_RULE + " Fragment examples (format only): " + " | ".join(pairs) + " "


def english_fragment_hint(text):
    """Flag only leading dependent phrases; punctuation is unreliable in a live ASR fragment."""
    # A leading phrase followed by a new clause may be a complete sentence.
    if re.search(r"(?:[,;:!?]|\.\s)\s*(?:i|you|we|they|he|she|it|there)\b", text, re.I):
        return ""
    if re.match(r"\s*(?:(?:just|only|simply)\s+)?to\s+[a-z]+\b", text, re.I):
        return ("The opening 'to' phrase is a purpose or infinitive fragment. Use an equivalent purpose or "
                "infinitive phrase, even if a reason follows. Do not supply a subject, imperative, 'first' or 'let us'.")
    if re.match(r"\s*(?:from|of|with|without|in|on|at|for|about|than|rather than|instead of)\s+\w", text, re.I):
        return ("This starts with a dependent prepositional phrase. Preserve the original preposition's "
                "relation and keep the phrase dependent. Do not turn it into a viewpoint or add a predicate or a question.")
    return ""


CANTONESE_MARKERS = re.compile(r"[哋嘅咗喺唔冇佢嗰啲嚟睇揾搵畀啱嘢咁嚇吓㗎喎啦喇係俾咩乜]")
MANDARIN_MARKERS = re.compile(
    r"[你我他她它][們们]|這意味[着著]|这意味着|[這这][個个些裡里]|[那哪][個个些裡里]|"
    r"沒有|没有|什[麼么]|[嗎吗]|(?<![總总但還还就於于])是|的(?!士)|"
    r"能否|有人能|給你|给你|請務必|请务必|好的"
)
CANTONESE_EXAMPLES = {
    "yue-HK": "有冇人可以同我解釋吓呀？你哋要當自己係社區護士。"
              "我哋頭先講過，澳洲都係咁。健康促進(health promotion)應該集中喺邊度？",
    "yue-CN": "有冇人可以同我解释下呀？你哋要当自己係社区护士。"
              "我哋头先讲过，澳洲都係咁。咩叫一级预防(primary prevention)啊？",
}


def without_glosses(text):
    return re.sub(r"[（(][^()（）]*[）)]", "", text)


def cantonese_register(text, target="yue-HK"):
    """Classify surface grammar. Technical fragments may have no dialect markers."""
    body = without_glosses(text)
    body = re.sub(r"(?:澳洲|香港|中國|中国)?[衛衞卫]生[與与及]福利研究所|澳大利[亞亚][國国]立大[學学]", "", body)
    spoken = len(CANTONESE_MARKERS.findall(body))
    written = len(MANDARIN_MARKERS.findall(body))
    if (re.search(r"咱哋|(?:^|[人唔都就我你佢個个啲嘢])系(?=關|关|一|要|咩|咪|因|喺|度|$)", body)
            or (target == "yue-HK" and re.search(r"澳大利[亞亚]", body))):
        return "mandarin"
    if written and (spoken == 0 or (spoken == 1 and written >= 3)):
        return "mandarin"
    return "colloquial" if spoken else "neutral"


def _echo_forms(text, target):
    text = without_glosses(text).casefold()
    if target in ("zh-Hans", "zh-Hant-TW", "yue-HK", "yue-CN"):
        from session import normalize_script
        text = normalize_script(text, "zh-Hans")
        # Recognize common register changes, including Mandarin-to-Cantonese paraphrases.
        for pattern, replacement in (
            (r"回头再看看|返去睇[返嚇吓下]?|回去看看|重温", "睇返"),
            (r"[这呢]节[课堂]", "呢节堂"),
            (r"情[景境]", "情境"),
            (r"(?:一齐|一起)(?:看|睇)[嚇吓下]?", "一齐睇"),
            (r"[衞衛卫]|健康(?=与福利研究所)", "卫生"),
            (r"唔该|请务必|你[哋们]?要|请你哋|记住|[给畀俾]你哋(?=10分钟|十分钟)|^(?:咁样|所以)", ""),
            (r"(?<![0-9])十(?=分钟)", "10"),
        ):
            text = re.sub(pattern, replacement, text)
    return [_squash(clause) for clause in re.split(r"[。！？；，、：.!?;,:…\n]+", text) if _squash(clause)]


_ALIGNMENT_STOP = frozenset("""
a an the to for of in on at by as with from this that these those you your i my we our they their
it its he she is are was were be been being do does did will would can could should may might
and or but so then again please just need have has had s re ve ll d m
""".split())


def _source_overlap(previous, current):
    def content(tokens):
        return [word for word in tokens if word not in _ALIGNMENT_STOP]

    old, new = content(previous), content(current)
    if not old or not new:
        return 0.0, False
    blocks = SequenceMatcher(None, old, new, autojunk=False).get_matching_blocks()
    return sum(block.size for block in blocks) / len(old), any(block.size >= 2 for block in blocks)


def context_echo(result, source, history, target, *, retry=False):
    """Detect copied clauses even when the full output stays below its length limit."""
    if not history:
        return False
    clauses = _echo_forms(result, target)
    source_tokens = re.findall(r"[a-z0-9']+|[\u3040-\u9fff]", source.casefold())
    for previous_source, previous_translation in history:
        if not previous_translation or previous_translation.startswith(FAILED):
            continue
        old_tokens = re.findall(r"[a-z0-9']+|[\u3040-\u9fff]", previous_source.casefold())
        if not old_tokens:
            continue
        alignment = SequenceMatcher(None, old_tokens, source_tokens, autojunk=False)
        source_fraction = sum(block.size for block in alignment.get_matching_blocks()) / len(old_tokens)
        content_fraction, shared_phrase = _source_overlap(old_tokens, source_tokens)
        # Allow a repeated source clause, including when only the classroom framing has changed.
        if source_fraction >= 0.65 or (shared_phrase and content_fraction >= 0.75):
            continue
        preceding = _echo_forms(previous_translation, target)
        # A short timing instruction can be split into two tiny clauses on both sides.
        old_pairs = [a + b for a, b in zip(preceding, preceding[1:])]
        new_pairs = [a + b for a, b in zip(clauses, clauses[1:])]
        if any(len(old) >= 7 and re.search(r"[0-9]", old) and old in new
               for old in old_pairs for new in new_pairs):
            return True
        old_flat, new_flat = "".join(preceding), "".join(clauses)
        concepts = (("情境", r"\bscenario\b"), ("一齐睇", r"\b(?:read|look at)\b.{0,25}\btogether\b"))
        if all(word in old_flat and word in new_flat and re.search(english, previous_source, re.I)
               and not re.search(english, source, re.I) for word, english in concepts):
            return True
        for old in preceding:
            for new in clauses:
                match = SequenceMatcher(None, old, new, autojunk=False)
                blocks = match.get_matching_blocks()
                longest = max(block.size for block in blocks)
                common = sum(block.size for block in blocks if block.size >= 2)
                han = bool(re.search(r"[\u3040-\u9fff\uac00-\ud7af]", old))
                # For short prefixes require almost the whole clause; long matches also
                # catch past content in the middle of an otherwise legitimate translation.
                if longest >= (9 if han else 25):
                    return True
                # A short shared phrase may be exactly what the speaker repeated. On the
                # context-free retry, keep only positive evidence of a substantial echo.
                if retry or shared_phrase:
                    if retry and not shared_phrase and old == new and len(old) >= (6 if han else 18):
                        return True
                    continue
                if (longest >= (4 if han else 12) and common >= (5 if han else 16)
                        and common / min(len(old), len(new)) >= 0.74
                        and (new != old or len(clauses) > 1 or len(new) >= (8 if han else 20))):
                    return True
    return False


# Check audible sentence endings only. Honorific requests with -세요/-십시오 are allowed.
_KOREAN_END_BOUNDARY = r"(?=$|[\s.,?!…;:。？！’”\"'])"
_KOREAN_FORMAL = re.compile(r"([가-힣])니[다까]" + _KOREAN_END_BOUNDARY)
_KOREAN_POLITE = re.compile(r"(?:아요|어요|해요|예요|이에요|네요|군요|지요|죠|게요|나요|래요|데요|거든요|걸요|까요|서요|고요|라고요|다고요)" + _KOREAN_END_BOUNDARY)


def korean_register_mix(text: str) -> tuple[int, int]:
    body = without_glosses(text)
    formal = sum(ending == "습" or (ord(ending) - ord("가")) % 28 == 17
                 for ending in _KOREAN_FORMAL.findall(body))
    return formal, len(_KOREAN_POLITE.findall(body))


_KOREAN_PARENS = re.compile(r"[（(]([^()（）]+)[）)]")
_LATIN_BEFORE_PARENS = re.compile(r"(?<![A-Za-z0-9])[A-Za-z][A-Za-z0-9 /’'&.,+–-]*$")
_LATIN_GLOSS = re.compile(r"[A-Za-z][A-Za-z0-9 /’'&.,+–-]*")
_KOREAN_NOUN = re.compile(r"[가-힣]+(?: [가-힣]+){0,3}")
_KOREAN_CLAUSE = re.compile(r"(?:[.!?。？！…;:]|[가-힣](?:니다|니까|아요|어요|해요|세요|십시오))$")


def repair_korean_glosses(result, source):
    """Swap localized noun phrases with a verifiable English term on their left."""
    from glossary import Term, contains
    repairs = []
    for gloss in _KOREAN_PARENS.finditer(result):
        local = gloss[1].strip()
        if not re.search(r"[가-힣]", local):
            continue
        latin = _LATIN_BEFORE_PARENS.search(result[:gloss.start()].rstrip())
        if latin is None:
            continue
        original = latin[0]
        if (_KOREAN_NOUN.fullmatch(local) and not _KOREAN_CLAUSE.search(local)
                and len(original) <= 120 and contains(source, Term(original))):
            repairs.append((latin.start(), gloss.end(), original, local))
        else:
            raise TranslationValidationError("韩语括注方向反了，无法无歧义地调换", "korean_gloss")
    for start, end, original, local in reversed(repairs):
        result = result[:start] + f"{local}({original})" + result[end:]
    return result, [(original, local) for _, _, original, local in repairs]


def korean_source_glosses(result, source):
    """Quote only literal English and reject clearly detached glosses."""
    from glossary import Term, contains
    def anchor(match):
        original = match[1].strip()
        if not _LATIN_GLOSS.fullmatch(original):
            return match[0]
        if not contains(source, Term(original)):
            return ""
        left = result[:match.start()].rstrip()
        if not left or _KOREAN_CLAUSE.search(left):
            raise TranslationValidationError("韩语英文括注未紧贴译名，落在断句或句末之后", "korean_gloss")
        if left.casefold().endswith(original.casefold()):
            return ""
        return f"({original})"
    return _KOREAN_PARENS.sub(anchor, result).strip()


def diagnose_korean_register(text: str) -> None:
    formal, polite = korean_register_mix(text)
    if formal and polite:
        diag(f"[韩语同条语体混用：합니다체={formal} 해요체={polite}]")


class TranslationValidationError(ValueError):
    """A valid API response whose language or context isolation needs one correction."""
    def __init__(self, message: str, reason: str):
        super().__init__(message)
        self.reason = reason


GLOSSARY_RULE = (" <glossary> lists course-glossary and already-used terms that occur in <current>: keep each one's English in parentheses "
                 "after its translation, and where a translation is given after '=', reproduce that localized wording verbatim. "
                 "Never output the glossary itself or translate terms that are not in <current>.")


TERM_BOUNDARY_RULE = (
    " For each localized technical term followed by an original English gloss, enclose only its complete "
    "translation in [[ and ]] immediately before the English parentheses. The exact shape is [[translated term]](English term), "
    "with no nested parentheses or markers inside parentheses. Leave articles, particles and unrelated words outside [[ ]]."
)
TERM_BOUNDARY_SAMPLES = {
    "zh-Hans": "检查[[压力表]]（pressure gauge）。",
    "zh-Hant-TW": "檢查[[壓力表]]（pressure gauge）。",
    "yue-HK": "睇吓個[[壓力錶]](pressure gauge)。",
    "yue-CN": "睇下个[[压力表]](pressure gauge)。",
    "fr-FR": "Vérifiez le [[manomètre]] (pressure gauge).",
    "fr-CA": "Vérifiez le [[manomètre]] (pressure gauge).",
    "es": "Revise el [[manómetro]] (pressure gauge).",
    "es-419": "Revise el [[manómetro]] (pressure gauge).",
    "ko-KR": "[[압력계]](pressure gauge)를 확인하세요.",
    "ja-JP": "[[圧力計]]（pressure gauge）を確認してください。",
    "en": "Check the [[pressure gauge]] (manometer).",
}
SPOKEN_FIDELITY = (
    " In a quoted task, retain both the reporting action and each action in the quotation. "
    "Preserve the scope of each condition. Keep hesitations and incomplete thoughts in their original role; "
    "do not turn sentence fragments into questions, answers or added explanations."
)
PREPOSITION_EXAMPLES = {
    "ko-KR": '"from merely copying a number from the label." -> "라벨에서 숫자 하나를 옮겨 적는 데서…" ',
    "zh-Hans": '"from merely copying a number from the label." -> "从只抄下标签上的一个数字……" ',
}
_TERM_BOUNDARY = re.compile(r"\[\[([^\[\]\r\n]+)\]\](\s*[（(]([^()（）\r\n]+)[）)])")


def unmark_terms(text, source="", korean_preferred=None):
    pairs = []
    def clean(match):
        local, gloss, original = match.groups()
        # Only replace a localized span when the model marked its boundaries and it quoted
        # an exact matching current term. Unmarked text has no reliable whole-term boundary.
        fixed = korean_preferred.get(original.strip().casefold()) if korean_preferred else None
        if fixed and _KOREAN_NOUN.fullmatch(local) and not _KOREAN_CLAUSE.search(local):
            local = fixed
        pairs.append((original.strip(), local.strip()))
        return local + gloss
    cleaned = _TERM_BOUNDARY.sub(clean, text)
    cleaned = re.sub(r"\[\[([^\[\]\r\n]+)\]\]", r"\1", cleaned)
    if not pairs:
        # Safe legacy shape: a translated term with its gloss is the entire subtitle.
        standalone = re.fullmatch(r"([^()（）.!?。！？…]+?)[（(]([^()（）]+)[）)][.?!。？！…]*", cleaned)
        if standalone and source.strip(" .?!…").casefold() == standalone[2].strip().casefold():
            pairs.append((standalone[2].strip(), standalone[1].strip()))
    return cleaned, pairs


class TermMemory:
    """Accept the first validated rendering per English term and target in this class."""

    def __init__(self):
        self.by_target = {}
        self.lock = threading.Lock()
        self.journal = None

    def restore(self, journal):
        from glossary import Term
        self.journal = journal
        for event in journal.events:
            if event.get("type") != "term_memory" or event.get("target") not in TARGETS:
                continue
            known = self.by_target.setdefault(event["target"], {})
            for pair in event.get("pairs") or ():
                if isinstance(pair, list) and len(pair) == 2 and all(isinstance(x, str) and 0 < len(x) <= 120 for x in pair):
                    original, local = pair
                    known.setdefault(original.casefold(), Term(original, local))

    def remember(self, target, source, result, pairs):
        from glossary import Term, contains
        with self.lock:
            known = self.by_target.setdefault(target, {})
            added = []
            for original, local in pairs:
                term = Term(original)
                if (local and 2 <= len(original) <= 120 and len(local) <= 120
                        and original.casefold() != local.casefold() and original.casefold() not in known
                        and contains(source, term)
                        and re.search(re.escape(local) + r"\s*[（(]\s*" + re.escape(original) + r"\s*[）)]",
                                      result, re.I)):
                    known[original.casefold()] = Term(original, local)
                    added.append((original, local))
            if added and self.journal is not None:
                try:
                    with self.journal.lock:
                        if not self.journal.file.closed:
                            self.journal.append_event("term_memory", target=target, pairs=added)
                except OSError as exc:
                    diag(f"[术语记忆未保存：{type(exc).__name__}]")

    def matching(self, target, text):
        from glossary import translation_hints
        with self.lock:
            return translation_hints(text, tuple(self.by_target.get(target, {}).values()))


def glossary_options(text, terms, target, remembered):
    import glossary
    found = glossary.translation_hints(text, terms or ())
    hints = {t.text.casefold(): (t.text, t.translation_for(target)) for t in found}
    for term in remembered:
        key = term.text.casefold()
        if not hints.get(key, (None, None))[1]:
            hints[key] = (term.text, term.translation)
    return hints


def glossary_hint(text, terms, target="zh-Hans", remembered=()):
    return glossary_block(glossary_options(text, terms, target, remembered))


def glossary_block(hints):
    if not hints:
        return ""
    items = "; ".join(original + (f" = {local}" if local else "") for original, local in hints.values())
    return f"<glossary>{escape(items, quote=False)}</glossary>\n"


class ClaudeTranslator:
    def __init__(self, key=None):
        if key is None:
            key = load_anthropic_key()
        if not key:
            raise RuntimeError("--engine claude 需要 API key（环境变量 ANTHROPIC_API_KEY 或钥匙串 anthropic-api-key/livetrans）。")
        try:
            import anthropic
        except ImportError:
            raise RuntimeError(f"未安装 anthropic。请运行：uv pip install --python {Path(sys.executable)} anthropic") from None
        self.client = anthropic.Anthropic(api_key=key, timeout=15.0, max_retries=1)
        self.fallback = GoogleTranslator()
        self.term_memory = TermMemory()
        self.input_tokens = 0
        self.output_tokens = 0

    def _failure_reason(self, exc: Exception) -> str:
        # API exceptions can include request data. Never let a credential reach the log.
        key = getattr(self.client, "api_key", None)
        message = redact_key(str(exc), key if isinstance(key, str) else None)
        return f"{type(exc).__name__}: {message[:1000]}"

    def translate(self, text: str, context: list[str]) -> str:
        try:
            try:
                return self._translate_claude(text, context)
            except TranslationValidationError as exc:
                target = canonical_target(getattr(self, "target", "zh-Hans"))
                language = TARGET_LANGUAGE_NAMES.get(target, DIRECTIONS[target])
                if exc.reason == "cantonese":
                    correction = "Rewrite the current passage in naturally spoken Cantonese using the regional register above. Translate ONLY <current>."
                elif exc.reason == "korean_gloss":
                    correction = ("For each gloss, put the exact spoken English immediately after the Korean term it translates "
                                  "and before its particle or sentence ending. Use Korean(English). Never put an English gloss "
                                  "after a sentence or a clause, and keep all spoken meaning in Korean.")
                elif exc.reason == "language":
                    correction = f"Your previous output was not in {language}. Output only in {language}, apart from exact source-term glosses in parentheses."
                else:
                    correction = (f"Your previous output included context, example wording or excessive content. Output only in {language}. "
                                  "Translate ONLY <current>; never repeat <context> or examples. Translate a fragment as a fragment.")
                diag(f"[Claude 译文检查失败，纠正重试一次：{self._failure_reason(exc)}]")
                return self._translate_claude(text, [], correction=correction)
        except Exception as exc:
            diag(f"[Claude 翻译失败，本段改用 Google：{self._failure_reason(exc)}]")
            result = self.fallback.translate(text, context)
            if canonical_target(getattr(self, "target", "zh-Hans")) == "ko-KR":
                diagnose_korean_register(result)
            return result if result == FAILED else result + "（G）"

    def system_prompt(self) -> str:
        source = getattr(self, "source", "en")
        target = canonical_target(getattr(self, "target", "zh-Hans"))
        direction = DIRECTIONS[target]
        fragments = fragment_prompt(source, target)
        if target in CANTONESE_EXAMPLES:
            source_name = "Japanese" if source == "ja" else "English"
            rules = term_rule(source).split("Output shape examples", 1)[0]
            return (f"Translate ONLY the {source_name} in <current> into spoken Cantonese. "
                    "<context> may resolve a pronoun or term, but never output its wording or content. "
                    "Translate every clause and trailing phrase in <current>, preserving meaning, negation, numbers and uncertainty. "
                    "Keep distinctions such as overweight (超重) and obesity (肥胖). "
                    + fragments +
                    "Never infer rankings, comparisons or their missing predicates. "
                    "Keep unclear names and acronyms as spoken without expanding or explaining them. "
                    f"{direction}。口吻示例（淨係示範語氣，唔好照抄）：{CANTONESE_EXAMPLES[target]} "
                    + rules + "Output only the translation of <current>, without any heading or explanation.")
        if target in TARGET_LANGUAGE_NAMES:
            language = TARGET_LANGUAGE_NAMES[target]
            source_name = "Japanese" if source == "ja" else "English"
            # Reuse the original term rules, omitting their mixed-language examples.
            rules = term_rule(source).split("Output shape examples", 1)[0]
            example = (TARGET_EXAMPLES_JA if source == "ja" else TARGET_EXAMPLES).get(target)
            examples = (f' Format example only; never reuse its wording: '
                        f'"{ "看護師が脈拍を測ります。" if source == "ja" else "The nurse measures the pulse." }" -> {example} '
                        if example else "")
            if target == "ko-KR" and source == "en":
                examples = " Format examples only; never copy their wording: " + " | ".join(
                    f'"{original}" -> "{translated}"' for original, translated in KOREAN_EXAMPLES) + " "
            fidelity = ("Preserve every detail, number, unit and condition. " if target == "ko-KR" else
                        "Preserve every detail, number, unit and condition in source order. ")
            return (f"You are a classroom simultaneous interpreter. Output only in {language}. "
                    f"Translate ONLY the {source_name} inside <current>. <context> helps resolve references only; "
                    "never translate, repeat or summarise any sentence or fact from <context>. "
                    + fragments + TARGET_STYLES[target] + " " + rules + examples +
                    fidelity +
                    "Do not add clinical instructions, people, advice, explanations or other information absent from <current>. "
                    f"Output only the current translation in {language}, except exact source-term glosses in parentheses. "
                    "No prefix, quotation marks, commentary or mention of context/current.")
        if source == "ja":
            # Japanese lecture (v0.2.4): same structure as the English prompt, glosses keep the spoken Japanese.
            return ("Translate ONLY the Japanese inside <current>. Never translate, repeat or summarise <context>. "
                    "Keep all numbers, units and meaning. Do not add clinical instructions, people or details. "
                    "你是课堂同声传译。<context> 仅帮助理解指代，禁止把其中任何句子或事实输出。"
                    f"Target language: {TARGET_LANGUAGE_NAMES.get(canonical_target(getattr(self, 'target', 'zh-Hans')), 'Chinese')}. "
                    f"只把 <current> 里的日语翻译成{direction}。"
                    + fragments + term_rule("ja") +
                    "禁止加入原文没有的处置建议、人员或解释；仅输出当前这一句，数字、单位和条件必须准确。"
                    "只输出译文本身：不要前缀、不要引号、不要解释、不要提到 context 或 current。")
        return ("Translate ONLY the English inside <current>. Never translate, repeat or summarise <context>. "
                "Keep all numbers, units and meaning. Do not add clinical instructions, people or details. "
                "你是课堂同声传译。<context> 仅帮助理解指代，禁止把其中任何句子或事实输出。"
                f"只把 <current> 里的英文翻译成{direction}。"
                + fragments + TERM_RULE +
                "禁止加入原文没有的处置建议、人员或解释；仅输出当前这一句，数字、单位和条件必须准确。"
                "只输出译文本身：不要前缀、不要引号、不要解释、不要提到 context 或 current。")

    def _translate_claude(self, text: str, context: list[str], correction: str | None = None) -> str:
        target = canonical_target(getattr(self, "target", "zh-Hans"))
        japanese = getattr(self, "source", "en") == "ja"
        memory = getattr(self, "term_memory", None) if not japanese else None
        remembered = memory.matching(target, text) if memory is not None else ()
        terms = getattr(self, "glossary", None)
        preferred = glossary_options(text, terms, target, remembered)
        hints = glossary_block(preferred)
        term_format = (
            TERM_BOUNDARY_RULE + ' "Check the pressure gauge." -> ' + TERM_BOUNDARY_SAMPLES[target]
            if memory is not None else "")
        fragment = english_fragment_hint(text) if not japanese else ""
        if fragment and target in PREPOSITION_EXAMPLES:
            fragment += " Keep the phrase dependent. Do not borrow a question or predicate from the preceding sentence. "
            if fragment.startswith("This starts with a dependent prepositional phrase"):
                fragment += "Example of preserving a dependent phrase: " + PREPOSITION_EXAMPLES[target]
        fidelity = SPOKEN_FIDELITY if not japanese and target in ("ko-KR", "zh-Hans") else ""
        # While the App is quitting, a translation must not hold the save for long.
        client = self.client.with_options(timeout=5.0, max_retries=0) if correction or QUIT_REQUESTED else self.client
        response = client.messages.create(
            model=HAIKU_MODEL, max_tokens=1024,
            thinking={"type": "disabled"},          # 关思考：思考 token 按输出价计费，翻译用不上
            output_config={"effort": "low"},        # disabled 只允许在 high 及以下
            system=(term_format + "\n" if term_format else "")
                   + self.system_prompt() + GLOSSARY_RULE * bool(terms or hints)
                   + fidelity + "\n" + fragment
                   + ("\n" + correction if correction else ""),
            messages=[{"role": "user", "content":
                       ((f"<context>{escape(' '.join(context[-2:]), quote=False)}</context>\n" if context else "")
                        + hints
                        + f"<current>{escape(text, quote=False)}</current>")}],
        )
        usage = getattr(response, "usage", None)
        if usage is not None:
            self.input_tokens += getattr(usage, "input_tokens", 0) or 0
            self.output_tokens += getattr(usage, "output_tokens", 0) or 0
        result = "".join(block.text for block in response.content if getattr(block, "type", "") == "text").strip()
        if getattr(response, "stop_reason", None) == "max_tokens":
            raise ValueError("Claude translation was truncated")
        # Match leaked context markup, not the normal French/Spanish words contexte/contexto.
        leaked_context = bool(re.search(r"</?(?:context|glossary|previous_english|current)\b|\bprevious_english\b", result, re.IGNORECASE))
        leaked_context = leaked_context or bool(re.search(
            r"(?im)^\s*(?:(?:wait\s*[,—-]\s*)?I\s+(?:must|should)\s+only\s+translate\b|"
            r"(?:correct(?:ed)?|final)\s+(?:output|translation)\s*[:：])", result))
        pairs = []
        if memory is not None:
            spellings = {key: item[1] for key, item in preferred.items()} if target == "ko-KR" else None
            result, pairs = unmark_terms(result, text, spellings)
        leaked_context = leaked_context or (leaked_fewshot_ja(result, text) if japanese else leaked_fewshot(result, text))
        if target == "ko-KR" and not japanese:
            example_terms = {term for _, output in KOREAN_EXAMPLES for term in re.findall(r"\(([^()]+)\)", output)}
            glosses = set(re.findall(r"[（(]([^()（）]+)[）)]", result.lower()))
            leaked_context = leaked_context or any(not _said(term, text) for term in example_terms & glosses)
        example = (TARGET_EXAMPLES_JA if japanese else TARGET_EXAMPLES).get(target)
        terms = ("看護師", "脈拍") if japanese else ("nurse", "pulse")
        said_example_term = any(term in text for term in terms) if japanese else any(_said(term, text) for term in terms)
        if example and not said_example_term:
            flat, sample = _squash(result), _squash(example)
            size = 8 if target in ("ko-KR", "ja-JP") else 18
            leaked_context = leaked_context or any(sample[i:i + size] in flat for i in range(max(0, len(sample) - size) + 1))
        # 防串译：去掉模型偶尔加的前缀；译文长得离谱（把前文也翻了）就判失败，退回 Google
        result = re.sub(r"<[^>]{1,20}>", " ", result)
        result = re.sub(r"^(当前段落的?译文|译文|Traduction|Traducción|Translation)\s*[:：]\s*", "", result, flags=re.IGNORECASE).strip()
        if japanese:
            result = source_glosses_ja(result, text)
        elif target == "ko-KR":
            result, repaired = repair_korean_glosses(result, text)
            pairs.extend(repaired)
            if re.search(r"[（(]\s*[.。…]*$", result) and not re.search(r"[（(]\s*[.。…]*$", text):
                raise TranslationValidationError("韩语残句带未闭合的空括注", "korean_gloss")
            result = korean_source_glosses(result, text)
        else:
            result = source_glosses(result, text)
        if not result:
            raise ValueError("Claude 返回空译文")
        # 2026-11-18 v2: 20 real fr-FR/fr-CA/es/es-419 samples with cross-domain English glosses
        # measured raw ratios 1.155–1.774 (1.234–1.774 after source-gloss validation).
        # Use 1.8x + 50 for natural expansion and English glosses.
        # 8 Chinese samples (finance/law/IT/nursing) measured 0.415–0.726; 1.2x + 30 still fits.
        # 2026-11-18 v0.2.2: with the four few-shot examples, 16 sentences (4 domains, 8 targets) measured
        # raw ratios fr/es 1.457–2.092 and zh/yue 0.446–0.954; one run echoed ~500 characters for a 93-character
        # sentence and was rejected. fr/es factor raised 1.8 -> 2.0 (+50) so natural 2.1x outputs keep a margin;
        # example echoes are caught by leaked_fewshot().
        # Length is only a heuristic, not proof that the model has included prior context.
        factor, slack = (LENGTH_LIMITS_JA if japanese else LENGTH_LIMITS).get(target, (1.2, 30))
        max_length = len(text) * factor + slack
        if wrong_script(result, target):
            raise TranslationValidationError(f"Claude 译文不是目标语言 {target}", "language")
        if context_echo(result, text, getattr(self, "history", ()), target, retry=bool(correction)):
            raise TranslationValidationError("Claude 译文与前句重合，疑似串译", "context")
        if leaked_context or len(result) > max_length:
            raise TranslationValidationError(f"Claude 译文疑似串译（{len(result)} 字 / 原文 {len(text)} 字符）", "context")
        if target in CANTONESE_EXAMPLES and cantonese_register(result, target) == "mandarin":
            raise TranslationValidationError(f"Claude 译文出现普通话书面标记 {target}", "cantonese")
        if target == "ko-KR":
            diagnose_korean_register(result)
        if memory is not None:
            memory.remember(target, text, result, pairs)
        return result


# Output length limit = len(English) * factor + slack (characters).
# 2026-11-18 v0.2.3: 8 sentences (nursing, finance, law, IT, filler) per target measured raw ratios ko-KR 0.561-1.140 and
# ja-JP 0.537-1.216; the high end comes from English glosses in brackets, so CJK targets with glosses get 1.5x + 30.
LENGTH_LIMITS = {"fr-FR": (2.0, 50), "fr-CA": (2.0, 50), "es": (2.0, 50), "es-419": (2.0, 50),
                 "zh-Hans": (1.2, 30), "zh-Hant-TW": (1.2, 30), "yue-HK": (1.2, 30), "yue-CN": (1.2, 30),
                 "ko-KR": (1.5, 30), "ja-JP": (1.5, 30)}


# Japanese lectures: limit = len(Japanese) * factor + slack. 2026-11-18 (v0.2.4): 6 sentences (nursing, finance, law,
# IT, assignment, filler) per target measured zh-Hans 0.87-1.24, ko-KR 1.23-1.74, en 1.19-3.53 (English is much longer
# than Japanese in characters; Japanese glosses add more). Cantonese/Traditional share the Chinese limit.
LENGTH_LIMITS_JA = {"zh-Hans": (2.0, 30), "zh-Hant-TW": (2.0, 30), "yue-HK": (2.0, 30), "yue-CN": (2.0, 30),
                    "ko-KR": (2.2, 30), "en": (4.5, 50)}


@dataclass
class Segment:
    audio: np.ndarray
    offset: float
    voiced: float


class VAD:
    """能量 VAD；带 240ms 前卷，720ms 尾静音，最长 12 秒。"""
    def __init__(self, threshold: float, emit, adaptive: bool = False):
        self.threshold = threshold
        self.emit = emit
        # 自适应门槛：取最近约 30 秒音量的第 10 百分位当"背景底噪"（说话间隙、敲键盘的瞬响都不会把它顶高），
        # 门槛＝底噪×2.5，夹在 0.012–0.03 之间（0.03 以上会漏掉老师的声音，11/17 课上实测）
        self.adaptive = adaptive
        self.history = deque(maxlen=int(30 * RATE / FRAME))
        self.fed = 0
        self.preroll = deque(maxlen=8)
        self.frames = []
        self.length = self.quiet = self.voiced = self.position = 0
        self.start = 0

    def feed(self, audio: np.ndarray):
        rms = float(np.sqrt(np.mean(audio * audio)))
        if self.adaptive:
            self.history.append(rms)
            self.fed += 1
            if self.fed % 25 == 0 and len(self.history) >= 25:
                floor = float(np.percentile(self.history, 10))
                new = min(0.03, max(0.012, floor * 2.5))
                if abs(new - self.threshold) > 0.002:
                    diag(f"门槛自动调整：底噪 {floor:.4f} → 门槛 {new:.4f}")
                self.threshold = new
        speech = rms >= self.threshold
        if not self.frames:
            if not speech:
                self.preroll.append(audio)
                self.position += len(audio)
                return
            self.frames = list(self.preroll)
            self.length = sum(map(len, self.frames))
            self.start = self.position - self.length
            self.preroll.clear()
        self.frames.append(audio)
        self.length += len(audio)
        self.voiced += len(audio) if speech else 0
        self.quiet = 0 if speech else self.quiet + len(audio)
        self.position += len(audio)
        if self.quiet >= int(0.7 * RATE) or self.length >= 12 * RATE:
            self.flush()

    def flush(self):
        if self.frames:
            if self.length >= 0.5 * RATE and self.voiced >= 0.2 * RATE:
                self.emit(Segment(np.concatenate(self.frames), self.start / RATE, self.voiced / RATE))
            self.frames = []
            self.length = self.quiet = self.voiced = 0


# Whisper's typical Japanese hallucinations on silence/noise (subtitle credits and sign-offs).
HALLUCINATIONS_JA = {"ご視聴ありがとうございました", "ご清聴ありがとうございました", "チャンネル登録お願いします",
                     "チャンネル登録よろしくお願いします", "最後までご視聴いただきありがとうございました", "字幕"}


def filter_asr(result: dict, source: str = "en", *, rejected=None) -> str:
    accepted = []
    segments = result.get("segments", [])
    if rejected is not None and not segments:
        rejected.append({"reason": "empty_result"})
    for segment in segments:
        text = segment.get("text", "").strip()
        if source == "ja":
            normalized = re.sub(r"[\s\W_]+", "", unicodedata.normalize("NFKC", text))
            hallucination = normalized in HALLUCINATIONS_JA
        else:
            normalized = re.sub(r"[^a-z0-9 ]", "", text.lower())
            normalized = " ".join(normalized.split())
            hallucination = normalized in HALLUCINATIONS
        scores = {key: float(segment.get(key, 0)) for key in ("no_speech_prob", "avg_logprob", "compression_ratio")}
        if not normalized:
            reason = "empty_result"
        elif hallucination:
            reason = "hallucination_blacklist"
        elif scores["no_speech_prob"] > 0.6 or scores["avg_logprob"] < -1.0 or scores["compression_ratio"] > 2.4:
            reason = "low_confidence"
        else:
            accepted.append(text)
            continue
        if rejected is not None:
            rejected.append({"reason": reason, **{key: round(value, 6) for key, value in scores.items() if math.isfinite(value)}})
    return " ".join(accepted)


def language_scores(probabilities, source):
    if isinstance(probabilities, str):
        probabilities = {probabilities: 1.0}
    top = max(probabilities, key=probabilities.get, default="?")
    return {"source": source, "detected": top, "source_probability": round(float(probabilities.get(source, 0)), 6),
            "detected_probability": round(float(probabilities.get(top, 0)), 6)}


# v0.4.9: whether Whisper rewrites the English or only gates the language (env override, for bench/real-Intel tests).
# Bench 2026-11-25, front+back rows: large-v3 rewrite WER 11.0% / terms 85.2%; Whisper small rewrite (Intel) 21.9% /
# 64.2%; small as language gate only, keeping Apple's English, 23.4% / 56.5%. Gate-only was not better (terms
# significantly worse) even with Apple's newer recognizer, and Intel only gets the legacy one, so both CPUs rewrite.
WHISPER_REFINE = os.environ.get("LIVETRANS_WHISPER_REFINE", "1") == "1"

class MLXWhisperASR:
    """Apple silicon: Whisper large-v3 on the GPU through MLX."""
    def __init__(self):
        started = time.perf_counter()
        import mlx.core as mx
        mx.set_cache_limit(4 * 1024**3)  # 必须先限缓存，再导入/加载模型
        folder = cached_model()
        if folder is None:
            raise RuntimeError(tr("model_incomplete"))
        self.model = str(folder)
        module = importlib.import_module("mlx_whisper.transcribe")
        self.transcribe = module.transcribe
        model = module.ModelHolder.get_model(self.model, mx.float16)
        mx.eval(model.parameters())
        loaded = time.perf_counter()
        self.recognize(np.zeros(RATE, dtype=np.float32))
        warmed = time.perf_counter()
        diag(f"模型加载：{loaded - started:.3f}s；预热：{warmed - loaded:.3f}s；合计：{warmed - started:.3f}s；MLX 缓存上限：4 GiB")

    def recognize(self, audio, language="en", prompt=None):
        # prompt：课程术语表挑出的词（v0.4.0），作为 Whisper 的 initial_prompt 偏置拼写。
        return self.transcribe(audio, path_or_hf_repo=self.model, language=language, task="transcribe",
                               verbose=None, temperature=0.0, condition_on_previous_text=False, initial_prompt=prompt,
                               no_speech_threshold=0.6, logprob_threshold=-1.0,
                               compression_ratio_threshold=2.4, word_timestamps=False)

    def detect_language(self, audio):
        """Backlog mode still checks language before accepting Apple English."""
        import mlx.core as mx
        from mlx_whisper.audio import log_mel_spectrogram, pad_or_trim, N_FRAMES, N_SAMPLES
        module = importlib.import_module("mlx_whisper.transcribe")
        model = module.ModelHolder.get_model(self.model, mx.float16)
        mel = log_mel_spectrogram(audio, n_mels=model.dims.n_mels, padding=N_SAMPLES)
        mel = pad_or_trim(mel, N_FRAMES, axis=-2).astype(mx.float16)
        _, probabilities = model.detect_language(mel)
        return probabilities



class CT2WhisperASR:
    """Intel Macs (v0.4.9): MLX has no Intel build, so Whisper small runs on the CPU through CTranslate2.

    Same interface and result shape as MLXWhisperASR, so the language gate, filter_asr and the Apple-fragment
    protection work unchanged. Decoding settings mirror mlx_whisper's: greedy, temperature 0, same thresholds.
    Each Whisper call encodes a 30 s window, which dominates CPU time; recognize(language=None) right after
    detect_language on the same audio reuses that detection instead of encoding a third time."""

    def __init__(self):
        started = time.perf_counter()
        folder = cached_model()
        if folder is None:
            raise RuntimeError(tr("model_incomplete"))
        from faster_whisper import WhisperModel
        # Physical cores: the Apple speech recognizer shares the CPU on Intel, which has no Neural Engine.
        self.threads = max(2, (os.cpu_count() or 4) // 2)
        self.model = WhisperModel(str(folder), device="cpu", compute_type="int8", cpu_threads=self.threads)
        self.last = None  # (audio, probabilities) of the latest detect_language call
        loaded = time.perf_counter()
        self.recognize(np.zeros(RATE, dtype=np.float32))
        warmed = time.perf_counter()
        diag(f"模型加载：{loaded - started:.3f}s；预热：{warmed - loaded:.3f}s；合计：{warmed - started:.3f}s；"
             f"Intel CPU：Whisper small int8，{self.threads} 线程")

    def recognize(self, audio, language="en", prompt=None):
        if language is None and self.last is not None and self.last[0] is audio:
            probabilities = self.last[1]
            language = max(probabilities, key=probabilities.get)
        segments, info = self.model.transcribe(
            audio, language=language, task="transcribe", beam_size=1, best_of=1, temperature=0.0,
            condition_on_previous_text=False, initial_prompt=prompt, no_speech_threshold=0.6,
            log_prob_threshold=-1.0, compression_ratio_threshold=2.4, word_timestamps=False, vad_filter=False)
        rows = [{"text": segment.text, "avg_logprob": segment.avg_logprob, "no_speech_prob": segment.no_speech_prob,
                 "compression_ratio": segment.compression_ratio, "start": segment.start, "end": segment.end}
                for segment in segments]
        return {"text": "".join(row["text"] for row in rows), "segments": rows, "language": info.language}

    def detect_language(self, audio):
        _, _, ranked = self.model.detect_language(audio)
        probabilities = {code: float(probability) for code, probability in ranked}
        self.last = (audio, probabilities)
        return probabilities


WhisperASR = CT2WhisperASR if INTEL else MLXWhisperASR

def source_allowed(probabilities, source="en"):
    """Keep only speech in the lecture language. Japanese and Chinese share kanji, and Whisper forced to Japanese
    turns Chinese speech into fluent Japanese, so for Japanese the audio itself must be detected as Japanese:
    measured p(ja)=0.998-1.000 for Japanese and p(ja)<=0.002 for Mandarin/Taiwanese Mandarin (2026-11-18)."""
    if source != "ja":
        return english_allowed(probabilities)
    if isinstance(probabilities, str):
        probabilities = {probabilities: 1.0}
    japanese = probabilities.get("ja", 0.0)
    top = max(probabilities, key=probabilities.get) if probabilities else "?"
    allowed = top == "ja" and japanese >= 0.5
    diag(f"LANG p(ja)={japanese:.6f} top={top} p(top)={probabilities.get(top, 0):.6f} accepted={allowed}")
    return allowed


def english_allowed(probabilities):
    """English whitelist: strong English confidence, allow close accent ambiguity."""
    if isinstance(probabilities, str):  # compatibility with external ASR adapters
        probabilities = {probabilities: 1.0}
    english = probabilities.get("en", 0.0)
    strongest = max(probabilities.values(), default=0.0)
    allowed = english >= 0.20 and english >= strongest * 0.70
    diag(f"LANG p(en)={english:.6f} top={max(probabilities,key=probabilities.get) if probabilities else '?'} p(top)={strongest:.6f} accepted={allowed}")
    return allowed


class Archive(Journal):
    def __init__(self, folder, title, engine, started, save_audio, resume=None, target="zh-Hans", ui_lang=None, source="en", audio_source="microphone", audio_app=""):
        super().__init__(folder, title, engine, started, resume, target, ui_lang, source, audio_source, audio_app)
        self.save_audio = save_audio

    def preview_english(self, offset: float, english: str, web_key: str, end=None):
        """Commit Apple text on the web while terminal output waits for verification."""
        with self.lock:
            self.sentence("final", offset, english, web_key, end=end)
            scope = (self.merge_epoch, self.sentence_target(offset, web_key))
        if WEB is not None:
            stamp = (self.started + timedelta(seconds=offset)).strftime("%H:%M:%S")
            WEB.final(web_key, stamp, english)
        return scope

    def merge_english(self, previous, following, english):
        row = self.merge(self.key(previous["start"], previous["id"]),
                         self.key(following["start"], following["id"]), english, following["end"],
                         following_english=following["english"])
        try:
            self.render()
        except OSError as exc:
            diag(f"合并已写入 JSONL，Markdown 将在下一次写入时重建：{exc}")
        if WEB is not None:
            WEB.merge(previous["id"], following["id"], row["stamp"], english, row["target"])
        if hasattr(self, "display"):
            self.display.permanent(f"[{row['stamp']}] {english}")

    def discard_english(self, web_key: str, preserve=False):
        if not preserve:
            self.record("discard", id=self.key(0, web_key))
        if WEB is not None:
            WEB.discard(web_key)

    def show_english(self, offset: float, english: str, web_key: str | None = None, end=None):
        """识别完立即持久化英文，再上屏，不等翻译。"""
        self.sentence("en", offset, english, web_key, end=end)
        stamp = (self.started + timedelta(seconds=offset)).strftime("%H:%M:%S")
        if WEB is not None:
            WEB.en(web_key if web_key is not None else f"{offset:.3f}", stamp, english)
        if hasattr(self, "display"):
            line = f"\033[90m{stamp}\033[0m \033[1;97m{english}\033[0m" if self.display.color else f"[{stamp}] {english}"
            self.display.permanent(line)
            return
        with PRINT_LOCK:
            if sys.stdout.isatty() and "NO_COLOR" not in os.environ:
                print(f"\033[90m{stamp}\033[0m \033[1;97m{english}\033[0m", flush=True)
            else:
                print(f"[{stamp}] {english}", flush=True)

    def append(self, offset: float, english: str, translation: str, web_key: str | None = None):
        stamp = (self.started + timedelta(seconds=offset)).strftime("%H:%M:%S")
        target = self.sentence_target(offset, web_key)
        self.translated(offset, english, translation, web_key)
        if WEB is not None:
            WEB.translation(web_key if web_key is not None else f"{offset:.3f}", translation, target)
        if hasattr(self, "display"):
            line = f"      \033[90m{translation}\033[0m\n" if self.display.color else f"      {translation}\n"
            self.display.permanent(line)
            return
        with PRINT_LOCK:
            if sys.stdout.isatty() and "NO_COLOR" not in os.environ:
                print(f"      \033[90m{translation}\033[0m\n", flush=True)
            else:
                print(f"{translation}\n", flush=True)


def segment_loop(raw, segments, args, archive, errors):
    wav = None
    wav_file = None
    try:
        if args.save_audio:
            # 独占创建；绝不覆盖已有录音。
            audio_path = archive.path.with_suffix(".wav")
            if audio_path.exists():
                audio_path = archive.path.with_name(archive.path.stem + "-" + archive.run[:8] + ".wav")
            wav_file = audio_path.open("xb")
            wav = wave.open(wav_file, "wb")
            wav.setnchannels(1)
            wav.setsampwidth(2)
            wav.setframerate(RATE)
        def emit(segment):
            segments.put(segment)  # 无上限，不因 ASR/网络慢而丢弃
            pending = segments.qsize()
            if pending >= 3:
                diag(f"识别翻译待处理：{pending} 段（音频已排队）")
        vad = VAD(args.threshold or 0.015, emit, adaptive=args.threshold is None)
        calibration = []
        samples = 0
        calibrated = not args.calibrate or args.threshold is not None
        def finish_calibration():
            nonlocal calibrated
            if not calibration:
                return
            energies = [float(np.sqrt(np.mean(block * block))) for block in calibration]
            # 文件开头可能就是讲话；低分位并封顶避免把语音全当环境噪声。
            percentile = 20 if args.input_file else 75
            ceiling = 0.03 if args.input_file else 0.15
            noise = float(np.percentile(energies, percentile))
            vad.threshold = min(ceiling, max(0.006, noise * 3))
            diag(f"环境校准：噪声 RMS={noise:.5f}，阈值={vad.threshold:.5f}（已保留并重放校准音频）")
            calibrated = True
            for block in calibration:
                vad.feed(block)
            calibration.clear()
        if calibrated:
            diag(f"VAD 阈值：{vad.threshold:.5f}")
        else:
            diag("正在校准环境噪声（1.5 秒），麦克风模式请先保持安静。")
        while True:
            block = raw.get()
            if block is STOP:
                break
            if block is RESET:
                vad.flush()
                vad.preroll.clear()
                continue
            if wav:
                pcm = (np.clip(block, -1, 1) * 32767).astype("<i2").tobytes()
                wav.writeframes(pcm)
            if not calibrated:
                calibration.append(block)
                samples += len(block)
                if samples >= 1.5 * RATE:
                    finish_calibration()
            else:
                vad.feed(block)
        if not calibrated:
            finish_calibration()
        vad.flush()
    except Exception as exc:
        errors.append(f"切段/录音存档失败：{exc}")
        diag(errors[-1])
        args.stop.set()
    finally:
        try:
            if wav:
                wav.close()
            if wav_file:
                wav_file.close()
        except Exception as exc:
            errors.append(f"关闭 WAV 存档失败：{exc}")
            diag(errors[-1])
        finally:
            segments.put(STOP)


def worker_loop(segments, translator, archive, ready, errors, stats):
    try:
        asr = WhisperASR()
    except Exception as exc:
        errors.append(f"模型初始化失败：{exc}")
        ready.set()
        return
    ready.set()
    context = deque(maxlen=3)
    jobs: queue.Queue = queue.Queue()

    def translate_loop():
        while True:
            job = jobs.get()
            if job is STOP:
                return
            offset, line, ctx, queued_at = job
            text, target = line["en"], line["target"]
            history = [(item["en"], item["translation"]) for item in ctx
                       if item["target"] == target and "translation" in item]
            if drain_expired():
                continue  # quitting: the English is saved; the translation is retried when the class is resumed
            requested = time.perf_counter()
            try:
                translation = translate_for(translator, text, [item["en"] for item in ctx], target, history)
            except Exception as exc:
                diag(f"翻译失败，保留原文并继续：{type(exc).__name__}: {exc}")
                translation = FAILED
            finally:
                diag("TRANSLATION_TIMING " + json.dumps({"start": offset, "queue_seconds": round(requested - queued_at, 4),
                                                         "request_seconds": round(time.perf_counter() - requested, 4)}))
            if translation == FAILED:
                stats["translation_failures"] += 1
            try:
                archive.append(offset, text, translation)
                line["translation"] = translation
            except Exception as exc:
                errors.append(f"写存档失败：{exc}")

    tthread = threading.Thread(target=translate_loop, daemon=True)
    tthread.start()
    while True:
        segment = segments.get()
        if segment is STOP:
            jobs.put(STOP)
            tthread.join()
            return
        started = time.perf_counter()
        try:
            result = asr.recognize(segment.audio, language=None)
            decoded = time.perf_counter()
            probabilities = asr.detect_language(segment.audio)
            detected = time.perf_counter()
            decode_seconds = decoded - started
            language_seconds = detected - decoded
            passes = 1
            lang = max(probabilities, key=probabilities.get)
            if not source_allowed(probabilities, SOURCE):
                stats["asr"] += 1
                diag(f"ASR #{stats['asr']} 语种={lang} p({SOURCE})={probabilities.get(SOURCE,0):.5f} → 不是授课语言，已屏蔽")
                diag("ASR_TIMING " + json.dumps({"start": segment.offset, "language_seconds": round(language_seconds, 4),
                                                  "decode_seconds": round(decode_seconds, 4), "passes": passes}))
                diag("ASR_DISCARD " + json.dumps({"start": segment.offset, "reason": "language_gate",
                                                  **language_scores(probabilities, SOURCE)}))
                continue
            if result.get("language") != SOURCE:
                decode_started = time.perf_counter()
                result = asr.recognize(segment.audio, language=SOURCE)
                decode_seconds += time.perf_counter() - decode_started
                passes += 1
            diag("ASR_TIMING " + json.dumps({"start": segment.offset, "language_seconds": round(language_seconds, 4),
                                              "decode_seconds": round(decode_seconds, 4), "passes": passes}))
            elapsed = time.perf_counter() - started
            rejected = []
            text = filter_asr(result, SOURCE, rejected=rejected)
            stats["asr"] += 1
            diag(f"ASR #{stats['asr']} 语种={lang} 音频={len(segment.audio) / RATE:.2f}s 识别={elapsed:.3f}s "
                f"{'通过' if text else '过滤'} 待处理={segments.qsize()}")
            if not text:
                diag("ASR_DISCARD " + json.dumps({"start": segment.offset, "reason": rejected[0]["reason"],
                                                  "segments": rejected, **language_scores(probabilities, SOURCE)}))
                continue
            archive.show_english(segment.offset, text, end=segment.offset + len(segment.audio) / RATE)
            line = {"en": text, "target": archive.sentence_target(segment.offset)}
            jobs.put((segment.offset, line, list(context), time.perf_counter()))
            context.append(line)
        except Exception as exc:
            errors.append(f"本段识别或写入失败（{segment.offset:.2f}s）：{type(exc).__name__}: {exc}")
            diag(errors[-1])


def file_source(path: Path, raw, stop, speed=0):
    ffmpeg = shutil.which("ffmpeg") or str(Path.home() / ".local/bin/ffmpeg")
    # stderr 用临时文件避免子进程管道填满；全程流式读取，不把整场录音载入内存。
    import tempfile
    with tempfile.TemporaryFile() as error_file:
        process = subprocess.Popen([ffmpeg, "-nostdin", "-v", "error", "-i", str(path),
                                    "-f", "f32le", "-acodec", "pcm_f32le", "-ar", str(RATE),
                                    "-ac", "1", "pipe:1"], stdout=subprocess.PIPE, stderr=error_file)
        try:
            started = time.perf_counter()
            samples = 0
            while not stop.is_set():
                data = process.stdout.read(FRAME * 4)
                if not data:
                    break
                if speed:
                    due = started + samples / RATE / speed
                    if stop.wait(max(0, due - time.perf_counter())):
                        break
                raw.put(np.frombuffer(data, dtype="<f4").copy())
                samples += len(data) // 4
            if stop.is_set() and process.poll() is None:
                process.terminate()
            code = process.wait()
            if code and not stop.is_set():
                error_file.seek(0)
                raise RuntimeError("ffmpeg 解码失败：" + error_file.read().decode(errors="replace")[:2000])
        finally:
            process.stdout.close()
            if process.poll() is None:
                process.terminate()
                process.wait()


def import_terms(paths, target):
    """从课件导入术语到课程术语表；有 key 用 Claude Haiku 挑词，没有就用规则兜底。返回 (新增, 总数)。"""
    import glossary
    text = "\n".join(glossary.read_document(path) for path in paths)
    key = load_anthropic_key()
    client = None
    if key:
        import anthropic
        client = anthropic.Anthropic(api_key=key, timeout=60.0, max_retries=1)
    try:
        terms = glossary.extract_terms(text, client)
    except Exception as exc:
        diag(f"Claude 提取术语失败，改用规则：{type(exc).__name__}")
        terms = glossary.heuristic_terms(text)
    return glossary.merge_into(target, terms)


def device_value(value):
    try:
        return int(value)
    except ValueError:
        return value


def build_parser():
    parser = argparse.ArgumentParser(description=tr("cli_description"))
    config = load_config()
    parser.add_argument("--version", action="version", version=VERSION)
    parser.add_argument("--source", choices=list(SOURCES), default=config.get("source", "en"), help=tr("cli_source"))
    parser.add_argument("--target", type=canonical_target, choices=list(TARGETS), default=None)
    parser.add_argument("--ui-lang", choices=list(UI_LANGUAGES), default=config.get("ui_lang") or system_language())
    parser.add_argument("--resume", type=Path, help=tr("cli_resume"))
    parser.add_argument("--summarize", type=Path, help=tr("cli_summarize"))
    parser.add_argument("--engine", choices=["google", "claude"], default=None,
                        help=tr("cli_engine"))
    parser.add_argument("--asr", choices=["apple", "whisper"], default="apple",
                        help=tr("cli_asr"))
    parser.add_argument("--file-speed", type=float, default=None,
                        help=tr("cli_speed"))
    parser.add_argument("--audio-source", choices=["microphone", "system", "app"], default="microphone", help=tr("audio_source_label"))
    parser.add_argument("--audio-app", default="", help=tr("audio_select_app"))
    parser.add_argument("--device", type=device_value, help=tr("cli_device"))
    parser.add_argument("--share", action="store_true", help=tr("cli_share"))
    parser.add_argument("--overlay", action="store_true", help=tr("cli_overlay"))
    parser.add_argument("--no-web", action="store_true", help=tr("cli_no_web"))
    # App window mode (v0.2.2): the native App embeds the page; do not open a browser, report the URL on stdout.
    parser.add_argument("--app-mode", action="store_true", help=argparse.SUPPRESS)
    parser.add_argument("--host-pid", type=int, help=argparse.SUPPRESS)
    parser.add_argument("--home-url", default=None, help=argparse.SUPPRESS)
    parser.add_argument("--threshold", type=float, help=tr("cli_threshold"))
    parser.add_argument("--calibrate", action=argparse.BooleanOptionalAction, default=False, help=tr("cli_calibrate"))
    parser.add_argument("--title", default=tr("course_default"), help=tr("cli_title"))
    parser.add_argument("--archive-dir", type=Path, default=Path(config.get("archive_dir", str(ARCHIVES))))
    parser.add_argument("--save-audio", action="store_true", help=tr("cli_audio"))
    parser.add_argument("--input-file", type=Path, help=tr("cli_file"))
    parser.add_argument("--glossary", type=Path, default=None, help=argparse.SUPPRESS)
    parser.add_argument("--import-terms", type=Path, nargs="+", default=None, help=argparse.SUPPRESS)
    parser.add_argument("--list-devices", action="store_true", help=tr("cli_devices"))
    return parser


class ClassStop(threading.Event):
    """Normal controls wake waiters immediately. Signal callbacks only set a boolean."""
    signaled = False

    def is_set(self):
        return self.signaled or super().is_set()

    def wait(self, timeout=None):
        deadline = None if timeout is None else time.monotonic() + timeout
        while not self.is_set():
            remaining = .2 if deadline is None else min(.2, deadline - time.monotonic())
            if remaining <= 0:
                break
            super().wait(remaining)
        return self.is_set()


QUIT_REQUESTED = False
DRAIN_SECONDS = 15.0
DRAIN_DEADLINE: float | None = None


def drain_expired() -> bool:
    global DRAIN_DEADLINE
    if not QUIT_REQUESTED:
        return False
    if DRAIN_DEADLINE is None:
        DRAIN_DEADLINE = time.monotonic() + DRAIN_SECONDS
    return time.monotonic() >= DRAIN_DEADLINE


def watch_parent(parent_pid: int, poll: float = 1.0) -> threading.Thread:
    """If the App/host that launched us disappears (even by SIGKILL), shut down through the normal SIGTERM path."""
    def run():
        while True:
            time.sleep(poll)
            if os.getppid() != parent_pid:
                os.kill(os.getpid(), signal.SIGTERM)
                return
    thread = threading.Thread(target=run, name="parent-watch", daemon=True)
    thread.start()
    return thread


def main(argv=None) -> int:
    # Parse only the UI selector first, so --help is shown in the selected interface language.
    pre = argparse.ArgumentParser(add_help=False)
    pre.add_argument('--ui-lang',choices=list(UI_LANGUAGES))
    ui_args,_ = pre.parse_known_args(argv)
    set_language(ui_args.ui_lang or load_config().get('ui_lang') or system_language())
    parser = build_parser()
    args = parser.parse_args(argv)
    set_language(args.ui_lang)
    global DIAG_PATH, WEB, SOURCE
    if args.summarize:
        args.source = record_source(args.summarize)
    config = load_config()
    if args.target is None:
        args.target = default_target(args.source, config.get("target" if args.source == "en" else "target_" + args.source))
    if args.target not in targets_for(args.source):
        parser.error(f"--target {args.target} 不能用于 --source {args.source}；可选：{', '.join(targets_for(args.source))}")
    SOURCE = args.source
    if args.summarize:
        DIAG_PATH = args.summarize.with_suffix(".log")
        summarize(args.summarize, args.target, load_anthropic_key(), diag)
        return 0
    if args.import_terms:
        import glossary
        path = glossary.course_path(args.archive_dir, args.title)
        added, total = import_terms(args.import_terms, path)
        print(f"术语表：新增 {added} 个，共 {total} 个 → {path}")
        print("LIVETRANS_GLOSSARY " + json.dumps({"added": added, "total": total, "path": str(path)}, ensure_ascii=False))
        return 0
    if args.list_devices:
        import sounddevice as sd
        default = sd.default.device[0]
        for index, device in enumerate(sd.query_devices()):
            if device["max_input_channels"]:
                print(f"{index}: {device['name']} | 输入声道={device['max_input_channels']}"
                      f" | 默认采样率={device['default_samplerate']:g}" + (" [默认]" if index == default else ""))
        return 0
    if args.threshold is not None and not 0 < args.threshold < 1:
        parser.error("--threshold 必须在 0 和 1 之间")
    import math
    if args.file_speed is not None and (not math.isfinite(args.file_speed) or args.file_speed < 0):
        parser.error("--file-speed 必须是大于等于 0 的有限数字")
    if args.file_speed is None:
        args.file_speed = 1 if args.asr == "apple" else 0
    if args.input_file and not args.input_file.is_file():
        parser.error(f"音频文件不存在：{args.input_file}")
    if not args.input_file and args.audio_source != "microphone":
        from audio_input import validate
        try: validate(args.audio_source, args.audio_app)
        except ValueError as exc: parser.error(tr(str(exc)))
    # Signals are handled before anything is spawned (tunnel, overlay, caffeinate), so a quit at any moment
    # takes the normal cleanup path below instead of Python's default immediate exit.
    args.stop = ClassStop()

    def interrupt(signum, frame):
        # Never take a lock or write a log from a signal handler. Repeated signals
        # leave the flags set and the normal finally block closes the journal once.
        global QUIT_REQUESTED
        if signum == signal.SIGTERM:
            QUIT_REQUESTED = True
        args.stop.signaled = True

    previous_handler = signal.signal(signal.SIGINT, interrupt)
    signal.signal(signal.SIGTERM, interrupt)
    host_pid = args.host_pid or (os.getppid() if args.app_mode else None)
    if host_pid and host_pid > 1:
        watch_parent(host_pid)
    # key 和 SDK 在加载模型、创建文件、打开麦克风之前检查。
    key = load_anthropic_key() if args.engine != "google" else None
    if args.engine is None:
        args.engine = "claude" if key else "google"
    translator = GoogleTranslator() if args.engine == "google" else ClaudeTranslator(key or "")
    translator.source = args.source
    if hasattr(translator, "fallback"):
        translator.fallback.source = args.source
    import glossary
    args.glossary_path = glossary.resolve_path(args.glossary, config, args.archive_dir, args.title)
    if args.source == "en":
        translator.glossary = glossary.load(args.glossary_path)
    else:
        args.glossary_path = None  # 术语表目前只支持英语授课
    if args.source == "ja" and args.asr == "apple" and (
            INTEL or int((__import__("platform").mac_ver()[0] or "0").split(".")[0]) < 26):
        # Apple's on-device Japanese model (SpeechAnalyzer) needs macOS 26, and x86_64 processes do not get it at all
        # (measured under Rosetta 2026-11-25: modernInstalled=false, legacy ja-JP not on-device), so Whisper segment
        # mode handles Japanese instead.
        args.asr = "whisper"
        args.japanese_fallback = "japanese_asr_unavailable_intel" if INTEL else "japanese_asr_unavailable"
    if args.resume and record_source(args.resume) != args.source:
        parser.error("--resume 的记录与 --source 的授课语言不同")
    if args.input_file:
        source_name = f"音频文件：{args.input_file}（不使用麦克风）"
    elif args.audio_source != "microphone":
        source_name = tr("audio_" + args.audio_source) + (" · " + args.audio_app if args.audio_source == "app" else "")
    else:
        import sounddevice as sd
        source_name = "输入设备：默认麦克风（断开时自动重连）"
    started = datetime.now().astimezone()
    archive = Archive(args.archive_dir.expanduser(), args.title, args.engine, started, args.save_audio, args.resume, args.target, args.ui_lang, args.source, args.audio_source, args.audio_app)
    if isinstance(translator, ClaudeTranslator) and args.source == "en":
        translator.term_memory.restore(archive)
    state = SessionState(args.title, args.target, archive, args.stop, ui_lang=args.ui_lang, source=args.source)
    archive.target_provider = lambda: state.target
    args.state = state
    awake = KeepAwake()
    awake.start()
    tunnel_lock = threading.Lock()
    tunnel = {"proc": None, "closed": False}

    def register_tunnel(proc):
        """Called the moment cloudflared starts; returns False when the class is already closing."""
        with tunnel_lock:
            if tunnel["closed"]:
                return False
            tunnel["proc"] = proc
            return True

    def close_tunnel():
        with tunnel_lock:
            tunnel["closed"] = True
            proc, tunnel["proc"] = tunnel["proc"], None
        if proc is not None:
            from webview import stop_tunnel
            try:
                stop_tunnel(proc)
            except (OSError, subprocess.TimeoutExpired) as exc:
                diag(f"分享隧道关闭失败：{type(exc).__name__}")
    owns_web = False
    DIAG_PATH = archive.path.with_suffix(".log")
    if not args.input_file and not args.no_web:
        try:
            from webview import WebView
            WEB = WebView()
            owns_web = True
            WEB.overlay_host_pid = host_pid
            WEB.recap_available = bool(key)
            WEB.bind_state(state)
            WEB.check_assist_key = True
            threading.Thread(target=WEB.watch_assist_key, daemon=True).start()
            WEB.glossary = glossary.load(args.glossary_path)
            if args.app_mode:
                WEB.home_url = args.home_url
                print("LIVETRANS_URL " + WEB.url, flush=True)
            else:
                subprocess.run(["open", WEB.url], check=False)
            diag(f"网页提词器：{WEB.url}")
            if args.overlay and not args.stop.is_set():
                try:
                    WEB.open_overlay()
                except Exception as exc:
                    WEB.push({"type":"notice", "key":"overlay_missing"})
                    diag(f"悬浮字幕启动失败：{type(exc).__name__}")
            if args.share and not args.stop.is_set():
                # The tunnel needs 10-50 s; it is opened in the background so listening starts at once.
                from webview import start_tunnel

                def open_share():
                    try:
                        _, share_url = start_tunnel(WEB.port, archive.path.with_suffix(".tunnel.log"), WEB.share_token,
                                                    register=register_tunnel, stop=args.stop)
                    except Exception as exc:
                        share_url = None
                        diag(f"分享隧道启动失败：{type(exc).__name__}: {exc}")
                    if share_url and not args.stop.is_set():
                        WEB.push({"type": "share", "url": share_url})
                        if WEB.share_url != share_url:
                            return  # The class ended while the tunnel was starting up.
                        subprocess.run(["pbcopy"], input=share_url.encode(), check=False)
                        diag(f"朋友观看地址（已复制到剪贴板）：{share_url}")
                        log(f"\033[90m朋友观看地址（已复制）：{share_url}\033[0m")
                    else:
                        close_tunnel()
                        if not args.stop.is_set():
                            diag("分享隧道没开起来，见 .tunnel.log")
                threading.Thread(target=open_share, name="share-tunnel", daemon=True).start()
        except Exception as exc:
            diag(f"网页提词器启动失败：{exc}")
    if WEB is not None:
        WEB.bind_state(state)
        if getattr(args, "japanese_fallback", False):
            WEB.push({"type": "notice", "key": args.japanese_fallback})
    raw, segments = queue.SimpleQueue(), queue.SimpleQueue()
    state.on_pause = lambda: raw.put(RESET)
    ready = threading.Event()
    errors = []
    stats = {"asr": 0, "translation_failures": 0, "overflow": 0}
    args.audio_stats = stats
    pipeline = None
    if args.asr == "apple":
        from apple_stream import ApplePipeline
        pipeline = ApplePipeline(sys.modules[__name__], args, translator, archive, errors, stats)
        worker = threading.Thread(target=pipeline.worker, args=(ready,), name="apple-asr")
    else:
        worker = threading.Thread(target=worker_loop, args=(segments, translator, archive, ready, errors, stats), name="asr-translation")
    segmenter = None
    recovery = None
    try:
        diag(f"{source_name}\n授课语言：{args.source}\n识别：{args.asr}\n引擎：{args.engine}\n存档：{archive.path}\n加载并预热模型中……")
        worker.start()
        while not ready.wait(0.2):
            pass
        if errors:
            raise RuntimeError("识别组件初始化失败")
        # 时间戳从开始接收音频算起，排除预热等待时间。
        archive.started = datetime.now().astimezone()
        if pipeline:
            segmenter = threading.Thread(target=pipeline.feed, args=(raw,), name="apple-audio-writer")
        else:
            segmenter = threading.Thread(target=segment_loop, args=(raw, segments, args, archive, errors), name="vad-audio-writer")
        segmenter.start()
        if args.resume and not args.stop.is_set():
            # Earlier failed sentences are retried in the background with their original target; listening does not wait.
            def run_recovery():
                try:
                    archive.recover(translator, diag, stop=lambda: QUIT_REQUESTED)
                except Exception as exc:
                    diag(f"补翻失败：{type(exc).__name__}: {exc}")
            recovery = threading.Thread(target=run_recovery, name="recover", daemon=True)
            recovery.start()
        if not args.stop.is_set():
            diag("开始收音")
            print("● "+tr("listening"), flush=True)
            if args.input_file:
                file_source(args.input_file, AudioGate(raw, state, RESET), args.stop, args.file_speed)
            else:
                def notice(text):
                    diag(text)
                    if WEB is not None: WEB.push({"type":"notice", **text} if isinstance(text,dict) else {"type":"notice", "text":text})
                if args.audio_source == "microphone":
                    microphone_source(sd, args, AudioGate(raw, state, RESET), archive, notice)
                else:
                    from audio_input import system_audio_source
                    system_audio_source(args, AudioGate(raw, state, RESET, keep_clock=True), archive, notice, diagnostic=diag)
    except Exception as exc:
        errors.append(f"输入失败：{type(exc).__name__}: {exc}")
        diag(errors[-1])
    finally:
        args.stop.set()
        if WEB is not None:
            WEB.stop_overlay()
        if args.stop.signaled:
            drain_expired()
            diag("已停止接收新音频，处理剩余队列")
        if segmenter:
            raw.put(STOP)
        elif worker.is_alive():
            segments.put(STOP)
        # The local classroom stays open for summaries. The public link ends with capture.
        close_tunnel()
        if segmenter:
            segmenter.join()
        while worker.is_alive():
            worker.join(0.2)
        if recovery is not None and recovery.is_alive():
            # A normal "end" lets recovery finish (bounded); a quit stops it between sentences.
            recovery.join(5 if QUIT_REQUESTED else 60)
        with archive.lock:
            archive.finish()
            archive.close()
        awake.close()
        state.end()
        signal.signal(signal.SIGINT, previous_handler)
        if stats["overflow"]:
            errors.append(f"音频设备报告 {stats['overflow']} 次状态异常（可能有输入溢出）；无法保证驱动层未丢音。")
        if WEB is not None:
            WEB.end()
        print(tr("saved"), flush=True)
        diag(f"已保存：{archive.path}\n段数：{archive.count}；ASR 调用：{stats['asr']}；翻译失败：{stats['translation_failures']}")
        if isinstance(translator, ClaudeTranslator):
            cost = translator.input_tokens * 0.10 / 1e6 + translator.output_tokens * 0.50 / 1e6
            diag(f"Claude 用量：输入 {translator.input_tokens} token，输出 {translator.output_tokens} token，约 US${cost:.4f}")
        if args.save_audio:
            diag(f"录音：{archive.path.with_suffix('.wav')}")
        for error in errors:
            diag("警告：" + error)
    try:
        if WEB is not None and not args.input_file and not QUIT_REQUESTED:
            # Keep HTTP alive after end/Ctrl+C for an explicitly requested summary.
            key = load_anthropic_key()
            WEB.enable_summary(archive.path, key, diag)
            print(tr("class_finished"), flush=True)
            try:
                while not WEB.finished.wait(0.5):
                    if QUIT_REQUESTED: break
            except KeyboardInterrupt:
                pass
    finally:
        if WEB is not None and owns_web:
            WEB.server.shutdown()
            WEB.server.server_close()
    return 1 if errors else 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as exc:
        log("错误：" + redact_key(str(exc), os.environ.get("ANTHROPIC_API_KEY")))
        sys.exit(1)
