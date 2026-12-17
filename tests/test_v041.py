"""v0.4.1: caption motion, home during class, permissions asked once, the LiveTrans name, overlay quick size."""
import hashlib
import http.client
import json
import os
from pathlib import Path
import plistlib
import re
import shutil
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
import setup_install
import webview

OLD_NAMES = ("课堂实时翻译", "課堂即時翻譯")


class NameTests(unittest.TestCase):
    def test_interface_calls_the_app_livetrans(self):
        catalog = json.loads((SRC / "i18n.json").read_text(encoding="utf-8"))["strings"]
        for lang, strings in catalog.items():
            self.assertEqual(strings["app_title"], "LiveTrans", lang)
            for key, value in strings.items():
                for old in OLD_NAMES:
                    self.assertNotIn(old, value, f"{lang}.{key}")
        for path in [SRC / "webview.py", SRC / "host.py", SRC / "host.js", SRC / "classroom.js", ROOT / "README.txt",
                     ROOT / "native/app/LiveTransApp.swift", ROOT / "native/app/NativeControls.swift"]:
            text = path.read_text(encoding="utf-8")
            for old in OLD_NAMES:
                self.assertNotIn(old, text, path.name)
        info = plistlib.loads((ROOT / "native/app/Info.plist").read_bytes())
        self.assertEqual((info["CFBundleName"], info["CFBundleDisplayName"]), ("LiveTrans", "LiveTrans"))
        self.assertEqual(info["CFBundleIdentifier"], "local.livetrans.launcher")  # keeps preferences and grants
        installer = (ROOT / "安装.command").read_text(encoding="utf-8")
        self.assertIn('APP="$HOME/Applications/LiveTrans.app"', installer)
        self.assertIn('INSTALL="$HOME/Library/Application Support/实时翻译"', installer)  # data stays put

    def test_old_app_name_may_be_replaced_but_nothing_else(self):
        with tempfile.TemporaryDirectory() as directory, \
                patch.dict(os.environ, {"LIVETRANS_TEST_MODE": "1", "HF_HOME": directory}):
            base = Path(directory)
            root = base / "install"
            root.mkdir()
            apps = base / "Applications"
            apps.mkdir()
            old = dict(kind="livetrans-share-v1", install=str(root.resolve()), app=str(apps.resolve() / "实时翻译.app"),
                       service="svc-test", account="acct-test", model_cache=directory, test=True, desktop=None)
            (root / setup_install.MARKER).write_text(json.dumps(old))
            setup_install.configure(root.resolve(), str(apps / "LiveTrans.app"), "svc-test", "acct-test")
            self.assertTrue(json.loads((root / setup_install.MARKER).read_text())["app"].endswith("/LiveTrans.app"))
            with self.assertRaises(RuntimeError):
                setup_install.configure(root.resolve(), str(apps / "Other.app"), "svc-test", "acct-test")
        self.assertEqual(setup_install.legacy_app("/x/LiveTrans.app"), Path("/x/实时翻译.app"))
        self.assertIsNone(setup_install.legacy_app("/x/Test.app"))


class HomeDuringClassTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.env = patch.dict(os.environ, {"LIVETRANS_CONFIG": str(Path(self.directory.name) / "config.json")})
        self.env.start()
        self.view = webview.WebView(port=0)

    def tearDown(self):
        self.view.finished.set()
        self.view.server.shutdown()
        self.view.server.server_close()
        self.env.stop()
        self.directory.cleanup()

    def post(self, path):
        client = http.client.HTTPConnection("127.0.0.1", self.view.port, timeout=2)
        try:
            client.request("POST", path, body=b"", headers={"Content-Length": "0"})
            return client.getresponse().status
        finally:
            client.close()

    def test_leaving_the_class_page_neither_pauses_nor_ends_it(self):
        # Going home unloads the page: it sends /close (beacon) and stops the heartbeat.
        self.assertEqual(self.post("/close"), 200)
        self.assertFalse(self.view.finished.is_set())
        state = self.view.state.snapshot()
        self.assertFalse(state["ended"] or state["paused"] or state["ending"])

    def test_a_second_class_is_refused_while_one_records(self):
        machine = host.Host(Path(self.directory.name))
        machine.proc = SimpleNamespace(poll=lambda: None)
        machine.session_url = self.view.url
        status = machine.session_status()
        self.assertTrue(status["running"] and not status["ended"])
        self.assertIsInstance(status["started_at"], float)  # the home banner's timer
        request = {"title": "Second", "target": "zh-Hans", "source": "en", "audio_source": "microphone"}
        with self.assertRaisesRegex(ValueError, "session_already_running"):
            machine.start_session(request)
        machine.proc = None
        machine.start_lock.acquire()  # another start in flight
        try:
            with self.assertRaisesRegex(ValueError, "session_already_running"):
                machine.start_session(request)
        finally:
            machine.start_lock.release()

    def test_class_pages_offer_home_while_live(self):
        script = (SRC / "classroom.js").read_text(encoding="utf-8")
        home = re.search(r"home:\(\)=>\{(.*?)\},", script).group(1)
        self.assertNotIn("ended", home)
        self.assertNotIn("control(", home)  # navigation only: never pause or end
        self.assertIn("$('homebtn').hidden=!(HOME_URL&&localHost);", script)
        controls = (ROOT / "native/app/NativeControls.swift").read_text(encoding="utf-8")
        self.assertEqual(controls.count('"back_home", symbol: "house", "home"'), 2)
        page = (SRC / "host.js").read_text(encoding="utf-8")
        self.assertIn("if(classLive()){location.href=B.session.url;return}", page)
        self.assertIn("t(live?'session_return':'start_class')", page)


class PermissionTests(unittest.TestCase):
    def test_permissions_are_requested_only_when_unanswered(self):
        for path in ["native/app/LiveTransApp.swift", "native/apple_asr/AppleASR.swift"]:
            lines = (ROOT / path).read_text(encoding="utf-8").splitlines()
            for index, line in enumerate(lines):
                if "requestAccess(for:" in line or ".requestAuthorization" in line:
                    context = "\n".join(lines[max(0, index - 3):index + 1])
                    self.assertRegex(context, r"(==|!=) \.notDetermined|auth == \.notDetermined", f"{path}:{index + 1}")

    def test_installer_asks_once_through_the_app(self):
        installer = (ROOT / "安装.command").read_text(encoding="utf-8")
        self.assertIn('setup_install.py" permissions "$INSTALL"', installer)
        source = (SRC / "setup_install.py").read_text(encoding="utf-8")
        self.assertIn("'/usr/bin/open', '-W', '-a', str(app), '--args', '--request-permissions'", source)

    @unittest.skipUnless(sys.platform == "darwin", "macOS only")
    def test_app_reports_permissions_without_a_window(self):
        with tempfile.TemporaryDirectory() as directory:
            work = Path(directory) / "app"
            shutil.copytree(ROOT / "native/app", work)
            for name in ("I18n.swift", "Theme.swift", "StudyPanels.swift"):
                shutil.copy(SRC / name, Path(directory) / name)
            binary = Path(directory) / "LiveTrans"
            subprocess.run(["/bin/bash", str(work / "build.sh"), str(binary)], check=True, capture_output=True, timeout=240)
            report = Path(directory) / "status.json"
            subprocess.run([str(binary), "--permission-status", "--report", str(report)], check=True, timeout=30)
            values = json.loads(report.read_text())
            self.assertEqual(set(values) >= {"microphone", "speech", "system_audio"}, True)
            self.assertIn(values["microphone"], ("granted", "denied", "restricted", "not_determined"))


@unittest.skipUnless(sys.platform == "darwin", "macOS only")
class NativeFallbackTests(unittest.TestCase):
    def test_missing_resources_fall_back_to_english_instead_of_crashing(self):
        with tempfile.TemporaryDirectory() as directory:
            folder = Path(directory)
            (folder / "main.swift").write_text('print(UIStrings.shared.text("app_title")); '
                                               'print(UIStrings.shared.text("backend_failed")); '
                                               'print(ThemePalette.shared.background("dark").alphaComponent)\n')
            binary = folder / "bin" / "probe"
            binary.parent.mkdir()
            subprocess.run(["xcrun", "swiftc", str(folder / "main.swift"), str(SRC / "I18n.swift"), str(SRC / "Theme.swift"),
                            "-o", str(binary)], check=True, capture_output=True, timeout=120)
            env = {k: v for k, v in os.environ.items() if k not in ("LIVETRANS_I18N", "LIVETRANS_UI_LANG")}
            out = subprocess.run([str(binary)], check=True, capture_output=True, text=True, timeout=10, cwd=directory, env=env).stdout
            english = json.loads((SRC / "i18n.json").read_text(encoding="utf-8"))["strings"]["en"]
            self.assertEqual(out.splitlines(), ["LiveTrans", english["backend_failed"], "1.0"])


@unittest.skipUnless(sys.platform == "darwin", "macOS only")
class OverlayQuickSizeTests(unittest.TestCase):
    def test_capsule_draws_nothing_until_hover_and_steps_two_points(self):
        with tempfile.TemporaryDirectory() as directory:
            folder = Path(directory)
            sources = [ROOT / "native/overlay" / n for n in ("Overlay.swift", "CaptionMotion.swift", "Transport.swift", "Verification.swift")]
            sources += [SRC / "I18n.swift", SRC / "Theme.swift", SRC / "StudyPanels.swift"]
            subprocess.run(["xcrun", "swiftc", "-parse-as-library", "-emit-library", "-emit-module", "-enable-testing",
                            "-module-name", "TestOverlay", "-emit-module-path", str(folder / "TestOverlay.swiftmodule"),
                            *map(str, sources), "-o", str(folder / "libTestOverlay.dylib")], check=True, capture_output=True, timeout=240)
            (folder / "main.swift").write_text(r'''
import AppKit
@testable import TestOverlay
NSApplication.shared.setActivationPolicy(.prohibited)
let env = ProcessInfo.processInfo.environment
let owner = OverlayController(Options())
owner.connected = true
for m: [String: Any] in [["type": "en", "id": "1", "stamp": "09:00", "en": "The left ventricle pushes blood."],
                         ["type": "translation", "id": "1", "translation": "左心室泵出血液。"], ["type": "partial", "text": "From there"]] {
    owner.transcript.accept(m)
}
let view = SubtitleView(frame: NSRect(x: 0, y: 0, width: 900, height: 340))
view.owner = owner; owner.canvas = view
view.appearance = NSAppearance(named: .darkAqua)
owner.fontSize = 26
if env["REMOVE"] == "1" { view.hoverCapsule.removeFromSuperview() }
view.layout(); view.render(animated: false)
let rep = view.bitmapImageRepForCachingDisplay(in: view.bounds)!
view.cacheDisplay(in: view.bounds, to: rep)
try! rep.representation(using: .png, properties: [:])!.write(to: URL(fileURLWithPath: env["OUT"]!))
owner.fontSize = 26
owner.stepFont(1); let up = owner.fontSize
owner.stepFont(-1); owner.stepFont(-1); let down = owner.fontSize
for _ in 0..<40 { owner.stepFont(1) }; let top = owner.fontSize
owner.stepFont(0)
let panel = SubtitlePanel(contentRect: view.bounds, styleMask: [.borderless, .nonactivatingPanel], backing: .buffered, defer: true)
owner.panel = panel
panel.contentView = view
panel.allowsKey = true
var steps: [Int] = []
panel.onFontKey = { steps.append($0) }
func send(_ key: String) {
    if let event = NSEvent.keyEvent(with: .keyDown, location: .zero, modifierFlags: .command,
       timestamp: 0, windowNumber: 0, context: nil, characters: key, charactersIgnoringModifiers: key,
       isARepeat: false, keyCode: 0) { _ = panel.performKeyEquivalent(with: event) }
}
for key in ["=", "-", "0"] { send(key) }
owner.togglePassthrough()
send("=")
if steps != [1, -1, 0] { print("unexpected shortcut steps", steps); exit(1) }
for key in ["locked", "lockHintShown"] { owner.defaults.removeObject(forKey: key) }  // keep the test store unlocked
print(view.hoverCapsule.isHidden, Int(up), Int(down), Int(top), Int(owner.fontSize))
''')
            subprocess.run(["xcrun", "swiftc", str(folder / "main.swift"), "-I", str(folder), "-L", str(folder), "-lTestOverlay",
                            "-o", str(folder / "driver")], check=True, capture_output=True, timeout=120)
            results = []
            for remove in ("0", "1"):
                out = folder / f"{remove}.png"
                env = {**os.environ, "DYLD_LIBRARY_PATH": str(folder), "LIVETRANS_I18N": str(SRC / "i18n.json"),
                       "LIVETRANS_CONFIG": str(folder / "none.json"), "REMOVE": remove, "OUT": str(out)}
                # --smoke-ui keeps the overlay on its in-memory settings.
                stdout = subprocess.run([str(folder / "driver"), "--smoke-ui"], check=True, capture_output=True, text=True,
                                        timeout=30, env=env).stdout
                results.append((hashlib.sha256(out.read_bytes()).hexdigest(), stdout.strip().splitlines()[-1].split()))
            self.assertEqual(results[0][0], results[1][0])  # hidden capsule: pixel-identical captions
            self.assertEqual(results[0][1], ["true", "28", "24", "64", "26"])


class CaptionMotionTests(unittest.TestCase):
    @unittest.skipUnless(shutil.which("node"), "node not installed")
    def test_words_and_cjk_blocks_keep_the_text(self):
        script = (SRC / "classroom.js").read_text(encoding="utf-8")
        start = script.index("const NO_SPACE_SCRIPT")
        source = script[start:script.index("\n", start)] + "\n" + script[script.index("function chunks("):script.index("function plain(")]
        probe = source + r'''
const cases=["Today we'll look at how the heart pumps", "左心室把含氧血液泵入主动脉（aorta）。", "心臓は血液を全身に送ります。", "  spaced  words "];
console.log(JSON.stringify(cases.map(t=>chunks(t))));
'''
        result = json.loads(subprocess.run(["node", "-e", probe], check=True, capture_output=True, text=True).stdout)
        for text, parts in zip(["Today we'll look at how the heart pumps", "左心室把含氧血液泵入主动脉（aorta）。",
                                "心臓は血液を全身に送ります。", "  spaced  words "], result):
            self.assertEqual("".join(parts), text)
        self.assertEqual(result[0][:3], ["Today", " we'll", " look"])
        # A growing partial keeps every earlier block identical, so those words never replay.
        grow_probe = source + (
            'const a=chunks("Today we will"),b=chunks("Today we will look at"),'
            'c=chunks("心臓は",1),d=chunks("心臓は血液",1);'
            'console.log(JSON.stringify([a,b.slice(0,a.length),c,d.slice(0,c.length)]));')
        grow = json.loads(subprocess.run(["node", "-e", grow_probe], check=True, capture_output=True, text=True).stdout)
        self.assertEqual(grow[0], grow[1])
        self.assertEqual(grow[2], grow[3])
        self.assertTrue(all(len(re.findall(r"[㐀-鿿぀-ヿ]", part)) <= 2 for part in result[1] + result[2]))
        self.assertIn("aorta", "".join(result[1]).split("（")[1])
        self.assertTrue(any(part.startswith("aorta") for part in result[1]))

    def test_motion_contract(self):
        css = (SRC / "classroom.css").read_text(encoding="utf-8")
        self.assertIn("animation:lt-word var(--caption-word-time) var(--caption-word-path)", css)
        self.assertIn("filter:blur(var(--caption-word-blur));top:var(--caption-word-rise)", css)
        self.assertIn(".ln.flip{transition:transform .35s", css)
        self.assertRegex(css, r"prefers-reduced-motion:reduce\)\{\s*\.w\.in[^{]*\{animation:lt-fade \.12s")
        self.assertNotRegex(css, r"\.w\{[^}]*inline-block")  # same line breaks before and after flattening
        script = (SRC / "classroom.js").read_text(encoding="utf-8")
        self.assertIn("Math.min(captionMotion.sentence_stagger_ms,captionMotion.sentence_cap_ms/(n-1))", script)  # translation: ~20 ms per block, whole sentence <= 600 ms
        self.assertIn("plain(el,el.textContent)", script)  # spans are flattened once their animation ends


if __name__ == "__main__":
    unittest.main()
