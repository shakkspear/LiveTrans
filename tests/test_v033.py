"""Regression tests for verified continuations, translation retries and overlay privacy."""
from datetime import datetime
from http.client import HTTPConnection
from http.server import ThreadingHTTPServer
import json
from pathlib import Path
import tempfile
import sys
import threading
import time
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
import host
import livetrans as lt
from apple_stream import SENTENCE_PAUSE, ApplePipeline, continuation_text
from audio_input import srt_text
from session import Journal, SessionState, normalize_script, read_events
import test_v031 as fixtures
from webview import WebView


class ContinuationTests(unittest.TestCase):
    def test_sentence_cues_pause_and_target(self):
        scope = (0, "yue-HK")
        first = dict(start=0.0, end=1.0, scope=scope, text="Ignored Apple preview")
        second = dict(start=1.1, end=2.5, scope=scope, text="Ignored Apple preview")

        examples = [
            ("The meeting was postponed?", "until Friday.", None),  # 问句后不续接
            ("So do you get that?", "you know, because it matters.", None),
            ("We know that from data.", "we're going to check it.", None),  # 句号后主语+谓语＝新分句
            ("The data shows it.", "or maybe not.", "The data shows it or maybe not."),
            ("We brought", "Two new maps.", None),  # 只缺句末标点不算续句
            ("We talked about the risks,", "Then we moved on.", "We talked about the risks, Then we moved on."),
            ("Bring these items:", "A flashlight.", "Bring these items: A flashlight."),
            ("We would like to,", "If the weather allows.", "We would like to, If the weather allows."),
            ("There might be a way...", "Ask our guide.", None),  # 省略号后大写另起
            ("There might be a way...", "want you to try.", "There might be a way want you to try."),
            ("It was caused by a change in the.", "Upper layer.", "It was caused by a change in the. Upper layer."),
            ("Take the northern route.", "northern route, if it is open.", "Take the northern route, if it is open."),
            ("Take the bus.", "Bus. Remember your pass.", "Take the bus. Remember your pass."),
            ("Take the bus.", "Bus service ends at noon.", None),
            ("Take the bus.", "Fresh tickets are available.", None),
            ("Take the bus.", "I can drive.", None),
            ("Okay.", "the weather cleared.", None),
            ("The weather cleared", "Yes.", None),
        ]
        for left, right, expected in examples:
            with self.subTest(left=left, right=right):
                self.assertEqual(continuation_text(dict(first, english=left), dict(second, english=right)), expected)

        left, right = dict(first, english="The park is open."), dict(second, english="until ten.")
        self.assertIsNotNone(continuation_text(left, dict(right, start=left["end"] + SENTENCE_PAUSE)))
        self.assertIsNone(continuation_text(left, dict(right, start=left["end"] + SENTENCE_PAUSE + .01)))
        self.assertIsNone(continuation_text(dict(left, start=-23), right))
        self.assertIsNone(continuation_text(left, dict(right, scope=(1, "yue-HK"))))
        self.assertIsNone(continuation_text(left, dict(right, scope=(0, "fr-FR"))))

    def test_merging_while_first_translation_is_in_flight(self):
        class ASR:
            def detect_language(self, audio):
                if audio[0] == 2:
                    if not started.wait(3):
                        raise RuntimeError("first translation never started")
                return {"en": 1.0}

            def recognize(self, audio, language=None, prompt=None):
                text = source[int(audio[0]) - 1]
                return {"language": "en", "text": text, "segments": [{"text": text}]}

        class Translator:
            def translate(self, text, context):
                translated.append(text)
                if text == source[0]:
                    started.set()
                    if not joined.wait(3):
                        raise RuntimeError("merge never published")
                    return "過期譯文"
                return "呢個係完整譯文。"

        source = ["The warehouse opens at dawn.", "dawn. The gate closes at noon."]
        started, joined, translated = threading.Event(), threading.Event(), []
        with tempfile.TemporaryDirectory() as temp, patch.object(lt, "SOURCE", "en", create=True), patch.object(lt, "diag") as diagnostic, patch.object(lt, "WEB", create=True) as web:
            archive = lt.Archive(temp, "QA", "test", datetime.now().astimezone(), False, target="yue-HK")
            self.addCleanup(archive.close)
            web.merge.side_effect = lambda *args: joined.set()
            errors = []
            pipeline = ApplePipeline(lt, SimpleNamespace(), Translator(), archive, errors,
                                     {"asr": 0, "translation_failures": 0})
            pipeline.started = time.perf_counter()
            for index, text in enumerate(source, 1):
                start = (index - 1) * 1.1
                end, key = start + 1, f"apple-{index}"
                scope = archive.preview_english(start, text, key, end)
                pipeline.finals.put(dict(start=start, end=end, id=key, text=text, scope=scope,
                                         received=time.perf_counter(), audio=np.full(lt.RATE, index)))
            pipeline.finals.put(lt.STOP)
            pipeline.verify_and_translate(ASR())
            self.assertEqual(errors, [])
            metrics = [json.loads(call.args[0][7:]) for call in diagnostic.call_args_list
                       if call.args[0].startswith("STREAM ")]
            # The first final is already backlogged. It still checks language, but skips decode.
            for name, count in (("language_timing", 2), ("decode_timing", 1), ("translation_timing", 2)):
                samples = [event for event in metrics if event["event"] == name]
                self.assertEqual(len(samples), count)
                for sample in samples:
                    self.assertTrue(all(value >= 0 for key, value in sample.items() if key.endswith("seconds")))
            self.assertEqual(len(translated), 2)
            self.assertEqual(translated[-1], source[0] + " The gate closes at noon.")
            web.merge.assert_called_once()
            web.translation.assert_called_once()
            self.assertEqual(web.translation.call_args.args[0], "apple-1")
            events = read_events(archive.path.with_suffix(".jsonl"))
            captions = [e for e in events if "id" in e]
            self.assertEqual([e["type"] for e in captions], ["en", "translation"])
            self.assertEqual({e["id"].split(":")[-1] for e in captions}, {"apple-1"})
            self.assertEqual(captions[0]["end"], 2.1)
            self.assertNotIn("過期譯文", archive.path.read_text())
            self.assertEqual(archive.path.read_text().count("**["), 1)
            self.assertIn("00:00:00,000 --> 00:00:02,100", srt_text(events))
            with self.assertRaisesRegex(RuntimeError, "另一进程"):
                Journal(temp, "QA", "test", datetime.now().astimezone(), resume=archive.path)
            archive.close()


class CorrectionTests(unittest.TestCase):
    @patch.object(lt, "diag")
    def test_all_five_classroom_context_echoes(self, diag):
        cases = [
            ("There's a link to it in your lectures.",
             "你們會被要求查看統計數據。記住，澳洲衞生與福利研究所是一個非常重要的網站，大家都應該認識。",
             "Remember, Australian Institute of Health and Welfare is a very important site that you should all know about.",
             "記住，澳洲健康與福利研究所(Australian Institute of Health and Welfare)係一個非常重要嘅網站，大家都應該要認識。",
             "你哋嘅講義入面有條連結㗎。"),
            ("we give you a scenario.",
             "我哋今日第二個活動係咁嘅：你哋要扮嘢……我哋喺導修課經常會咁做。我哋會畀你哋一個情境。",
             "And so we often do this in our tutorials.",
             "我哋喺導修課度經常都會咁做。",
             "我哋會畀你哋一個情境。"),
            ("It has all the answers in it.",
             "你要返去睇返呢節堂，所有答案都喺入面㗎。",
             "So make sure you look back at this lecture.",
             "所以請務必回頭再看看這節課的內容。",
             "所有答案都喺入面㗎。"),
            ("discuss what social and behavioural determinants give you cardiovascular disease, write some down",
             "好，我哋一齊睇嚇呢個情境。討論下，邊啲社會同行為因素會令人患上心血管疾病，寫低幾樣。",
             "So think about what, so with this scenario, read it together.",
             "所以你諗嚇，喺呢個情境入面，我哋一齊睇清楚。",
             "討論下邊啲社會同行為因素會導致心血管疾病，寫低幾樣。"),
            ("Talk about yourselves please.",
             "好，給你哋十分鐘，開始啦。請你哋講嚇自己嘅情況。",
             "10 minutes, away you go.",
             "10分鐘，開始啦。",
             "講下你哋自己啦。"),
        ]
        for text, echo, previous, previous_translation, fixed in cases:
            with self.subTest(text=text):
                mock = fixtures.TranslationTests().translator([fixtures.response(echo), fixtures.response(fixed)], "yue-HK")
                mock.history = [(previous, previous_translation)]
                self.assertEqual(mock.translate(text, [previous]), fixed)
                first, retry = mock.client.messages.create.call_args_list
                self.assertIn("<context>", first.kwargs["messages"][0]["content"])
                self.assertEqual(retry.kwargs["messages"][0]["content"], f"<current>{text}</current>")
                self.assertIn("前句重合", diag.call_args.args[0])

    @patch.object(lt, "diag")
    def test_reworded_lecture_instruction_also_retries(self, _):
        previous = "So make sure you look back at this lecture."
        history = [(previous, "所以請務必回頭再看看這節課的內容。")]
        for echo in ("咁樣你要返去睇返呢節堂，嗰度有所有答案。",
                     "你哋要返去睇嚇呢節堂，因為入面有所有嘅答案。"):
            self.assertTrue(lt.context_echo(echo, "It has all the answers in it.", history, "yue-HK"))

    @patch.object(lt, "diag")
    def test_merged_text_is_sent_as_one_translation(self, _):
        translator = fixtures.TranslationTests().translator([fixtures.response("貨車星期五先到㗎。")], "yue-HK")
        scope = (0, "yue-HK")
        first = dict(start=0.0, end=1.0, scope=scope, english="The truck arrives.")
        second = dict(start=1.1, end=2.0, scope=scope, english="on Friday.")
        merged = continuation_text(first, second)
        self.assertEqual(translator.translate(merged, []), "貨車星期五先到㗎。")
        message = translator.client.messages.create.call_args.kwargs["messages"][0]["content"]
        self.assertEqual(message, "<current>The truck arrives on Friday.</current>")

    @patch.object(lt, "diag")
    def test_cantonese_spoken_retry_and_neutral_noun(self, _):
        for target in ("yue-HK", "yue-CN"):
            mock = fixtures.TranslationTests().translator([fixtures.response("有沒有人能跟我解釋一下？"),
                                                   fixtures.response("有冇人可以同我解釋吓？")], target)
            self.assertEqual(mock.translate("Can anyone explain it to me?", []), "有冇人可以同我解釋吓？")
            self.assertEqual(mock.client.messages.create.call_count, 2)
            self.assertEqual(lt.cantonese_register("冠狀動脈(coronary arteries)", target), "neutral")
            self.assertEqual(lt.cantonese_register("我哋用嘅係的士(taxi)。", target), "colloquial")
            self.assertEqual(lt.cantonese_register("呢個系咩意思？", target), "mandarin")
        self.assertEqual(normalize_script("呢個係咩關係？唔係咁樣。", "yue-CN"), "呢个係咩关系？唔係咁样。")


class OverlayTransportTests(unittest.TestCase):
    def test_local_overlay_data_and_settings_share_one_preference(self):
        with tempfile.TemporaryDirectory() as temp, patch.dict("os.environ", {"LIVETRANS_CONFIG": str(Path(temp) / "config.json")}):
            view = WebView(port=0)
            # The application normally uses a fixed port; this test uses the OS-assigned loopback port.
            view.port = view.server.server_address[1]
            view.bind_state(SessionState("PRIVATE TITLE", "yue-HK"))
            home = host.Host(Path(temp))
            server = ThreadingHTTPServer(("127.0.0.1", 0), host.make_handler(home))
            home.port = server.server_port
            threading.Thread(target=server.serve_forever, daemon=True).start()

            def request(port, path, values=None):
                conn = HTTPConnection("127.0.0.1", port, timeout=3)
                try:
                    if values is None:
                        conn.request("GET", path)
                    else:
                        conn.request("POST", path, json.dumps(values), {"Content-Type": "application/json"})
                    res = conn.getresponse()
                    return res.status, json.load(res)
                finally:
                    conn.close()

            try:
                poll = "/poll?overlay=1"
                view.final("first", "12:00:00", "PRIVATE ORIGINAL")
                view.en("first", "12:00:00", "PRIVATE VERIFIED")
                view.translation("first", "心血管疾病(cardiovascular disease) NHS", "yue-HK")
                view.en("french", "12:00:01", "PRIVATE FRENCH ORIGINAL")
                view.translation("french", "La tension artérielle (blood pressure).", "fr-FR")
                view.push({"type": "partial", "text": "PRIVATE PARTIAL"}, keep=False)
                self.assertIn("PRIVATE ORIGINAL", str(request(view.port, poll)[1]))
                self.assertEqual(request(home.port, "/api/config", {"overlay_translation_only": True})[0], 200)
                view.sync_preferences()
                conn = HTTPConnection("127.0.0.1", view.port, timeout=3)
                try:
                    conn.request("GET", "/events?overlay=1")
                    result = conn.getresponse()
                    self.assertEqual(result.status, 200)
                    event = json.loads(result.readline().decode().removeprefix("data: "))
                    self.assertTrue(event["translation_only"])
                    for secret in ("PRIVATE", "cardiovascular disease", "NHS", "blood pressure"):
                        self.assertNotIn(secret, str(event))
                finally:
                    conn.close()
                _, hidden = request(view.port, poll)
                self.assertNotIn("PRIVATE", str(hidden))
                self.assertIn("La tension artérielle", str(hidden))
                public_data = request(view.port, "/poll")[1]
                self.assertIn("PRIVATE VERIFIED", str(public_data))
                self.assertIn("PRIVATE PARTIAL", str(public_data))
                request(view.port, "/control", {"action": "set_overlay_translation_only", "overlay_translation_only": "false"})
                self.assertFalse(request(home.port, "/api/config")[1]["config"]["overlay_translation_only"])
                _, restored = request(view.port, poll + f"&since={hidden['next']}&overlay_revision={hidden['overlay_revision']}")
                self.assertIn("PRIVATE VERIFIED", str(restored))
                self.assertIn("PRIVATE PARTIAL", str(restored))
            finally:
                view.finished.set()
                view.server.shutdown()
                view.server.server_close()
                server.shutdown()
                server.server_close()


if __name__ == "__main__":
    unittest.main()
