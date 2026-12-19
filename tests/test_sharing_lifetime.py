"""Exercise normal class shutdown with a loopback classroom and a fake tunnel."""
from http.client import HTTPConnection
import os
from pathlib import Path
import signal
import subprocess
import sys
import tempfile
import threading
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
import livetrans as lt
import webview
from session import SessionState


class SharingLifetime(unittest.TestCase):
    def setUp(self):
        self.folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.dict(os.environ, {"LIVETRANS_CONFIG": str(self.folder / "config.json")}))
        self.proc = Mock(pid=999)
        self.proc.poll.return_value = None
        self.proc.wait.side_effect = [subprocess.TimeoutExpired("fake", 5), -9]

    def test_late_registration_reaps_the_child(self):
        with patch("shutil.which", return_value="/bin/sh"), \
                patch.object(webview, "spawn_reaper"), \
                patch.object(webview.subprocess, "Popen", return_value=self.proc):
            result = webview.start_tunnel(1234, self.folder / "test.log", "fixture", register=lambda _: False)
        self.assertEqual(result, (None, None))
        self.proc.terminate.assert_called_once()
        self.proc.kill.assert_called_once()
        self.assertEqual(self.proc.wait.call_count, 2)

    def classroom(self):
        view = webview.WebView(port=0)
        self.addCleanup(view.server.server_close)
        self.addCleanup(view.server.shutdown)
        self.addCleanup(view.finished.set)
        return view

    def test_retire_published_link_while_tunnel_is_stopping(self):
        view = self.classroom()
        view.bind_state(SessionState("Lecture", "zh-Hans", save_preferences=False))
        path = "/s/" + view.share_token + "/poll"
        view.push({"type": "share", "url": "https://fixture.invalid/"})

        def guest_status():
            connection = HTTPConnection("127.0.0.1", view.port, timeout=3)
            try:
                connection.request("GET", path, headers={"Host": "fixture.trycloudflare.com",
                                                          "Cf-Connecting-Ip": "192.0.2.1"})
                return connection.getresponse().status
            finally:
                connection.close()

        self.assertEqual(guest_status(), 200)
        view.state.control("end")
        view.push({"type": "share", "url": "https://late.invalid/"})
        self.assertEqual(view.share_url, "")
        self.assertEqual(guest_status(), 404)

    def test_tunnel_is_gone_while_local_summary_stays_available(self):
        view = self.classroom()
        published = threading.Event()
        at_summary = []

        def start(*args, register, **kwargs):
            if register(self.proc):
                return self.proc, "https://fixture.invalid/"
            return None, None

        def input_source(sd, args, gate, archive, notice):
            if not published.wait(3):
                raise RuntimeError("test tunnel never published")
            args.state.control("end")

        def summary(*args):
            at_summary.append((view.state.ended, self.proc.wait.call_count, view.share_url))
            view.finished.set()

        self.enterContext(patch.dict(sys.modules, {"sounddevice": SimpleNamespace()}))
        self.enterContext(patch.multiple(webview, WebView=Mock(return_value=view), start_tunnel=start))
        self.enterContext(patch.multiple(view, enable_summary=summary, watch_assist_key=Mock()))
        self.enterContext(patch.multiple(lt, WEB=None, DIAG_PATH=None, SOURCE="en", KeepAwake=Mock(),
            watch_parent=Mock(), load_anthropic_key=Mock(return_value=None), WhisperASR=Mock(),
            microphone_source=input_source, diag=Mock(), log=Mock(),
            signal=Mock(SIGINT=signal.SIGINT, SIGTERM=signal.SIGTERM),
            subprocess=SimpleNamespace(run=lambda *a, **kw: published.set(), TimeoutExpired=subprocess.TimeoutExpired)))
        code = lt.main(["--share", "--app-mode", "--asr", "whisper", "--ui-lang", "en",
                        "--archive-dir", str(self.folder), "--title", "Lecture"])
        self.assertEqual(code, 0)
        self.assertEqual(at_summary, [(True, 2, "")])
        self.proc.terminate.assert_called_once()
        self.proc.kill.assert_called_once()
