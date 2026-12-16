"""Real Git working-tree tests; no fake agents or simulated Git results."""
from pathlib import Path
import subprocess
import tempfile
import unittest

from utils.runtime_identity import bind_runtime_identity, checkout_identity


class RuntimeIdentityTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve() / "SLAI checkout"
        self.root.mkdir()
        self.git("init", "-q")
        self.git("config", "user.name", "Parallax Test")
        self.git("config", "user.email", "test@example.invalid")
        self.write("src/agent.py", "value = 1\n")
        self.write("logs/run.log", "initial\n")
        self.write("logs/parsed_metrics.json", "{}\n")
        self.write("src/agents/planning/models/heuristic_performance.joblib", "stats")
        self.write("src/agents/planning/models/gb_heuristic_model.pkl", "model")
        self.write("src/agents/planning/configs/planning_config.yaml", "setting: true\n")
        self.write("data/unrelated.json", "{}")
        self.git("add", ".")
        self.git("commit", "-qm", "initial")
        self.head = self.git("rev-parse", "HEAD").strip()
        self.reviewed = frozenset({self.head})

    def git(self, *args):
        return subprocess.run(["git", "-C", str(self.root), *args], check=True,
                              capture_output=True, text=True).stdout

    def write(self, name, value):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(value, encoding="utf-8")

    def local(self):
        return checkout_identity(self.root, self.reviewed, local=True)

    def test_strict_qualification_stays_strict(self):
        self.assertEqual(checkout_identity(self.root, self.reviewed), self.head)
        self.write("src/agent.py", "value = 2\n")
        with self.assertRaises(ValueError):
            checkout_identity(self.root, self.reviewed)
        with self.assertRaises(ValueError):
            checkout_identity(self.root, frozenset())

    def test_dirty_local_runtime_is_distinct_and_repeatable(self):
        before = self.local()
        self.assertRegex(before, r"^local-v2:[0-9a-f]{40}:[0-9a-f]{64}$")
        self.write("src/agent.py", "value = 2\n")
        after = self.local()
        self.assertNotEqual(before, after)
        self.assertEqual(after, self.local())
        self.git("add", "src/agent.py")
        self.assertEqual(after, self.local())
        self.write("src/new_agent.py", "value = 3\n")
        self.assertNotEqual(after, self.local())

    def test_runtime_outputs_and_nested_app_do_not_invalidate_local_identity(self):
        before = self.local()
        self.write("logs/run.log", "changed\n")
        self.write("logs/parsed_metrics.json", '{"count":1}\n')
        self.write("logs/runtime/app_123.log", "new output\n")
        self.write("applications/Parallax_Protocol/app.py", "nested app\n")
        self.write("data/unrelated.json", '{"updated":true}')
        self.write("src/agents/planning/models/heuristic_performance.joblib", "new stats")
        self.write("src/agents/planning/checkpoints/checkpoints_manifest.json", "[]")
        self.write("src/__pycache__/agent.pyc", "bytecode")
        self.assertEqual(before, self.local())

    def test_model_and_config_changes_are_still_bound(self):
        before = self.local()
        self.write("src/agents/planning/models/gb_heuristic_model.pkl", "new model")
        after = self.local()
        self.assertNotEqual(before, after)
        self.write("src/agents/planning/configs/planning_config.yaml", "setting: false\n")
        self.assertNotEqual(after, self.local())

    def test_only_unplayed_local_matches_can_rebind(self):
        before = self.local()
        legacy = before.replace("local-v2:", "local:")
        self.write("src/agent.py", "value = 2\n")
        after = self.local()
        for stored in (legacy, before):
            self.assertEqual(bind_runtime_identity(stored, after, completed_rounds=0), after)
            with self.assertRaises(ValueError):
                bind_runtime_identity(stored, after, completed_rounds=1)
        with self.assertRaises(ValueError):
            bind_runtime_identity(self.head, after, completed_rounds=0)
        self.assertEqual(bind_runtime_identity(after, after, completed_rounds=4), after)

    def test_unreviewed_native_revision_is_local_only(self):
        self.assertEqual(self.local(), checkout_identity(self.root, frozenset(), local=True))
        with self.assertRaises(ValueError):
            checkout_identity(self.root, frozenset())
        with self.assertRaises(ValueError):
            checkout_identity(self.root / "src", self.reviewed, local=True)
