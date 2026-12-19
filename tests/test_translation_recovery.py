"""Offline errors must remain retryable in the journal and invisible in SRT."""
from datetime import datetime, timezone
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch
from urllib.error import URLError

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
import audio_input
import livetrans
import session


class TranslationRecovery(unittest.TestCase):
    def test_offline_sentinel_survives_every_target(self):
        opener = Mock(side_effect=URLError("offline"))
        translator = livetrans.GoogleTranslator(opener=opener, diagnostic=lambda _: None)
        with patch.object(livetrans.time, "sleep"):
            for target in session.TARGETS:
                with self.subTest(target=target):
                    result = session.translate_for(translator, "Today's lecture.", [], target)
                    self.assertEqual(result, session.FAILED)
        self.assertEqual(opener.call_count, 2 * len(session.TARGETS))

    def test_legacy_traditional_marker_is_localized_and_excluded_from_subtitles(self):
        for kind, key in (("translation", "translation"), ("zh", "zh")):
            events = [{"type": "en", "id": "a:1", "en": "Hello", "offset": 1, "target": "yue-HK"},
                      {"type": kind, "id": "a:1", key: "[翻譯失敗]"}]
            with self.subTest(kind=kind):
                self.assertEqual(audio_input.srt_text(events, "translation"), "")
                self.assertEqual(session.transcript_entries(events)["a:1"]["translation"], session.FAILED)

    def test_resuming_retries_only_failed_sentences_in_their_original_target(self):
        folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        now = datetime.now(timezone.utc)
        journal = session.Journal(folder, "Lecture", "google", now, target="zh-Hant-TW", ui_lang="en")
        self.addCleanup(journal.close)
        journal.translated(1, "Try again.", "[翻譯失敗]")
        journal.translated(2, "Keep this.", "保留這句。")
        journal.close()
        resumed = session.Journal(folder, "Lecture", "google", now, resume=journal.path,
                                  target="fr-FR", ui_lang="en")
        self.addCleanup(resumed.close)
        self.assertIn(session.tr("translation_failed", "en"), resumed.path.read_text())
        calls = []

        class Online:
            def translate(self, text, context):
                calls.append((text, self.target))
                return "再試一次。"

        self.assertEqual(resumed.recover(Online(), lambda _: None), 1)
        self.assertEqual(calls, [("Try again.", "zh-Hant-TW")])
        self.assertEqual(resumed.recover(Online(), lambda _: None), 0)
        self.assertIn("再試一次。", resumed.path.read_text())
        self.assertIn("保留這句。", resumed.path.read_text())
