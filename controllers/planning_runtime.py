"""Keep mutable Planning Agent state private to one worker, using SLAI's loader."""
from __future__ import annotations

from copy import deepcopy
from pathlib import Path

import yaml


def private_planning_config(config: dict, directory: Path) -> dict:
    """Preserve algorithms/models while isolating mutable persistence."""
    result = deepcopy(config)
    result.pop("__config_path__", None)
    memory = result["planning_memory"]
    memory.update(checkpoints_dir=str(directory / "checkpoints"),
                  auto_save_interval=0, load_latest_on_start=False, prune_on_start=False)
    selector = result["heuristic_selector"]
    selector.update(persist_performance=False,
                    performance_log_path=str(directory / "heuristic_performance.joblib"))
    predictor = result.get("plan_success_predictor")
    if predictor is not None:
        predictor.update(record_observations=False,
                         observation_log=str(directory / "observations.jsonl"))
    return result


def configure_planning_runtime(loader, directory: Path) -> None:
    """Use the reviewed SLAI config loader's default path in this process only.

    This is not a replacement loader. The native YAML is read and validated by
    SLAI, then its actual loader consumes a private derivative. A changed
    loader contract must fail explicitly rather than use shared mutable state.
    """
    directory.mkdir(parents=True, exist_ok=False)
    source = loader.load_global_config()
    private = private_planning_config(source, directory)
    path = directory / "planning_config.yaml"
    path.write_text(yaml.safe_dump(private, sort_keys=False, allow_unicode=True), encoding="utf-8")
    if not hasattr(loader, "DEFAULT_CONFIG_PATH"):
        raise RuntimeError("SLAI planning config loader has no supported default-path contract.")
    loader.DEFAULT_CONFIG_PATH = str(path.resolve())
    loaded = loader.load_global_config(force_reload=True)
    loaded.pop("__config_path__", None)
    if loaded != private:
        raise RuntimeError("SLAI planning config loader did not activate private worker configuration.")
