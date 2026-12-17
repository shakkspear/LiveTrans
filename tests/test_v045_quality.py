"""Replay the small NUR101 regression fixtures without a microphone, network, or archived data."""
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from apple_stream import preserve_apple_fragment
import glossary


class WhisperProtectionTests(unittest.TestCase):
    def test_weak_conflict_preserves_apple_but_beneficial_correction_survives(self):
        weak = [{"avg_logprob": -0.68}]
        cases = [
            ("What's that intervention?", "WhatsApp intervention.", "What's that intervention?"),
            ("I'll get started shortly.", "I'll get started short.", "I'll get started shortly."),
            ("Patient values, blah, blah, clinic or expertise, blah, blah, blah.",
             "patient values, blah, blah, clinical expertise, blah, blah, blah.",
             "patient values, blah, blah, clinical expertise, blah, blah, blah."),
        ]
        for apple, whisper, expected in cases:
            with self.subTest(apple=apple):
                self.assertEqual(preserve_apple_fragment(apple, whisper, weak), expected)
                self.assertEqual(preserve_apple_fragment(apple, whisper, [{"avg_logprob": -0.15}]), whisper)

    def test_glossary_anchors_can_protect_either_recognizer(self):
        with tempfile.TemporaryDirectory() as folder:
            path = glossary.course_path(Path(folder), "NUR101")
            path.parent.mkdir()
            path.write_text("PICO\nUNI\nIELTS\nwound dressing = 伤口敷料\nunit coordinator\nclinical expertise\n")
            terms = glossary.load(path)
        self.assertEqual(len(terms), 6)
        weak = [{"no_speech_prob": 0.3}]
        self.assertEqual(preserve_apple_fragment("Use PICO.", "Use Chico.", weak, terms), "Use PICO.")
        self.assertEqual(preserve_apple_fragment("Clinic or expertise.", "Clinical expertise.", weak, terms), "Clinical expertise.")


class ContinuationProtectionTests(unittest.TestCase):
    @staticmethod
    def join(left, right, gap):
        from apple_stream import continuation_text
        return continuation_text(dict(start=0, end=2, english=left, scope=(1, "zh-Hans")),
                                 dict(start=2 + gap, end=4 + gap, english=right, scope=(1, "zh-Hans")))

    def test_attached_question_complements_and_complete_replies(self):
        self.assertEqual(self.join("and how is searching for evidence different?",
                                   "from just finding some information on a topic.", .78),
                         "and how is searching for evidence different from just finding some information on a topic?")
        self.assertEqual(self.join("Why is this approach better?", "than the first one.", .6),
                         "Why is this approach better than the first one?")
        self.assertIsNone(self.join("a morning walk for you and", "Same for you.", .15))
        self.assertIsNone(self.join("I'm still thinking and", "We need to go now.", .7))
        self.assertIsNone(self.join("Are there any other questions?", "that I can answer.", 3.06))

    def test_merge_records_component_text_and_ids(self):
        from datetime import datetime
        from session import Journal, read_events
        with tempfile.TemporaryDirectory() as folder:
            journal = Journal(folder, "Test merge sources", "mock", datetime.now().astimezone(), ui_lang="zh-Hans")
            first = journal.sentence("en", 0, "how is this different?", "a", end=2)
            second = journal.sentence("final", 2.2, "from it", "b", end=3)
            journal.merge(first, second, "how is this different from that?", 3, following_english="from that.")
            journal.close()
            events = read_events(journal.path.with_suffix(".jsonl"))
        items = next(e["merge_sources"] for e in events if e.get("merge_sources"))
        self.assertEqual([item["id"] for item in items], [first, second])
        self.assertEqual(items[1]["en"], "from that.")
        self.assertEqual(items[1]["apple"], "from it")


class ContextAlignmentTests(unittest.TestCase):
    def test_repeated_classroom_instruction_and_true_inserted_clause(self):
        from livetrans import context_echo
        prior = ("So the first question is what does the concept of evidence mean?",
                 "所以第一个问题是：证据(evidence)这个概念是什么意思？")
        current = "So you need to give a general answer for this first question."
        valid = "所以你需要对第一个问题给出一个一般性的答案。"
        inserted = valid + "证据这个概念是什么意思？"
        self.assertFalse(context_echo(valid, current, [prior], "zh-Hans"))
        self.assertTrue(context_echo(inserted, current, [prior], "zh-Hans"))
        self.assertTrue(context_echo(inserted, current, [prior], "zh-Hans", retry=True))
        self.assertFalse(context_echo("다시 한번, 이 질문에 대해 일반적인 답변을 제시해야 합니다.",
                                      "Again, give a general answer for this question.",
                                      [(current, "이 첫 번째 질문에 대해 일반적인 답변을 제시해야 합니다.")], "ko-KR"))

    def test_retry_does_not_reject_the_same_short_ambiguous_match(self):
        import test_v031 as fixtures
        import livetrans
        from unittest.mock import patch
        text = "Please submit it in the course portal."
        casual = "这个概念很关键啊。请在课程网站提交。"
        history = [("This concept is essential; take a note.",
                    "这个概念很关键吗，请记一笔。")]
        # This intentionally borderline fixture exercises the softer overlap only.
        self.assertTrue(livetrans.context_echo(casual, text, history, "zh-Hans"))
        self.assertFalse(livetrans.context_echo(casual, text, history, "zh-Hans", retry=True))
        translator = fixtures.TranslationTests().translator([fixtures.response(casual)] * 2, "zh-Hans")
        translator.history = history
        with patch.object(livetrans, "diag"):
            self.assertEqual(translator.translate(text, [history[0][0]]), casual)
        self.assertEqual(translator.client.messages.create.call_count, 2)
        translator.fallback.translate.assert_not_called()


    def test_model_self_correction_after_leaking_previous_instruction_retries(self):
        from unittest.mock import patch
        import livetrans
        import test_v031 as fixtures
        final = "我们可以直接这样写：证据包括三个部分。"
        leaked = ("我们都要单独提交。\nWait — I must only translate <current>, not the context."
                  "\nCorrect output:\n" + final)
        t = fixtures.TranslationTests().translator([fixtures.response(leaked), fixtures.response(final)], "zh-Hans")
        with patch.object(livetrans, "diag"):
            self.assertEqual(t.translate("We could type that evidence has three parts.", ["We will submit separately."]), final)
        self.assertEqual(t.client.messages.create.call_count, 2)


class DiscardLoggingTests(unittest.TestCase):
    def test_classification_preserves_filter_and_reports_scores(self):
        from livetrans import filter_asr, language_scores
        rejected = []
        segments = [{"text": "Thank you.", "avg_logprob": -.1}, {"text": "!"},
                    {"text": "an intervention", "avg_logprob": -1.01},
                    {"text": "retained", "avg_logprob": -1.0, "no_speech_prob": .6, "compression_ratio": 2.4}]
        self.assertEqual(filter_asr({"segments": segments}, rejected=rejected), "retained")
        self.assertEqual([row["reason"] for row in rejected],
                         ["hallucination_blacklist", "empty_result", "low_confidence"])
        self.assertEqual(rejected[2]["avg_logprob"], -1.01)
        self.assertEqual(language_scores({"en": .238, "ko": .743}, "en"),
                         dict(source="en", detected="ko", source_probability=.238, detected_probability=.743))
