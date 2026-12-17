"""Regression checks for installer preflight, retries and resumable model downloads."""
from contextlib import redirect_stdout
import hashlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import io
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
from threading import Thread
from types import SimpleNamespace
import unittest
from unittest.mock import call, patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))

from i18n import tr
import model_cache
import prepare_model


class InstallerPreflightTests(unittest.TestCase):
    def setUp(self):
        self.work = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.package = self.work / 'package'
        (self.package / 'src').mkdir(parents=True)
        for name in ('安装.command', 'src/i18n.sh', 'src/model_cache.py'):
            shutil.copy2(ROOT / name, self.package / name)
        self.log = self.work / 'xcrun.log'
        xcrun = self.work / 'fake-xcrun'
        xcrun.write_text(
            '#!/bin/bash\n'
            'printf "%s\\n" "$*" >> "$FAKE_XCRUN_LOG"\n'
            'if [ -n "$FAKE_XCRUN_ERROR" ]; then printf "%s\\n" "$FAKE_XCRUN_ERROR" >&2; exit 1; fi\n'
        )
        xcrun.chmod(0o700)
        self.install_dir = self.work / 'unowned'
        self.install_dir.mkdir()
        self.env = dict(os.environ, HOME=str(self.work), LIVETRANS_UI_LANG='en',
                        HF_HUB_CACHE=str(self.work / 'hub'), LIVETRANS_TEST_MODE='1',
                        LIVETRANS_TEST_INSTALL_DIR=str(self.install_dir),
                        LIVETRANS_TEST_APP_PATH=str(self.work / 'LiveTrans.app'),
                        LIVETRANS_TEST_KEYCHAIN_SERVICE='lt-test', LIVETRANS_TEST_KEYCHAIN_ACCOUNT='lt-test',
                        LIVETRANS_XCRUN=str(xcrun), LIVETRANS_TEST_FREE_KB='6000000',
                        FAKE_XCRUN_LOG=str(self.log), FAKE_XCRUN_ERROR='')
        self.env.pop('SDKROOT', None)

    def run_installer(self):
        return subprocess.run(['/bin/bash', str(self.package / '安装.command'), '--yes'],
                              env=self.env, capture_output=True, text=True, timeout=15)

    def assert_toolchain_error(self, error, message):
        self.env['FAKE_XCRUN_ERROR'] = error
        result = self.run_installer()
        self.assertEqual(result.returncode, 1, result)
        self.assertIn(tr(message, 'en'), result.stdout)
        calls = self.log.read_text().splitlines()
        self.assertEqual(len(calls), 1, calls)
        self.assertTrue(calls[0].startswith('swiftc '))
        self.assertNotIn(tr('sdk_unusable', 'en'), result.stdout)

    def test_xcode_license_stops_before_trying_other_sdks(self):
        self.assert_toolchain_error('You have not agreed to the Xcode license.', 'xcode_license_required')

    def test_invalid_developer_path_stops_before_trying_other_sdks(self):
        self.assert_toolchain_error('xcrun: error: invalid active developer path (/missing)', 'xcode_path_invalid')

    def test_xcode_select_error_stops_before_trying_other_sdks(self):
        self.assert_toolchain_error('xcode-select: error: unable to get active developer directory', 'xcode_path_invalid')

    def test_missing_swiftc_stops_before_trying_other_sdks(self):
        self.assert_toolchain_error('xcrun: error: unable to find utility "swiftc", not a developer tool or in PATH',
                                    'xcode_path_invalid')

    def test_missing_xcrun_prompts_reset(self):
        self.env['LIVETRANS_XCRUN'] = str(self.work / 'missing-xcrun')
        result = self.run_installer()
        self.assertEqual(result.returncode, 1, result)
        self.assertIn(tr('xcode_path_invalid', 'en'), result.stdout)

    def assert_disk_low(self, free_kb, required, available):
        self.env['LIVETRANS_TEST_FREE_KB'] = str(free_kb)
        result = self.run_installer()
        self.assertEqual(result.returncode, 1, result)
        self.assertIn(tr('disk_space_insufficient', 'en', required=required, available=available), result.stdout)
        self.assertNotIn(tr('uv_download', 'en'), result.stdout)

    def assert_disk_passes(self, free_kb):
        self.env['LIVETRANS_TEST_FREE_KB'] = str(free_kb)
        result = self.run_installer()
        # The foreign directory guard lies after disk preflight and before any downloads.
        self.assertEqual(result.returncode, 2, result)
        self.assertIn(tr('unsafe_path', 'en', path=self.install_dir), result.stdout)

    def test_uncached_model_needs_six_gb(self):
        self.assert_disk_low(5_859_374, '6', '5.99')
        self.assert_disk_passes(5_859_375)

    def test_complete_cached_model_needs_one_and_a_half_gb(self):
        repo = Path(self.env['HF_HUB_CACHE']) / 'models--mlx-community--whisper-large-v3-mlx'
        revision = 'a' * 40
        (repo / 'refs').mkdir(parents=True)
        (repo / 'refs' / 'main').write_text(revision)
        snapshot = repo / 'snapshots' / revision
        snapshot.mkdir(parents=True)
        (snapshot / 'config.json').write_text('{"model": "whisper"}')
        with (snapshot / 'weights.npz').open('wb') as weights:
            weights.truncate(model_cache.WEIGHTS_SIZE - 1)
        self.assert_disk_low(2_000_000, '6', '2.04')
        with (snapshot / 'weights.npz').open('r+b') as weights:
            weights.truncate(model_cache.WEIGHTS_SIZE)
        self.assert_disk_low(1_464_843, '1.5', '1.49')
        self.assert_disk_passes(1_464_844)


class PrepareModelTests(unittest.TestCase):
    def setUp(self):
        self.repo = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.folder = self.repo / 'snapshots' / ('a' * 40)
        self.folder.mkdir(parents=True)
        (self.folder / 'config.json').write_text('{"model": "whisper"}')
        self.stdout = self.enterContext(redirect_stdout(io.StringIO()))
        self.enterContext(patch('i18n.CURRENT_LANG', 'en'))
        self.enterContext(patch.object(prepare_model, 'cached_model', return_value=None))
        self.sleep = self.enterContext(patch.object(prepare_model.time, 'sleep'))

    def assert_retry_output(self):
        for attempt, seconds in ((1, 2), (2, 4)):
            self.assertIn(tr('model_download_retry', 'en', attempt=attempt, total=3, seconds=seconds),
                          self.stdout.getvalue().splitlines())
        self.assertEqual(self.sleep.call_args_list, [call(2), call(4)])
        self.assertNotIn('fake-private-token', self.stdout.getvalue())

    def test_snapshot_download_succeeds_on_third_attempt(self):
        error = ConnectionError('fake-private-token')
        with patch.object(prepare_model, 'snapshot_download', side_effect=[error, error, str(self.folder)]) as snapshot, \
             patch.object(prepare_model, 'download_weights') as weights:
            self.assertEqual(prepare_model.prepare(), self.folder)
        self.assertEqual(snapshot.call_count, 3)
        weights.assert_called_once_with(self.folder)
        self.assertIn(tr('model_ready', 'en'), self.stdout.getvalue())
        self.assert_retry_output()

    def test_snapshot_download_exhausts_three_attempts(self):
        with patch.object(prepare_model, 'snapshot_download', side_effect=ConnectionError('fake-private-token')) as snapshot:
            with self.assertRaises(SystemExit) as exit_context:
                prepare_model.prepare()
        self.assertEqual(snapshot.call_count, 3)
        self.assertEqual(exit_context.exception.code, tr('model_download_failed', 'en'))
        self.assert_retry_output()

    def test_weights_resume_from_retained_bytes(self):
        full = b'0123456789'
        offset = 4
        seen_ranges = []

        class RangeHandler(BaseHTTPRequestHandler):
            def do_GET(self):
                seen_ranges.append(self.headers.get('Range'))
                self.send_response(206)
                self.send_header('Content-Range', f'bytes {offset}-9/10')
                self.send_header('Content-Length', str(len(full) - offset))
                self.end_headers()
                self.wfile.write(full[offset:])

            def log_message(self, *args):
                pass

        server = self.enterContext(ThreadingHTTPServer(('127.0.0.1', 0), RangeHandler))
        worker = Thread(target=server.serve_forever, daemon=True)
        worker.start()
        self.addCleanup(worker.join)
        self.addCleanup(server.shutdown)
        digest = hashlib.sha256(full).hexdigest()
        meta = SimpleNamespace(etag=digest, size=len(full), location=f'http://127.0.0.1:{server.server_port}/weights')
        partial = self.repo / f'.livetrans-{digest}.incomplete'

        def interrupt(_url, stream, **_kwargs):
            stream.write(full[:offset])
            raise ConnectionError

        with patch.object(prepare_model, 'get_hf_file_metadata', return_value=meta), \
             patch.object(prepare_model, 'WEIGHTS_SIZE', len(full)):
            with patch.object(prepare_model, 'http_get', side_effect=interrupt):
                with self.assertRaises(ConnectionError):
                    prepare_model.download_weights(self.folder)
            self.assertEqual(partial.read_bytes(), full[:offset])
            prepare_model.download_weights(self.folder)
        self.assertEqual(seen_ranges, ['bytes=4-'])
        self.assertEqual((self.folder / 'weights.npz').read_bytes(), full)
        self.assertFalse(partial.exists())
