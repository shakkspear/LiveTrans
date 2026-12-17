"""Cover the shared settings, AppKit policy and native-caption transport."""
import http.client
import json
import os
from pathlib import Path
import queue
import subprocess
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
sys.path.insert(0, str(SRC))

import host
import session
import webview


class NativeSettingsTests(unittest.TestCase):
    def test_new_defaults_and_previous_slider_migration(self):
        with tempfile.TemporaryDirectory() as directory:
            config_path = Path(directory) / "config.json"
            config_path.write_text("{}")
            defaults = host.public_config(session.load_config(config_path))
            for key, value in {
                "overlay_style": "flat", "overlay_glass": 50, "toolbar_blur": "standard",
                "overlay_font": 26, "overlay_opacity": 78, "overlay_translation_only": False,
                "menu_bar_icon": True, "menu_bar_timer": True, "menu_bar_keep_running": True,
                "original_font": "sf_pro", "translation_font": "pingfang_sc", "original_weight": 600,
                "original_line_height": 1.35, "translation_line_height": 1.5,
                "translation_gap": 6, "sentence_gap": 24,
            }.items():
                self.assertEqual(defaults[key], value, key)
            config_path.write_text('{"toolbar_blur":0,"overlay_frost":33,"original_font":"helvetica_neue"}')
            migrated = session.load_config(config_path)
            self.assertEqual(migrated["toolbar_blur"], "clear")
            self.assertEqual(migrated["overlay_glass"], 100)
            self.assertEqual(migrated["original_font"], "helvetica")

    def test_overlay_display_changes_are_local_and_reach_active_transport(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "config.json"
            with patch.dict(os.environ, {"LIVETRANS_CONFIG": str(path)}):
                session.save_config({})
                view = webview.WebView(port=0)
                try:
                    overlay = queue.Queue()
                    classroom = queue.Queue()
                    with view.lock:
                        view.overlay_clients.append(overlay)
                        view.clients.append(classroom)
                    session.save_config({"overlay_style": "glass", "overlay_frost": "clear",
                                         "original_font": "georgia", "translation_gap": 12})
                    view.sync_preferences()
                    event = overlay.get(timeout=2)
                    self.assertEqual(event, {"type": "overlay_display", "overlay_display": {
                        "overlay_style": "glass", "overlay_glass": 0,
                        "original_font": "georgia", "translation_gap": 12,
                    }})
                    self.assertEqual(classroom.get(timeout=2)["type"], "display")
                finally:
                    view.finished.set()
                    view.server.shutdown()
                    view.server.server_close()

    def test_overlay_commands_are_ordered_and_delivered_only_to_the_overlay(self):
        with tempfile.TemporaryDirectory() as directory, patch.dict(os.environ, {"LIVETRANS_CONFIG": str(Path(directory) / "config.json")}):
            view = webview.WebView(port=0)
            self.addCleanup(view.server.server_close)
            self.addCleanup(view.server.shutdown)
            self.addCleanup(view.finished.set)
            overlay = queue.Queue()
            classroom = queue.Queue()
            with view.lock:
                view.overlay_clients.append(overlay)
                view.clients.append(classroom)
            with patch.object(view, "overlay_pids", return_value=[1]):
                view.control_overlay("passthrough")
                view.control_overlay("reset_window")
            events = [overlay.get(timeout=2), overlay.get(timeout=2)]
            self.assertEqual([event["action"] for event in events], ["passthrough", "reset_window"])
            self.assertEqual([event["serial"] for event in events], [1, 2])
            self.assertTrue(classroom.empty())

    def test_native_status_reports_latest_pair_and_rejects_proxy_requests(self):
        with tempfile.TemporaryDirectory() as directory:
            with patch.dict(os.environ, {"LIVETRANS_CONFIG": str(Path(directory) / "config.json")}):
                view = webview.WebView(port=0)
                try:
                    view.en("1", "08:00", "First.")
                    view.translation("1", "第一句。", "zh-Hans")
                    view.en("2", "08:01", "Latest.")
                    view.translation("2", "最新一句。", "zh-Hans")
                    view.final("3", "08:02", "Retracted.")
                    view.discard("3")
                    view.push({"type": "share", "url": "https://example.invalid/private-token"})
                    machine = host.Host(Path(directory))
                    machine.proc = SimpleNamespace(poll=lambda: None)
                    machine.session_url = view.url
                    result = machine.session_call("native-status", None)
                    self.assertEqual((result["sentences"], result["original"], result["translation"]), (2, "Latest.", "最新一句。"))
                    self.assertTrue(result["sharing"])
                    self.assertNotIn("private-token", json.dumps(result))
                    client = http.client.HTTPConnection("127.0.0.1", view.port, timeout=2)
                    try:
                        client.request("GET", "/native-status", headers={"X-Forwarded-Host": "public.example"})
                        self.assertEqual(client.getresponse().status, 403)
                    finally:
                        client.close()
                finally:
                    view.finished.set()
                    view.server.shutdown()
                    view.server.server_close()


@unittest.skipUnless(sys.platform == "darwin", "AppKit requires macOS")
class AppKitTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.root = Path(cls.enterClassContext(tempfile.TemporaryDirectory()))
        sources = ["native/app/LiveTransApp.swift", "native/app/NativeControls.swift", "native/app/StudyShortcuts.swift", "src/I18n.swift", "src/Theme.swift", "src/StudyPanels.swift"]
        library = cls.root / "libTestLiveTrans.dylib"
        subprocess.run(["xcrun", "swiftc", "-parse-as-library", "-emit-library", "-emit-module",
                        "-enable-testing", "-module-name", "TestLiveTrans", "-emit-module-path",
                        cls.root / "TestLiveTrans.swiftmodule", *(ROOT / source for source in sources),
                        "-o", library], check=True, timeout=90)
        (cls.root / "theme.json").write_bytes((SRC / "theme.json").read_bytes())
        driver = cls.root / "main.swift"
        driver.write_text(r'''
import AppKit
@testable import TestLiveTrans

if CommandLine.arguments[1] == "fonts" {
    let fonts = LiveTransFonts.shared.all
    precondition(fonts.count == 14)
    for font in fonts {
        precondition(font.available || font.downloadable == true, "Missing \(font.family)")
        print("\(font.id) \(font.available ? "available" : "downloadable")")
    }
    exit(0)
}

let app = NSApplication.shared
app.setActivationPolicy(.accessory)
final class TerminationDelegate: NSObject, NSApplicationDelegate {
    let owner = AppDelegate()
    func applicationShouldTerminate(_ sender: NSApplication) -> NSApplication.TerminateReply {
        owner.applicationShouldTerminate(sender)
    }
    func applicationShouldTerminateAfterLastWindowClosed(_ sender: NSApplication) -> Bool {
        owner.applicationShouldTerminateAfterLastWindowClosed(sender)
    }
}
let delegate = TerminationDelegate()
app.delegate = delegate
let owner = delegate.owner
let keep = CommandLine.arguments[1] == "keep"
DispatchQueue.main.async {
    owner.buildWindow()
    owner.skipConfirm = true
    owner.preferences.update(["menu_bar_keep_running": keep])
    print("closing keep=\(keep)")
    fflush(stdout)
    owner.window.performClose(nil)
    precondition(keep && !owner.window.isVisible)
    owner.showMainWindow()
    precondition(owner.window.isVisible)
    print("alive and reopened")
    fflush(stdout)
    exit(0)
}
withExtendedLifetime(delegate) { app.run() }
''')
        cls.binary = cls.root / "verify-native"
        subprocess.run(["xcrun", "swiftc", driver, "-I", cls.root, "-L", cls.root, "-lTestLiveTrans",
                        "-o", cls.binary], check=True, timeout=90)

    def run_native(self, action, *arguments):
        return subprocess.run([self.binary, action, *arguments], check=True, capture_output=True,
                              text=True, timeout=15, env={**os.environ,
                              "DYLD_LIBRARY_PATH": str(self.root), "LIVETRANS_APP_SELFTEST": "hold",
                              "LIVETRANS_I18N": str(SRC / "i18n.json"),
                              "LIVETRANS_FONTS_PATH": str(SRC / "fonts.json")}).stdout

    def test_all_fonts_are_system_resolvable_or_downloadable(self):
        self.assertEqual(len(self.run_native("fonts").splitlines()), 14)

    def test_main_window_can_close_and_reopen_or_quit_with_switch_off(self):
        self.assertIn("alive and reopened", self.run_native("keep"))
        result = self.run_native("quit")
        self.assertIn("closing keep=false", result)
        self.assertNotIn("alive and reopened", result)


if __name__ == "__main__":
    unittest.main()
