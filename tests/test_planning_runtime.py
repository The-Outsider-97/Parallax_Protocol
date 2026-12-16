"""Private planning configuration tests; no replacement agent implementation."""
from pathlib import Path
import tempfile
import unittest

import yaml

from controllers.planning_runtime import private_planning_config


class PlanningRuntimeTests(unittest.TestCase):
    def test_isolation_preserves_model_and_algorithm_settings(self):
        source = {
            "__config_path__": "native.yaml",
            "heuristic_model_path": "src/agents/planning/models/",
            "planning_memory": {"checkpoints_dir": "shared/checkpoints", "max_checkpoints": 100,
                                "auto_save_interval": 300, "load_latest_on_start": True},
            "heuristic_selector": {"persist_performance": True, "performance_log_path": "shared/stats.joblib",
                                   "heuristic_priority": ["FC", "CBR"], "speed_weight": 0.3},
            "plan_success_predictor": {"enabled": True, "model_path": "models/manifest.json",
                                       "record_observations": True, "observation_log": "shared/log.jsonl"},
        }
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            a = private_planning_config(source, root / "a")
            b = private_planning_config(source, root / "b")
            self.assertEqual(a["heuristic_model_path"], source["heuristic_model_path"])
            self.assertEqual(a["heuristic_selector"]["heuristic_priority"], ["FC", "CBR"])
            self.assertEqual(a["plan_success_predictor"]["model_path"], "models/manifest.json")
            self.assertEqual(a["planning_memory"]["checkpoints_dir"], str(root / "a/checkpoints"))
            self.assertNotEqual(a["planning_memory"]["checkpoints_dir"], b["planning_memory"]["checkpoints_dir"])
            self.assertFalse(a["heuristic_selector"]["persist_performance"])
            self.assertFalse(a["plan_success_predictor"]["record_observations"])
            self.assertEqual(a["planning_memory"]["auto_save_interval"], 0)
            self.assertTrue(source["heuristic_selector"]["persist_performance"])
            self.assertEqual(source["planning_memory"]["checkpoints_dir"], "shared/checkpoints")
            self.assertEqual(yaml.safe_load(yaml.safe_dump(a)), a)

    def test_legacy_config_without_predictor(self):
        source = {"planning_memory": {}, "heuristic_selector": {}}
        result = private_planning_config(source, Path("private"))
        self.assertNotIn("plan_success_predictor", result)
        self.assertEqual(source, {"planning_memory": {}, "heuristic_selector": {}})


if __name__ == "__main__":
    unittest.main()
