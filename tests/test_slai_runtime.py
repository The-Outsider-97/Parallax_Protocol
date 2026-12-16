"""Native layout and worker path-policy regression tests (no agent substitutes)."""
from pathlib import Path
import sys
import tempfile
import unittest

from utils.slai_runtime import configure_runtime, native_slai_root, worker_checkout_allowed


class NativeRuntimeTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve() / "SLAI with spaces"
        self.project = self.root / "applications" / "Parallax_Protocol"
        self.project.mkdir(parents=True)
        self.old_path = sys.path[:]
        self.addCleanup(lambda: sys.path.__setitem__(slice(None), self.old_path))
        for marker in ("applications/tools/errors.py", "applications/tools/agents.py",
                       "logs/logger.py", "src/__init__.py"):
            path = self.root / marker
            path.parent.mkdir(parents=True, exist_ok=True)
            path.touch()

    def test_native_discovery_and_current_interpreter(self):
        self.assertEqual(native_slai_root(self.project), self.root)
        for _ in range(2):
            self.assertEqual(configure_runtime(project=self.project), (self.root, Path(sys.executable)))
        self.assertEqual(sys.path[:2], [str(self.project), str(self.root)])
        self.assertEqual(sys.path.count(str(self.root)), 1)

    def test_native_worker_only_accepts_actual_parent(self):
        self.assertTrue(worker_checkout_allowed(self.root, self.project))
        self.assertFalse(worker_checkout_allowed(self.root.parent, self.project))
        self.assertFalse(worker_checkout_allowed(self.project.parent, self.project))
        self.assertFalse(worker_checkout_allowed(self.project, self.project))
        self.assertFalse(worker_checkout_allowed(self.project / "worker", self.project))
        self.assertTrue(worker_checkout_allowed(self.root.parent / "external", self.project))

    def test_missing_marker_and_standalone(self):
        (self.root / "applications/tools/agents.py").unlink()
        self.assertIsNone(native_slai_root(self.project))
        self.assertFalse(worker_checkout_allowed(self.root, self.project))
        self.assertEqual(configure_runtime(project=self.project), (None, None))
        self.assertEqual(sys.path, self.old_path)
        self.assertIsNone(native_slai_root(self.root / "other" / "Parallax_Protocol"))

    def test_explicit_worker_override(self):
        checkout, python = self.root.parent / "external", Path(sys.executable)
        self.assertEqual(configure_runtime(checkout, python, project=self.project), (checkout, python))
        self.assertEqual(sys.path[1], str(self.root))
        with self.assertRaises(ValueError):
            configure_runtime(checkout, project=self.project)
