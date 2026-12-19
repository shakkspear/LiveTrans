"""No native speech service or microphone. Exercise helper failures deterministically."""
import io
import queue
from pathlib import Path
import subprocess
import sys
import threading
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
import apple_stream
import numpy as np


class AppleShutdown(unittest.TestCase):
    def setUp(self):
        api = SimpleNamespace(RATE=16000, PRINT_LOCK=threading.Lock(), QUIT_REQUESTED=True, STOP=object(),
                              SOURCE="en", RESET=object(), WhisperASR=Mock(), diag=Mock())
        self.args = SimpleNamespace(save_audio=False, file_speed=1, stop=threading.Event())
        self.errors = []
        with patch("session.load_config", return_value={}):
            self.pipeline = apple_stream.ApplePipeline(api, self.args, None, SimpleNamespace(), self.errors, {})
        self.proc = Mock(stdin=io.BytesIO(), stdout=io.BytesIO(), stderr=io.BytesIO())
        self.proc.poll.side_effect = lambda: -9 if self.proc.kill.called else None
        self.waits = []

        def wait(timeout=None):
            self.waits.append(timeout)
            if self.proc.poll() is not None:
                return self.proc.poll()
            if timeout is None:
                return 0  # Record an unbounded wait instead of hanging the test.
            raise subprocess.TimeoutExpired("fake-apple", timeout)

        self.proc.wait.side_effect = wait

    def assert_reaped(self):
        self.assertNotIn(None, self.waits)
        self.proc.terminate.assert_called_once()
        self.proc.kill.assert_called_once()
        self.assertTrue(self.args.stop.is_set())
        self.assertTrue(self.errors)

    def test_quit_times_out_then_reaps_stubborn_helper(self):
        self.pipeline.process = self.proc
        raw = queue.SimpleQueue()
        raw.put(self.pipeline.api.STOP)
        self.pipeline.feed(raw)
        self.assert_reaped()
        self.assertEqual(self.waits[0], 8)
        self.assertEqual(len(self.waits), 3)

    def feed_block(self, write, writable):
        self.proc.stdin = Mock()
        self.proc.stdin.write.side_effect = write
        self.pipeline.process = self.proc
        raw = queue.SimpleQueue()
        raw.put(np.array([0.0, 0.5, -1.0], dtype=np.float32))
        raw.put(self.pipeline.api.STOP)
        with patch("os.set_blocking") as blocking, patch("select.select", return_value=([], writable, [])):
            self.pipeline.feed(raw)
        blocking.assert_called_once_with(self.proc.stdin.fileno(), False)

    def test_stalled_audio_pipe_does_not_block_shutdown(self):
        self.feed_block(lambda _: None, [])
        self.assert_reaped()

    def test_short_writes_and_transient_backpressure_keep_every_sample(self):
        received = bytearray()
        def write(chunk):
            if self.proc.stdin.write.call_count == 2:
                return None  # Full pipe, then writable again.
            received.extend(chunk[:2])
            return 2
        self.proc.wait.side_effect = None
        self.proc.wait.return_value = 0
        self.feed_block(write, [1])
        self.assertEqual(received, np.array([0, 16383, -32767], dtype="<i2").tobytes())
        self.assertFalse(self.args.stop.is_set())
        self.assertFalse(self.errors)
        self.proc.kill.assert_not_called()

    def test_failed_startup_reaps_stubborn_helper(self):
        ready = threading.Event()
        with patch.object(apple_stream.subprocess, "Popen", return_value=self.proc):
            self.pipeline.worker(ready)
        self.assertTrue(ready.is_set())
        self.assert_reaped()
        self.assertTrue(all(pipe.closed for pipe in (self.proc.stdin, self.proc.stdout, self.proc.stderr)))

    def test_unexpected_eof_stops_even_without_more_audio(self):
        self.proc.stdout.write(b'{"type":"ready","backend":"fixture"}\n')
        self.proc.stdout.seek(0)
        self.proc.poll.side_effect = None
        self.proc.poll.return_value = 7
        with patch.object(apple_stream.subprocess, "Popen", return_value=self.proc):
            self.pipeline.worker(threading.Event())
        self.assertTrue(self.args.stop.is_set())
        self.assertTrue(self.errors)
        self.proc.kill.assert_not_called()
