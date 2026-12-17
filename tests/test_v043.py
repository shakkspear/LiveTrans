"""Off-screen AppKit, class-lifetime and Dock migration regressions."""
from concurrent.futures import ThreadPoolExecutor
import http.client
import json
import os
from pathlib import Path
import plistlib
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from unittest.mock import patch
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
sys.path.insert(0, str(SRC))
import host
from session import SessionState
import setup_install
from webview import WebView


def request(base, path, data=None):
    url = urlsplit(base)
    connection = http.client.HTTPConnection(url.hostname, url.port, timeout=6)
    try:
        connection.request("GET" if data is None else "POST", "/" + path,
                           None if data is None else json.dumps(data), {"Content-Type": "application/json"})
        response = connection.getresponse()
        return response.status, json.load(response)
    finally:
        connection.close()


class DockMigration(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.app = self.root / "Applications/LiveTrans.app"
        self.app.mkdir(parents=True)
        self.old = self.app.with_name("实时翻译.app")
        self.preferences = {"persistent-apps": [
            {"GUID": 1, "tile-data": {"file-label": self.old.stem, "book": b"old bookmark",
                                     "file-data": {"_CFURLString": self.old.as_uri() + "/", "_CFURLStringType": 15}}},
            {"GUID": 2, "tile-data": {"file-data": {"_CFURLString": "/Other/实时翻译.app"}}},
            {"GUID": 3, "tile-data": {"file-data": {"_CFURLString": str(self.old)}}},
        ], "autohide": True}
        self.original = plistlib.dumps(self.preferences, fmt=plistlib.FMT_BINARY)

    def test_migrate_only_stale_tiles_and_backup_before_import(self):
        commands = []

        def fixture(args, **kwargs):
            commands.append(args)
            if args[1] == "export":
                Path(args[-1]).write_bytes(self.original)
            elif args[1] == "import":
                backups = list(self.root.glob("dock-before-*.plist"))
                self.assertEqual([file.read_bytes() for file in backups], [self.original])
                updated = plistlib.loads(Path(args[-1]).read_bytes())
                tiles = updated["persistent-apps"]
                self.assertEqual(tiles[0]["tile-data"]["file-data"]["_CFURLString"], self.app.as_uri() + "/")
                self.assertNotIn("book", tiles[0]["tile-data"])
                self.assertEqual(tiles[0]["tile-data"]["file-label"], "LiveTrans")
                self.assertEqual(tiles[1], self.preferences["persistent-apps"][1])
                self.assertEqual(tiles[2]["tile-data"]["file-data"]["_CFURLString"], self.app.as_uri() + "/")
                self.assertTrue(updated["autohide"])
            return subprocess.CompletedProcess(args, 0)

        with patch.object(setup_install, "read_config", return_value={"app": str(self.app)}), \
                patch.object(setup_install, "app_owned", return_value=True), \
                patch.object(setup_install.subprocess, "run", side_effect=fixture):
            setup_install.migrate_dock(self.root)
        self.assertEqual([cmd[1] for cmd in commands], ["export", "import", "Dock"])

    def test_live_old_path_and_absent_pin_are_noops(self):
        self.old.mkdir()
        self.assertFalse(setup_install.retarget_dock_tiles(self.preferences, self.old, self.app))
        self.old.rmdir()
        unrelated = {"persistent-apps": [self.preferences["persistent-apps"][1]]}
        self.assertFalse(setup_install.retarget_dock_tiles(unrelated, self.old, self.app))
        with patch.object(setup_install, "read_config", return_value={"app": str(self.app)}), \
                patch.object(setup_install, "app_owned", return_value=True), \
                patch.object(setup_install.subprocess, "run") as run:
            def export_only(args, **kwargs):
                self.assertEqual(args[1], "export")
                Path(args[-1]).write_bytes(plistlib.dumps(unrelated))
                return subprocess.CompletedProcess(args, 0)
            run.side_effect = export_only
            setup_install.migrate_dock(self.root)
            self.assertEqual(run.call_count, 1)
        self.assertFalse(list(self.root.glob("dock-before-*.plist")))


@unittest.skipUnless(sys.platform == "darwin", "requires AppKit")
class OffscreenOverlay(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        build = Path(cls.enterClassContext(tempfile.TemporaryDirectory())).resolve()
        cls.build = build
        source = build / "src"
        overlay = source / "overlay"
        overlay.mkdir(parents=True)
        shared = [SRC / name for name in ("I18n.swift", "Theme.swift", "StudyPanels.swift", "i18n.json", "theme.json", "fonts.json")]
        sources = [ROOT / "native/overlay" / name for name in
                   ("Overlay.swift", "CaptionMotion.swift", "Transport.swift", "Verification.swift", "Info.plist", "build.sh")]
        for file in shared:
            shutil.copy(file, source)
        for file in sources:
            shutil.copy(file, overlay)
        subprocess.run(["/bin/bash", overlay / "build.sh"], check=True, capture_output=True, timeout=150)
        cls.binary = overlay / "实时字幕.app/Contents/MacOS/LiveTransOverlay"
        cls.swift_sources = [source / "I18n.swift", source / "Theme.swift", source / "StudyPanels.swift", *overlay.glob("*.swift")]

    def setUp(self):
        self.folder = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.env = {**os.environ, "LIVETRANS_CONFIG": str(self.folder / "config.json"),
                    "LIVETRANS_APP_SELFTEST": "hold", "LIVETRANS_I18N": str(SRC / "i18n.json")}
        self.enterContext(patch.dict(os.environ, self.env))
        self.view = self.new_view()

    def new_view(self):
        view = WebView(port=0)
        view.bind_state(SessionState("A fixture class", "zh-Hans", stop=threading.Event(), save_preferences=False))
        self.addCleanup(view.server.server_close)
        self.addCleanup(view.server.shutdown)
        self.addCleanup(view.finished.set)
        self.addCleanup(view.stop_overlay)
        self.enterContext(patch.object(view, "overlay_executable", return_value=self.binary))
        return view

    def spawn(self, view, *options):
        proc = subprocess.Popen([self.binary, "--port", str(view.port), *options],
                                stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                env=self.env)
        self.addCleanup(self.reap, proc)
        return proc

    @staticmethod
    def reap(proc):
        if proc.poll() is None:
            proc.kill()
        proc.wait(timeout=5)

    def test_classroom_end_reaps_duplicates_and_blocks_late_reopen(self):
        view = self.view
        orphan = self.spawn(view)
        try:
            with ThreadPoolExecutor(4) as pool:
                launches = list(pool.map(lambda _: view.open_overlay(), range(4)))
            self.assertEqual(sum(not result["already_running"] for result in launches), 1)
            self.assertIsNotNone(orphan.wait(timeout=3))
            principal = view.overlay_process
            duplicate = self.spawn(view, "--session-id", view.overlay_session)
            self.assertIn(duplicate.pid, set(view.overlay_processes()))
            self.assertEqual(request(view.url, "control", {"action": "end"})[0], 200)
            principal.wait(timeout=3)
            duplicate.wait(timeout=3)
            view.state.end()
            view.end()
            view.push({"type": "partial", "text": "Late text"})
            self.assertTrue(request(view.url, "state")[1]["ended"])
            self.assertEqual(request(view.url, "overlay", {"action": "open"})[1]["error_key"], "ended")
            self.assertFalse(request(view.url, "overlay-health")[1]["active"])
            self.assertEqual(view.overlay_pids(), [])
        finally:
            view.stop_overlay()

    def test_home_end_and_new_session_scope(self):
        view = self.view
        machine = host.Host(self.folder)
        server = host.ThreadingHTTPServer(("127.0.0.1", 0), host.make_handler(machine))
        machine.port = server.server_port
        home = f"http://127.0.0.1:{server.server_port}/"
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        machine.session_url = view.url
        view.open_overlay()
        first = view.overlay_process
        self.assertEqual(request(view.url, "close", {})[0], 200)  # classroom page navigates home
        self.assertIsNone(first.poll())
        self.assertEqual(request(home, "api/session/end", {"url": view.url})[0], 200)
        first.wait(timeout=3)
        view.state.end()
        resumed = self.new_view()
        machine.session_url = resumed.url
        self.assertNotEqual(view.overlay_session, resumed.overlay_session)
        self.assertNotEqual(request(home, "api/session/end", {"url": view.url})[0], 200)
        self.assertTrue(request(resumed.url, "overlay-health")[1]["active"])
        self.assertFalse(request(resumed.url, "overlay-health?session=" + view.overlay_session)[1]["active"])
        self.assertEqual(request(resumed.url, "poll?overlay=1&session=" + view.overlay_session)[0], 410)

    def test_sse_and_poll_heartbeats_exit_on_end_and_port_reuse(self):
        view = self.view
        for protocol in ("sse", "poll"):
            with self.subTest(transport=protocol):
                probe = self.spawn(view, "--transport", protocol, "--probe", "15",
                                   "--session-id", view.overlay_session)
                time.sleep(0.8)
                self.assertIsNone(probe.poll())
                view.state.control("end")
                self.assertEqual(probe.wait(timeout=4), 0)
                view = self.new_view()
                old_session = self.view.overlay_session
                stale = self.spawn(view, "--transport", protocol, "--probe", "15", "--session-id", old_session)
                self.assertEqual(stale.wait(timeout=4), 0)

    def test_heartbeat_times_out_when_class_http_stops_but_pid_lives(self):
        probe = self.spawn(self.view, "--probe", "15", "--session-id", self.view.overlay_session,
                           "--owner-pid", str(os.getpid()))
        time.sleep(1)
        self.assertIsNone(probe.poll())
        start = time.monotonic()
        self.view.server.shutdown()
        self.view.server.server_close()
        self.assertEqual(probe.wait(timeout=6.5), 0)
        self.assertLess(time.monotonic() - start, 6.5)

    def test_native_overlay_exits_when_class_or_host_is_killed(self):
        for owner in ("--owner-pid", "--host-pid"):
            with self.subTest(owner=owner):
                process = subprocess.Popen(["/bin/sleep", "40"])
                self.addCleanup(self.reap, process)
                probe = self.spawn(self.view, "--probe", "15", "--session-id", self.view.overlay_session,
                                   owner, str(process.pid))
                time.sleep(0.8)
                self.assertIsNone(probe.poll())
                process.send_signal(signal.SIGKILL)
                process.wait(timeout=2)
                self.assertEqual(probe.wait(timeout=3), 0)

    def test_history_typography_and_glass(self):
        self.run_appkit("OverlayAppKit.swift")

    def test_word_motion_is_local_and_respects_display_settings(self):
        self.run_appkit("OverlayMotion.swift")

    def test_motion_setting_is_independent_and_reaches_the_overlay(self):
        machine = host.Host(self.folder)
        server = host.ThreadingHTTPServer(("127.0.0.1", 0), host.make_handler(machine))
        machine.port = server.server_port
        home = f"http://127.0.0.1:{server.server_port}/"
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        self.assertTrue(host.public_config({})["overlay_caption_motion"])
        self.assertNotEqual(request(home, "api/config", {"overlay_caption_motion": 0})[0], 200)
        status, result = request(home, "api/config", {"overlay_caption_motion": False})
        self.assertEqual(status, 200)
        self.assertIs(result["config"]["overlay_caption_motion"], False)
        self.assertNotIn("overlay_caption_motion", result["display"])
        self.assertIs(request(self.view.url, "state?overlay=1")[1]["overlay_display"]["overlay_caption_motion"], False)

    def run_appkit(self, fixture):
        build = self.folder
        subprocess.run(["xcrun", "swiftc", "-parse-as-library", "-emit-library", "-emit-module",
                        "-enable-testing", "-module-name", "TestOverlay", "-emit-module-path", build / "TestOverlay.swiftmodule",
                        *self.swift_sources, "-o", build / "libTestOverlay.dylib"], capture_output=True, check=True, timeout=150)
        source = build / "main.swift"
        shutil.copy(ROOT / "tests" / fixture, source)
        result = subprocess.run(["xcrun", "swiftc", source, "-I", build, "-L", build, "-lTestOverlay",
                                 "-o", build / "render"], capture_output=True, text=True, timeout=90)
        self.assertEqual(result.returncode, 0, result.stderr)
        env = {**self.env, "DYLD_LIBRARY_PATH": str(build), "LIVETRANS_FONTS_PATH": str(SRC / "fonts.json"),
               "LIVETRANS_THEME_PATH": str(SRC / "theme.json")}
        run = subprocess.run([build / "render", "--probe", "1"], env=env, capture_output=True, text=True, timeout=25)
        self.assertEqual(run.returncode, 0, run.stdout + run.stderr)
        print(run.stdout, end="", flush=True)
