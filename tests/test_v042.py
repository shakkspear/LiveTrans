"""Exercise the shipping classroom bridge in WebKit and the unpacked release entry points."""
import json
import os
import shutil
from pathlib import Path
import plistlib
import subprocess
import sys
import tempfile
import threading
import time
import signal
from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
sys.path.insert(0, str(SRC))
import host
import session
import webview
import setup_install


class PackageTests(unittest.TestCase):
    def test_legacy_settings_ignore_unknown_font_and_migrate_slider(self):
        with tempfile.TemporaryDirectory() as directory:
            config = Path(directory) / "config.json"
            config.write_text('{"toolbar_blur":37,"original_font":"missing-font","title":"Old class"}')
            values = host.public_config(session.load_config(config))
            self.assertEqual(values["toolbar_blur"], "frosted")
            self.assertEqual(values["original_font"], "sf_pro")
            self.assertEqual(values["overlay_style"], "flat")
            self.assertEqual(session.load_config(config)["title"], "Old class")

    def test_unpackaged_uninstaller_loads_catalog(self):
        result = subprocess.run(["bash", ROOT / "卸载.command", "--ui-smoke"],
                                capture_output=True, text=True, cwd="/")
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_overlay_bundle_release_version(self):
        info = plistlib.loads((ROOT / "native/overlay/Info.plist").read_bytes())
        self.assertEqual(info["CFBundleShortVersionString"], session.VERSION)
        self.assertEqual(info["CFBundleVersion"], "".join(session.VERSION.split(".")[1:]))


class ProcessLifetime(unittest.TestCase):
    def test_quit_signal_during_log_write_does_not_deadlock(self):
        # The parent sends two distinct signals to a real class while its main thread
        # holds the log lock. The fake input never opens the microphone.
        script = """
import sys, time, types
from pathlib import Path
import livetrans as lt
sys.modules['sounddevice'] = types.ModuleType('sounddevice')
def source(sd, args, gate, archive, notice):
    with lt.PRINT_LOCK:
        Path('ready').touch()
        while not args.stop.wait(.05): pass
        Path('first-signal').touch()
        while not Path('release').exists(): time.sleep(.02)
def worker(segments, translator, archive, ready, errors, stats):
    ready.set()
    while segments.get() is not lt.STOP: pass
lt.microphone_source = source
lt.worker_loop = worker
raise SystemExit(lt.main(['--no-web','--asr','whisper','--engine','google','--archive-dir','.']))
"""
        with tempfile.TemporaryDirectory() as directory:
            folder = Path(directory)
            env = dict(os.environ, PYTHONPATH=str(SRC), LIVETRANS_CONFIG=str(folder / "config.json"))
            child = subprocess.Popen([sys.executable, "-B", "-c", script], cwd=folder, env=env,
                                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

            def await_marker(name):
                end = time.monotonic() + 5
                while child.poll() is None and not (folder / name).exists() and time.monotonic() < end:
                    time.sleep(.02)
                self.assertTrue((folder / name).exists(), name)

            try:
                await_marker("ready")
                child.send_signal(signal.SIGTERM)
                await_marker("first-signal")
                child.send_signal(signal.SIGTERM)
                (folder / "release").touch()
                self.assertEqual(child.wait(timeout=5), 0)
                journal, = folder.glob("*.jsonl")
                events = [event["type"] for event in session.read_events(journal)]
                self.assertEqual(events[-1], "finish")
                self.assertEqual(events.count("finish"), 1)
            finally:
                if child.poll() is None:
                    child.kill()
                child.wait()

    def test_audio_request_cannot_spawn_after_shutdown(self):
        with tempfile.TemporaryDirectory() as folder:
            machine = host.Host(Path(folder))
            machine.shutdown()
            with patch.object(host, "supported", return_value=True), patch.object(host.subprocess, "Popen") as spawn:
                with self.assertRaises(ValueError):
                    machine.request_audio_access()
                spawn.assert_not_called()

    def test_quit_during_class_spawn_reaps_child(self):
        folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.dict(os.environ, {"LIVETRANS_CONFIG": str(folder / "config.json")}))
        session.save_config({"archive_dir": str(folder), "ui_lang": "en"})
        machine = host.Host(folder)
        machine.python = sys.executable
        classroom = folder / "child.py"
        classroom.write_text("import time\nprint('LIVETRANS_URL http://127.0.0.1:1/', flush=True)\ntime.sleep(30)\n")
        machine.session_script = str(classroom)
        created, release = threading.Event(), threading.Event()
        children = []
        spawn = subprocess.Popen

        def delayed_spawn(*args, **kwargs):
            child = spawn(*args, **kwargs)
            if str(classroom) not in args[0]:
                return child
            children.append(child)
            created.set()
            release.wait(3)
            return child

        with patch.object(host.subprocess, "Popen", delayed_spawn), ThreadPoolExecutor(2) as pool:
            start = pool.submit(machine.start_session, {"title": "Race", "target": "zh-Hans"})
            try:
                self.assertTrue(created.wait(3))
                quit_host = pool.submit(machine.shutdown)
                self.assertTrue(machine.stopping.wait(3))
                release.set()
                quit_host.result(timeout=5)
                self.assertIsNotNone(children[0].poll(), "the class outlived the host shutdown")
                with self.assertRaises(ValueError):
                    start.result(timeout=5)
            finally:
                release.set()
                for child in children:
                    if child.poll() is None:
                        child.terminate()
                    child.wait(3)


class DesktopMigration(unittest.TestCase):
    def test_existing_desktop_name_keeps_working_old_shortcut(self):
        folder = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        root = folder / "install"
        root.mkdir()
        desktop = folder / "Desktop"
        desktop.mkdir()
        target = folder / "Apps/LiveTrans.app"
        old = setup_install.legacy_app(target)
        (old / "Contents").mkdir(parents=True)
        (old / "Contents/Info.plist").write_bytes(plistlib.dumps(
            {"CFBundleIdentifier": setup_install.BUNDLE_ID, "LiveTransInstallRoot": str(root)}))
        link = desktop / old.name
        link.symlink_to(old)
        occupied = desktop / target.name
        occupied.write_text("user file")
        setup_install.configure(root, str(old), "fixture", "fixture")
        data = setup_install.read_config(root)
        data["desktop"] = str(link)
        (root / setup_install.MARKER).write_text(json.dumps(data))
        setup_install.configure(root, str(target), "fixture", "fixture")
        for name in ["app/build/LiveTrans", "system_audio/build/LiveTransAudio", "THIRD_PARTY_NOTICES.txt"]:
            path = root / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.touch()
        for name in ["i18n.json", "theme.json", "fonts.json"]:
            shutil.copyfile(SRC / name, root / name)
        for name in ["AppIcon.icns", "Info.plist"]:
            shutil.copyfile(ROOT / "native/app" / name, root / "app" / name)
        with patch.object(setup_install.subprocess, "run"):
            setup_install.make_app(root)
        self.assertFalse(old.exists())
        self.assertEqual(occupied.read_text(), "user file")
        self.assertTrue(link.is_symlink() and link.resolve() == target)
        self.assertEqual(setup_install.read_config(root)["desktop"], str(link))


@unittest.skipUnless(sys.platform == "darwin", "requires AppKit and WKWebView")
class ClassroomWebKit(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        folder = Path(tmp.name)
        # Link the production delegate and controls, with a test entry point that never
        # launches the microphone, the installed backend or a visible window.
        app = folder / "App.swift"
        app.write_text((ROOT / "native/app/LiveTransApp.swift").read_text().replace("@main\n", ""))
        cls.driver = folder / "driver"
        args = ["xcrun", "swiftc", "-parse-as-library", app, ROOT / "native/app/NativeControls.swift", ROOT / "native/app/StudyShortcuts.swift",
                SRC / "Theme.swift", SRC / "I18n.swift", SRC / "StudyPanels.swift", ROOT / "tests/ClassroomWebKit.swift", "-o", cls.driver]
        sdk = Path(subprocess.check_output(["xcrun", "--show-sdk-path"], text=True).strip())
        header = sdk / "System/Library/Frameworks/AppKit.framework/Headers/NSGlassEffectView.h"
        if header.exists():
            args.extend(["-D", "LT_HAS_GLASS"])
            if "effectIsInteractive" in header.read_text():
                args.extend(["-D", "LT_GLASS_INTERACTIVE"])
        subprocess.run(args, check=True, timeout=160)

    def exercise(self, scenario):
        folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        config = folder / "config.json"
        self.enterContext(patch.dict(os.environ, {"LIVETRANS_CONFIG": str(config)}))
        session.save_config({"ui_lang": "en", "archive_dir": str(folder)})
        machine = host.Host(folder)
        machine.has_key = lambda: False
        self.enterContext(patch.object(host, "audio_status", return_value={"supported": False, "apps": []}))
        self.enterContext(patch.object(machine, "key_status", return_value={}))
        home = host.ThreadingHTTPServer(("127.0.0.1", 0), host.make_handler(machine))
        machine.port = home.server_port
        machine.url = f"http://127.0.0.1:{machine.port}/"
        threading.Thread(target=home.serve_forever, daemon=True).start()
        self.addCleanup(home.server_close)
        self.addCleanup(home.shutdown)
        view = webview.WebView(port=0)
        self.addCleanup(view.server.server_close)
        self.addCleanup(view.server.shutdown)
        self.addCleanup(view.finished.set)
        stop = threading.Event()
        state = session.SessionState("WK fixture", "zh-Hans", stop=stop)
        view.bind_state(state)
        view.home_url = machine.url
        machine.proc = SimpleNamespace(poll=lambda: None)
        machine.session_url, machine.session_title = view.url, state.title

        def complete_class():
            if stop.wait(90):
                state.end()
        threading.Thread(target=complete_class, daemon=True).start()
        self.addCleanup(stop.set)
        env = dict(os.environ, LIVETRANS_APP_SELFTEST="hold", LIVETRANS_I18N=str(SRC / "i18n.json"),
                   LIVETRANS_FONTS_PATH=str(SRC / "fonts.json"), LIVETRANS_THEME_PATH=str(SRC / "theme.json"))
        result = subprocess.run([self.driver, machine.url, view.url, scenario], capture_output=True,
                                text=True, env=env, timeout=85)
        print(result.stdout.strip(), flush=True)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        if scenario == "bridge":
            self.assertFalse(view.finished.is_set(), "reloading the after-class page killed its service")

    def test_native_bridge_and_ended_reload(self):
        self.exercise("bridge")

    def test_home_can_end_class(self):
        self.exercise("homeEnd")

    def test_word_animation_and_final_cleanup(self):
        self.exercise("motion")

    def test_long_class_replay(self):
        self.exercise("history")
