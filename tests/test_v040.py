"""v0.4.0：课程术语表、自动增益、评测打分口径。"""
from pathlib import Path
import sys
import tempfile
import unittest
import zipfile

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "bench"))
import glossary
import livetrans as lt
from apple_stream import InputGain
import score


class GlossaryTests(unittest.TestCase):
    def test_parse_translations_comments_duplicates(self):
        terms = glossary.parse("# 注释\nfurosemide = 呋塞米\nINR\ninr\n  \nnon-blanchable erythema  # 行尾注释\nx\n")
        self.assertEqual([t.text for t in terms], ["furosemide", "INR", "non-blanchable erythema"])
        self.assertEqual(terms[0].translation, "呋塞米")
        self.assertIsNone(terms[1].translation)

    def test_selector_matches_misheard_and_skips_small_talk(self):
        terms = glossary.parse("hypokalaemia\napical pulse\nINR\nmetformin\nVRE\n")
        selector = glossary.Selector(terms)
        picked = [t.text for t in selector.pick("they lose potassium so you watch for hypo kalemia")]
        self.assertIn("hypokalaemia", picked)
        self.assertEqual(selector.pick("Did you end up going to that cafe near the library?"), [])
        # 短缩写只认完全一致：「very」不能误中 VRE
        self.assertEqual([t.text for t in selector.pick("the INR is very high")], ["INR"])

    def test_selector_remembers_two_previous_sentences(self):
        selector = glossary.Selector(glossary.parse("metformin\nglucagon\n"))
        selector.remember("Many patients are on metformin.")
        self.assertEqual([t.text for t in selector.pick("Now, the next thing.")], ["metformin"])
        selector.remember("Nothing here.")
        selector.remember("Still nothing.")
        self.assertEqual(selector.pick("Now, the next thing."), [])

    def test_prompt_and_translation_hint(self):
        self.assertIsNone(glossary.whisper_prompt([]))
        terms = glossary.parse("warfarin = 华法林\nINR\nheparin\n")
        self.assertEqual(lt.glossary_hint("Warfarin is monitored with the INR.", terms),
                         "<glossary>warfarin = 华法林; INR</glossary>\n")
        self.assertEqual(lt.glossary_hint("Nothing relevant.", terms), "")
        self.assertEqual(lt.glossary_hint("Warfarin.", None), "")

    def test_resolve_priority_and_course_file(self):
        with tempfile.TemporaryDirectory() as folder:
            folder = Path(folder)
            self.assertIsNone(glossary.resolve_path(None, {}, folder, "NUR101"))
            course = glossary.course_path(folder, "NUR101")
            glossary.merge_into(course, ["digoxin"])
            self.assertEqual(glossary.resolve_path(None, {}, folder, "NUR101"), course)
            self.assertEqual(glossary.resolve_path(None, {"glossary_file": "/x.txt"}, folder, "NUR101"), Path("/x.txt"))
            self.assertEqual(glossary.resolve_path(Path("/y.txt"), {"glossary_file": "/x.txt"}, folder, "NUR101"), Path("/y.txt"))
            self.assertEqual(glossary.course_path(folder, "a/b:c").name, "a_b_c.txt")

    def test_merge_keeps_manual_entries(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "t.txt"
            self.assertEqual(glossary.merge_into(path, ["digoxin", "INR"]), (2, 2))
            path.write_text(path.read_text() + "warfarin = 华法林")  # 他手写的、没换行
            self.assertEqual(glossary.merge_into(path, ["Digoxin", "heparin"]), (1, 4))
            terms = glossary.load(path)
            self.assertEqual([t.text for t in terms], ["digoxin", "INR", "warfarin", "heparin"])
            self.assertEqual(terms[2].translation, "华法林")

    def test_read_pptx_and_docx(self):
        with tempfile.TemporaryDirectory() as folder:
            pptx = Path(folder) / "s.pptx"
            with zipfile.ZipFile(pptx, "w") as z:
                z.writestr("ppt/slides/slide2.xml", "<p:sld><a:p><a:t>Digoxin &amp; toxicity</a:t></a:p></p:sld>")
                z.writestr("ppt/slides/slide10.xml", "<p:sld><a:p><a:t>Late slide</a:t></a:p></p:sld>")
                z.writestr("ppt/notesSlides/notesSlide1.xml", "<a:p><a:t>speaker note hypokalaemia</a:t></a:p>")
            text = glossary.read_document(pptx)
            self.assertLess(text.index("Digoxin & toxicity"), text.index("Late slide"))
            self.assertIn("hypokalaemia", text)
            docx = Path(folder) / "d.docx"
            with zipfile.ZipFile(docx, "w") as z:
                z.writestr("word/document.xml", "<w:document><w:p><w:t>Enoxaparin</w:t></w:p></w:document>")
            self.assertIn("Enoxaparin", glossary.read_document(docx))
            with self.assertRaises(ValueError):
                glossary.read_document(Path(folder) / "x.key")

    def test_heuristic_without_key(self):
        picked = glossary.heuristic_terms("Metoprolol and digoxin. Hypokalaemia risk. INR target. The patient and the nurse.")
        self.assertIn("Metoprolol", picked)
        self.assertIn("Hypokalaemia", picked)
        self.assertIn("INR", picked)
        self.assertNotIn("patient", picked)

    def test_extract_keeps_only_terms_in_slides(self):
        class Fake:
            class messages:
                @staticmethod
                def create(**_):
                    class Block:
                        type = "text"
                        text = "1. metoprolol\n- digoxin toxicity\nmade-up term\n"
                    return type("R", (), {"content": [Block()]})()
        self.assertEqual(glossary.extract_terms("Metoprolol. Digoxin toxicity.", Fake()), ["metoprolol", "digoxin toxicity"])


class InstallerTests(unittest.TestCase):
    def test_installer_copies_every_runtime_module(self):
        # v0.4.0 首版漏装 glossary.py：App 一启动就 ImportError。以后新增模块忘了加进安装清单，这里会挡住。
        import re
        script = (ROOT / "安装.command").read_text(encoding="utf-8")
        listed = set(re.search(r"for name in ([^;]+); do", script).group(1).split())
        runtime = {p.name for p in (ROOT / "src").glob("*.py")} - {"generate_i18n.py"}
        self.assertEqual(runtime - listed, set())


class GainTests(unittest.TestCase):
    def test_quiet_speech_is_raised_but_capped_and_held_in_pauses(self):
        gain = InputGain(16000)
        rng = np.random.default_rng(0)
        for i in range(1200):
            speech = (i // 40) % 2 == 0
            gain.process((rng.standard_normal(480) * (0.01 if speech else 0.002)).astype(np.float32))
        self.assertAlmostEqual(20 * np.log10(gain.gain), 17, delta=1.0)   # −40 dBFS 说话 → −23 dBFS
        very_quiet = InputGain(16000)
        for i in range(2000):
            speech = (i // 40) % 2 == 0
            very_quiet.process((rng.standard_normal(480) * (0.0005 if speech else 0.0001)).astype(np.float32))
        self.assertLessEqual(very_quiet.gain, InputGain.MAX_GAIN + 1e-6)

    def test_never_attenuates_or_clips(self):
        gain = InputGain(16000)
        loud = np.full(480, 0.5, np.float32)
        for _ in range(100):
            out = gain.process(loud)
        self.assertGreaterEqual(gain.gain, 1.0)
        self.assertLessEqual(float(np.max(np.abs(out))), 0.95)

    def test_up_ramp_is_slow(self):
        gain = InputGain(16000)
        rng = np.random.default_rng(1)
        for i in range(20):
            gain.process((rng.standard_normal(480) * 0.0005).astype(np.float32))
        for i in range(33):   # 约 1 秒说话
            gain.process((rng.standard_normal(480) * 0.003).astype(np.float32))
        self.assertLessEqual(20 * np.log10(gain.gain), 6.5)


class ScoreTests(unittest.TestCase):
    def test_normalize_is_symmetric_for_spelling_and_numbers(self):
        self.assertEqual(score.normalize("Hypokalaemia, 3.5 to 5, 88-92%"), score.normalize("hypokalemia three point five to five eighty eight ninety two percent"))
        self.assertEqual(score.normalize("non-blanchable OK"), ["non", "blanchable", "okay"])

    def test_edit_ops_counts(self):
        self.assertEqual(score.edit_ops("a b c d".split(), "a x c d e".split()), (1, 0, 1))
        self.assertEqual(score.edit_ops("a b c".split(), []), (0, 3, 0))


if __name__ == "__main__":
    unittest.main()
