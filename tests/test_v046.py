"""Headless regressions for Korean subtitles and the shared glossary."""
from datetime import datetime
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import test_v031 as fixtures
import glossary
import livetrans as lt
from session import Journal, translate_for


class KoreanCaptionTests(unittest.TestCase):
    def translator(self, *texts):
        return fixtures.TranslationTests().translator([fixtures.response(text) for text in texts], "ko-KR")

    def test_examples_cover_fragments_actions_and_multiple_term_anchors(self):
        prompt = self.translator().system_prompt()
        for original, output in lt.KOREAN_EXAMPLES:
            self.assertIn(original, prompt)
            self.assertIn(output, prompt)
        self.assertGreaterEqual(len(lt.KOREAN_EXAMPLES) + len(lt.FRAGMENT_EXAMPLES["ko-KR"]), 5)
        self.assertIn("열고 비상구(emergency exit)에 동그라미를 친 다음", prompt)
        self.assertIn("파일을 아직 업로드하는 중이어서…", prompt)

    @patch.object(lt, "diag")
    def test_register_diagnoses_mixing_without_rewriting_or_retrying(self, diag):
        mixed = "기다릴게요. 그렇게 생각했습니다."
        translator = self.translator(mixed)
        self.assertEqual(translator.translate("I'll wait. I thought so.", []), mixed)
        translator.client.messages.create.assert_called_once()
        self.assertIn("합니다체=1 해요체=1", diag.call_args.args[0])
        self.assertEqual(lt.korean_register_mix("입력하세요. 확인하시면 됩니다. 필요…"), (1, 0))
        self.assertEqual(lt.korean_register_mix("확인하십니까? 맞아요."), (1, 1))

    @patch.object(lt, "diag")
    def test_hanja_retries_and_can_fall_back(self, diag):
        self.assertTrue(lt.wrong_script("大學校。(university)", "ko-KR"))
        self.assertTrue(lt.wrong_script("𠀀", "ko-KR"))
        self.assertFalse(lt.wrong_script("大學校입니다", "ko-KR"))
        self.assertFalse(lt.wrong_script("NHS 2026", "ko-KR"))
        translator = self.translator("純漢字", "純漢字")
        self.assertEqual(translator.translate("Use the university.", []), "Google translation（G）")
        self.assertEqual(translator.client.messages.create.call_count, 2)
        translator.fallback.translate.assert_called_once()

    @patch.object(lt, "diag")
    def test_reverse_gloss_transposes_safe_pair(self, diag):
        translator = self.translator("Canvas(캔버스)에 제출하세요.")
        self.assertEqual(translator.translate("Submit it on Canvas.", []), "캔버스(Canvas)에 제출하세요.")
        translator.client.messages.create.assert_called_once()

    @patch.object(lt, "diag")
    def test_reverse_gloss_with_uncertain_english_retries_once(self, diag):
        translator = self.translator("Blackboard(캔버스)에 제출하세요.", "캔버스(Canvas)에 제출하세요.")
        self.assertEqual(translator.translate("Submit it on Canvas.", [],), "캔버스(Canvas)에 제출하세요.")
        self.assertEqual(translator.client.messages.create.call_count, 2)
        self.assertIn("Use Korean(English)", translator.client.messages.create.call_args.kwargs["system"])

    @patch.object(lt, "diag")
    def test_detached_gloss_retries_but_term_at_fragment_end_is_valid(self, diag):
        translator = self.translator("센서를 확인합니다. (sensor)", "센서(sensor)를 확인합니다.")
        self.assertEqual(translator.translate("Check the sensor.", []), "센서(sensor)를 확인합니다.")
        self.assertEqual(translator.client.messages.create.call_count, 2)
        self.assertEqual(lt.korean_source_glosses("그래서 센서(sensor)…", "So the sensor..."),
                         "그래서 센서(sensor)…")

    def test_korean_gloss_must_be_verbatim_even_for_short_acronyms(self):
        self.assertEqual(lt.korean_source_glosses("센서(sensor)(zz).", "Check the sensor."),
                         "센서(sensor).")
        self.assertEqual(lt.korean_source_glosses("전압(voltage in series)을 봅니다.", "Check the voltage in a series circuit."),
                         "전압을 봅니다.")


class CourseTermsTests(unittest.TestCase):
    def test_fixture_fixed_terms_and_legacy_rows(self):
        terms = glossary.load(Path(__file__).parent / "fixtures" / "course-terms.txt")
        evidence = next(t for t in terms if t.text == "evidence-based practice")
        self.assertEqual(evidence.translation_for("ko-KR"), "근거기반실무")
        self.assertEqual(evidence.translation_for("zh-Hans"), "循证实践")
        self.assertIsNone(evidence.translation_for("fr-FR"))
        self.assertIn("PICO", glossary.apple_strings(terms))
        legacy = glossary.parse("warfarin = 华法林\nINR")[0]
        self.assertEqual(legacy.translation_for("zh-Hans"), "华法林")

    def test_session_remembers_first_validated_pair_and_filters_by_current_and_target(self):
        translator = fixtures.TranslationTests().translator([
            fixtures.response("Le [[capteur de pression]] (pressure sensor) fonctionne."),
            fixtures.response("Le [[détecteur de pression]] (pressure sensor) fonctionne."),
            fixtures.response("Pas de problème."),
            fixtures.response("压力传感器(pressure sensor)正常运行。"),
        ], "fr-FR")
        translator.term_memory = lt.TermMemory()
        first = "The pressure sensor is working."
        self.assertEqual(translate_for(translator, first, [], "fr-FR"),
                         "Le capteur de pression (pressure sensor) fonctionne.")
        translate_for(translator, first, [], "fr-FR")
        self.assertIn("pressure sensor = capteur de pression",
                      translator.client.messages.create.call_args.kwargs["messages"][0]["content"])
        self.assertEqual(translator.term_memory.matching("fr-FR", first)[0].translation, "capteur de pression")
        translate_for(translator, "No problem.", [first], "fr-FR")
        self.assertNotIn("<glossary>", translator.client.messages.create.call_args.kwargs["messages"][0]["content"])
        translate_for(translator, first, [], "zh-Hans")
        self.assertNotIn("capteur de pression", translator.client.messages.create.call_args.kwargs["messages"][0]["content"])

    def test_fixed_overrides_memory_and_anchors_must_be_accepted(self):
        memory = lt.TermMemory()
        memory.remember("ko-KR", "Read the sensor.", "감지기(sensor)를 확인합니다.", [("sensor", "감지기")])
        memory.remember("ko-KR", "The circuit is ready.", "회로(circuit)가 준비됐습니다.", [("sensor", "센서")])
        text = "Read the sensor."
        self.assertIn("sensor = 센서", lt.glossary_hint(text, glossary.parse("sensor | ko-KR=센서"),
                                                     "ko-KR", memory.matching("ko-KR", text)))
        self.assertFalse(memory.matching("ko-KR", "Read the sensors."))

    def test_marked_korean_headword_uses_fixed_spelling_without_touching_predicates(self):
        fixed = {"sensor": "센서"}
        self.assertEqual(lt.unmark_terms("[[감지기]](sensor)를 봅니다.", "Look at the sensor.", fixed)[0],
                         "센서(sensor)를 봅니다.")
        self.assertEqual(lt.unmark_terms("[[감지기를 확인합니다]](sensor).", "Check the sensor.", fixed)[0],
                         "감지기를 확인합니다(sensor).")

    def test_memory_resumes_from_the_same_journal(self):
        with tempfile.TemporaryDirectory() as folder:
            now = datetime.now().astimezone()
            journal = Journal(folder, "Fixture", "mock", now, ui_lang="en")
            self.addCleanup(journal.close)
            memory = lt.TermMemory()
            memory.restore(journal)
            memory.remember("ko-KR", "Read the sensor.", "센서(sensor)를 확인합니다.", [("sensor", "센서")])
            journal.close()
            restored = Journal(folder, "Fixture", "mock", now, resume=journal.path, ui_lang="en")
            self.addCleanup(restored.close)
            continuation = lt.TermMemory()
            continuation.restore(restored)
            self.assertEqual(continuation.matching("ko-KR", "The sensor failed.")[0].translation, "센서")
            self.assertFalse(continuation.matching("zh-Hans", "The sensor failed."))


if __name__ == "__main__":
    unittest.main()
