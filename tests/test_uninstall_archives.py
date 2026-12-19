"""Uninstall only disposable test installs. Never access the user's keychain."""
from datetime import datetime, timezone
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
import session
import setup_install


class UninstallArchives(unittest.TestCase):
    def setUp(self):
        self.base = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.root = self.base / "Test Install"
        self.root.mkdir()
        self.enterContext(patch.dict(os.environ, {
            "LIVETRANS_TEST_MODE": "1", "LIVETRANS_CONFIG": str(self.root / "config.json")
        }))
        self.enterContext(patch.object(setup_install, "running_processes", return_value=[]))
        setup_install.configure(self.root, self.base / "Test.app", "test-service", "test-account")
        self.external = self.base / "External"
        self.external.mkdir()

    def record(self, folder):
        session.save_config({"archive_dir": str(folder)})
        journal = session.Journal(folder, "Lecture", "test", datetime.now(timezone.utc), ui_lang="en")
        try:
            journal.translated(1, "Hello", "你好")
        finally:
            journal.close()
        return {path: path.read_bytes() for path in (journal.path, journal.path.with_suffix(".jsonl"))}

    def test_nested_records_block_uninstall_after_changing_folder(self):
        files = self.record(self.root / "custom" / "notes")
        session.save_config({"archive_dir": str(self.external)})
        with self.assertRaises(RuntimeError):
            setup_install.uninstall(self.root, ["--yes"])
        self.assertEqual({path: path.read_bytes() for path in files}, files)
        self.assertTrue((self.root / setup_install.MARKER).exists())

    def test_active_alias_blocks_before_optional_key_deletion(self):
        notes = self.root / "custom"
        notes.mkdir()
        alias = self.base / "alias"
        alias.symlink_to(notes, target_is_directory=True)
        session.save_config({"archive_dir": str(alias)})
        (notes / "renamed.md").write_text("Class notes")
        with patch.object(setup_install.subprocess, "run") as keychain:
            keychain.return_value.returncode = 0
            with self.assertRaises(RuntimeError):
                setup_install.uninstall(self.root, ["--yes", "--delete-key"])
            keychain.assert_not_called()
        self.assertEqual((notes / "renamed.md").read_text(), "Class notes")

    def test_package_guards_an_older_install_without_config_override(self):
        # The published uninstaller used to delegate deletion to the installed (older) code.
        python = self.root / ".venv/bin/python"
        python.parent.mkdir(parents=True)
        python.symlink_to(sys.executable)
        (self.root / "setup_install.py").write_text("print('old uninstaller ran')")
        notes = self.root / "notes"
        notes.mkdir()
        session.save_config({"archive_dir": str(notes)})
        (notes / "renamed.md").write_text("Old notes")
        env = dict(os.environ, LIVETRANS_TEST_INSTALL_DIR=str(self.root), LIVETRANS_UI_LANG="en")
        env.pop("LIVETRANS_CONFIG", None)
        result = subprocess.run(["/bin/bash", ROOT / "卸载.command", "--yes"], env=env,
                                capture_output=True, text=True, timeout=15)
        self.assertNotEqual(result.returncode, 0, result.stdout)
        self.assertIn(str(notes), result.stdout + result.stderr)
        self.assertEqual((notes / "renamed.md").read_text(), "Old notes")

    def test_external_records_survive_normal_uninstall(self):
        files = self.record(self.external)
        (self.root / "README.md").write_text("Package documentation")
        (self.root / "alias").symlink_to(self.external, target_is_directory=True)
        setup_install.uninstall(self.root, ["--yes"])
        self.assertFalse(self.root.exists())
        self.assertEqual({path: path.read_bytes() for path in files}, files)
