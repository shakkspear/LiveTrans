"""v0.4.4 floating captions: drag, lock and glass colours (off-screen AppKit, no visible windows)."""
import http.client
import json
import os
from pathlib import Path
import queue
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
OVERLAY = ROOT / "native/overlay"
sys.path.insert(0, str(SRC))
from unittest.mock import patch  # noqa: E402
from types import SimpleNamespace  # noqa: E402
import host  # noqa: E402
import webview  # noqa: E402


def post(port, path, body):
    client = http.client.HTTPConnection("127.0.0.1", port, timeout=3)
    try:
        client.request("POST", path, json.dumps(body), {"Content-Type": "application/json"})
        response = client.getresponse()
        return response.status, json.loads(response.read())
    finally:
        client.close()


class LockState(unittest.TestCase):
    def test_lock_actions_reach_the_overlay_and_menus_see_the_reported_state(self):
        with tempfile.TemporaryDirectory() as directory, \
                patch.dict(os.environ, {"LIVETRANS_CONFIG": str(Path(directory) / "config.json")}):
            view = webview.WebView(port=0)
            self.addCleanup(view.server.server_close)
            self.addCleanup(view.server.shutdown)
            self.addCleanup(view.finished.set)
            overlay = queue.Queue()
            with view.lock:
                view.overlay_clients.append(overlay)
            with patch.object(view, "overlay_pids", return_value=[1]):
                for action in ("lock", "unlock", "passthrough"):
                    view.control_overlay(action)
                self.assertEqual([overlay.get(timeout=2)["action"] for _ in range(3)], ["lock", "unlock", "passthrough"])
                with self.assertRaises(ValueError):
                    view.control_overlay("toggle_everything")
                machine = host.Host(Path(directory))
                machine.proc = SimpleNamespace(poll=lambda: None)
                machine.session_url = view.url
                self.assertIs(machine.session_call("native-status", None)["overlay_locked"], False)
                self.assertEqual(post(view.port, "/overlay", {"action": "report_lock", "locked": True})[0], 200)
                self.assertIs(machine.session_call("native-status", None)["overlay_locked"], True)
                self.assertEqual(post(view.port, "/overlay", {"action": "report_lock", "locked": "yes"})[0], 400)
                self.assertIs(view.overlay_locked, True)


@unittest.skipUnless(sys.platform == "darwin", "requires AppKit")
class OverlayAppKit(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.build = Path(cls.enterClassContext(tempfile.TemporaryDirectory())).resolve()
        sources = [*sorted(OVERLAY.glob("*.swift")), SRC / "I18n.swift", SRC / "Theme.swift", SRC / "StudyPanels.swift"]
        subprocess.run(["xcrun", "swiftc", "-parse-as-library", "-emit-library", "-emit-module", "-enable-testing",
                        "-module-name", "TestOverlay", "-emit-module-path", cls.build / "TestOverlay.swiftmodule",
                        *sources, "-o", cls.build / "libTestOverlay.dylib"], check=True, capture_output=True, timeout=240)

    def run_fixture(self, name, *, env=None):
        folder = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        shutil.copy(ROOT / "tests" / name, folder / "main.swift")
        result = subprocess.run(["xcrun", "swiftc", folder / "main.swift", "-I", self.build, "-L", self.build,
                                 "-lTestOverlay", "-o", folder / "fixture"], capture_output=True, text=True, timeout=120)
        self.assertEqual(result.returncode, 0, result.stderr)
        environment = {**os.environ, "DYLD_LIBRARY_PATH": str(self.build), "LIVETRANS_I18N": str(SRC / "i18n.json"),
                       "LIVETRANS_CONFIG": str(folder / "none.json"), "LIVETRANS_FONTS_PATH": str(SRC / "fonts.json"),
                       "LIVETRANS_THEME_PATH": str(SRC / "theme.json"), "LIVETRANS_APP_SELFTEST": "hold", **(env or {})}
        # --probe keeps the controller invisible and uses only in-memory defaults.
        run = subprocess.run([folder / "fixture", "--probe", "1"], env=environment, capture_output=True, text=True,
                             timeout=60)
        self.assertEqual(run.returncode, 0, run.stdout + run.stderr)
        print(run.stdout, end="", flush=True)
        return run.stdout

    def test_drag_uses_window_server_and_survives_updates(self):
        self.run_fixture("OverlayDrag.swift")

    def test_lock_capsule_badge_menu_and_persistence(self):
        self.run_fixture("OverlayLock.swift")

    def test_glass_slider_blends_layer_alpha_and_previews(self):
        self.run_fixture("OverlayGlassSlider.swift")

    def test_native_buttons_respect_reduced_motion(self):
        self.run_fixture("OverlayButtonMotion.swift")

    def test_glass_uses_class_page_colours_and_flat_is_unchanged(self):
        self.run_fixture("OverlayGlassInk.swift")


if __name__ == "__main__":
    unittest.main()
