"""Real OS subprocess fault tests; these children are transport fixtures, not SLAI agents."""
from __future__ import annotations

import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from time import monotonic

from applications.tools import errors, validation
from controllers.protocol import MAX_FRAME, SLAI_REVISION, decode_frame, startup_response
from controllers.transport import WorkerTransport


class WorkerTransportTests(unittest.TestCase):
    def child(self, source, *, limit=1024):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        worker = WorkerTransport([sys.executable, "-I", "-u", "-c", source],
                                 cwd=Path(directory.name), env=os.environ.copy(), max_frame=limit)
        self.addCleanup(worker.close)
        return worker

    def test_persistent_real_pipe_and_stderr_separation(self):
        worker = self.child("import sys\nprint('ready', flush=True)\n"
                            "for line in sys.stdin.buffer:\n"
                            " print('diagnostic', file=sys.stderr, flush=True)\n"
                            " sys.stdout.buffer.write(line); sys.stdout.buffer.flush()\n")
        self.assertEqual(worker.exchange(None, 3), b"ready\n")
        for i in range(20):
            frame = ('{"id":%d}\n' % i).encode()
            self.assertEqual(worker.exchange(frame, 3), frame)
        worker.close(graceful=True)
        self.assertEqual(worker.diagnostic_tail().count("diagnostic"), 20)
        self.assertIsNotNone(worker.process.poll())
        with self.assertRaises(OSError):
            worker.exchange(None, 1)

    def test_maximum_frame_and_following_exchange(self):
        limit = 128 * 1024
        worker = self.child("import sys\nfor line in sys.stdin.buffer:\n"
                            " sys.stdout.buffer.write(line); sys.stdout.buffer.flush()\n", limit=limit)
        frame = b"x" * (limit - 1) + b"\n"
        self.assertEqual(worker.exchange(frame, 3), frame)
        self.assertEqual(worker.exchange(b"next\n", 3), b"next\n")

    def test_unsolicited_concatenated_frames_rejected(self):
        worker = self.child("import os; os.write(1, b'first\\nsecond\\n')")
        with self.assertRaises(ValueError):
            worker.exchange(None, 3)
        self.assertIsNotNone(worker.process.poll())

    def test_buffered_startup_error_survives_child_exit(self):
        worker = self.child("print('startup failure', flush=True)")
        worker.process.wait(timeout=5)
        self.assertEqual(worker.exchange(None, 3), b"startup failure\n")
        with self.assertRaises(OSError):
            worker.exchange(b"request\n", 1)

    def test_real_worker_missing_agent_dependency_fails_closed(self):
        # Copy only the actual worker and shared IPC dependencies. The
        # deliberately incomplete checkout contains no stand-in agent.
        root = Path(__file__).resolve().parents[1]
        with tempfile.TemporaryDirectory() as directory:
            stage = Path(directory)
            for relative in ("controllers/worker.py", "controllers/protocol.py",
                             "controllers/startup_diagnostics.py", "controllers/worker_io.py",
                             "controllers/planning_runtime.py",
                             "utils/pp_helpers.py", "utils/pp_errors.py"):
                target = stage / relative
                target.parent.mkdir(exist_ok=True)
                shutil.copyfile(root / relative, target)
            for package in ("controllers", "utils", "applications", "applications/tools"):
                target = stage / package
                target.mkdir(exist_ok=True)
                (target / "__init__.py").touch()
            for module in (errors, validation):
                source = Path(module.__file__)
                shutil.copyfile(source, stage / "applications/tools" / source.name)
            for mode in ("reasoning", "full"):
                with self.subTest(mode=mode):
                    worker = WorkerTransport(
                        [sys.executable, "-I", "-X", "utf8", "-B", "-u", str(stage / "controllers/worker.py"),
                         str(stage), SLAI_REVISION], cwd=stage,
                        env={**os.environ, "PARALLAX_WORKER_MODE": mode}, max_frame=MAX_FRAME)
                    try:
                        self.assertEqual(worker.process.wait(timeout=10), 1)
                        reply = startup_response(decode_frame(worker.exchange(None, 3)), SLAI_REVISION, mode)
                        self.assertEqual(reply["status"], "error")
                        self.assertEqual(reply["error"], "dependency_missing")
                        self.assertEqual(reply["diagnostic"], {"component": "agent_hub",
                            "exception": "ModuleNotFoundError", "missing_module": "applications.tools.agents"})
                    finally:
                        worker.close()
                    self.assertIn("ModuleNotFoundError", worker.diagnostic_tail())

    def test_timeout_reaps_hung_child(self):
        worker = self.child("import time; print('ready', flush=True); time.sleep(60)")
        self.assertEqual(worker.exchange(None, 3), b"ready\n")
        started = monotonic()
        with self.assertRaises(TimeoutError):
            worker.exchange(b"request\n", 0.15)
        self.assertLess(monotonic() - started, 5)
        self.assertIsNotNone(worker.process.poll())

    def test_dead_child_and_partial_frame(self):
        for source in ("import os; os._exit(17)", "print('partial', end='', flush=True)"):
            with self.subTest(source=source):
                worker = self.child(source)
                with self.assertRaises((OSError, ValueError)):
                    worker.exchange(None, 3)
                worker.close()
                self.assertIsNotNone(worker.process.poll())

    def test_oversized_frame_rejected(self):
        worker = self.child("print('x' * 1024, flush=True)", limit=64)
        with self.assertRaises(ValueError):
            worker.exchange(None, 3)
        self.assertIsNotNone(worker.process.poll())

    def test_blocked_write_is_bounded(self):
        worker = self.child("import time; print('ready', flush=True); time.sleep(60)",
                            limit=2 * 1024 * 1024)
        self.assertEqual(worker.exchange(None, 3), b"ready\n")
        with self.assertRaises(TimeoutError):
            worker.exchange(b"x" * (1024 * 1024) + b"\n", 0.15)
        self.assertIsNotNone(worker.process.poll())

    def test_multiline_or_oversize_request_is_never_sent(self):
        worker = self.child("import sys\nfor line in sys.stdin.buffer: sys.stdout.buffer.write(line)\n",
                            limit=64)
        for frame in (b"a\nb\n", b"x" * 64 + b"\n", b"partial"):
            with self.assertRaises(ValueError):
                worker.exchange(frame, 1)
        worker.close()

    def test_abrupt_external_kill(self):
        worker = self.child("import time; print('ready', flush=True); time.sleep(60)")
        self.assertEqual(worker.exchange(None, 3), b"ready\n")
        worker.process.kill()
        worker.process.wait(timeout=3)
        with self.assertRaises(OSError):
            worker.exchange(b"request\n", 1)
        worker.close()


if __name__ == "__main__":
    unittest.main()
