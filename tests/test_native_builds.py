"""Exercise the native build scripts on macOS's system Bash without compiling."""
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]


class NativeBuildTests(unittest.TestCase):
    def check_builds(self, modern):
        work = Path(self.enterContext(tempfile.TemporaryDirectory()))
        sdk = work / "Test SDK"
        sdk.mkdir()
        if modern:
            frameworks = sdk / "System/Library/Frameworks"
            header = frameworks / "AppKit.framework/Headers/NSGlassEffectView.h"
            header.parent.mkdir(parents=True)
            header.write_text("effectIsInteractive")
            interface = frameworks / "Translation.framework/Modules/Translation.swiftmodule/arm64.swiftinterface"
            interface.parent.mkdir(parents=True)
            interface.write_text("installedSource preferredStrategy")
        # Stop immediately at compilation. No native binaries, signing or .app replacement.
        xcrun = work / "xcrun"
        xcrun.write_text('#!/bin/bash\nprintf "%s\\n" "$@" > "$FLAGS_LOG"\nexit 42\n')
        xcrun.chmod(0o700)
        for source in ("app/build.sh", "overlay/build.sh", "app/build-assist.sh"):
            with self.subTest(script=source):
                script = work / source
                script.parent.mkdir(exist_ok=True)
                shutil.copy(ROOT / "native" / source, script)
                log = script.with_suffix(".args")
                result = subprocess.run(["/bin/bash", script, work / "output"],
                                        capture_output=True, text=True, timeout=10,
                                        env=dict(os.environ, PATH=f"{work}:/usr/bin:/bin",
                                                 SDKROOT=str(sdk), FLAGS_LOG=str(log)))
                self.assertEqual(result.returncode, 42, result.stderr)
                args = log.read_text().splitlines()
                self.assertEqual(args[0], "swiftc")
                self.assertEqual(args.count("-O"), 1)
                self.assertNotIn("", args)
                symbols = ["LT_HAS_TRANSLATION", "LT_HAS_TRANSLATION_STRATEGY"] if "assist" in source else [
                    "LT_HAS_GLASS", "LT_GLASS_INTERACTIVE"]
                self.assertEqual([args[i+1] for i, arg in enumerate(args) if arg == "-D"],
                                 symbols if modern else [])

    def test_sdk_without_glass_or_translation(self):
        self.check_builds(False)

    def test_sdk_with_glass_and_translation(self):
        self.check_builds(True)
