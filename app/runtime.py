"""Local Parallax application lifecycle and use-case orchestration.

The HTTP server and database are shared SLAI infrastructure. This object owns
the catalog, durable mission store and bounded forecast workload. It never
loads a fallback engine or supplies artificial controller responses.
"""
from __future__ import annotations

from contextlib import contextmanager
from pathlib import Path
import os
import sqlite3
import stat
from threading import BoundedSemaphore, Condition
from typing import Any, Iterator

import yaml
from applications.tools.errors import AppError, classify_oserror, classify_sqlite
from logs.logger import get_logger

from core.scenario import load_scenarios
from core.rules import new_game
from core.state import RULES_VERSION, SCHEMA_VERSION, Scenario, to_primitive
from services.forecast import forecast
from services.competition import ControllerRuntime, MODES
from core.observation import observe, observation_digest
from .competition import CompetitionStore
from utils.pp_errors import (
    ApplicationClosedError, ApplicationStartupError, ForecastBusyError,
    MatchStateError, ScenarioValidationError,
)
from .store import MissionStore, PARTICIPANT, MutationReceipt

logger = get_logger("Parallax Application")
TITLE = "Parallax Protocol"
SLUG = "parallax"
API_VERSION = 1
DEFAULT_MAX_MATCHES = 128
FORECAST_WORKERS = 2
LEGACY_RULES_VERSION = "pp-core-1"
MISSION_DB_NAME = "missions.sqlite3"


class ParallaxApplication:
    """One authenticated local operator; not a multi-user/remote deployment."""

    def __init__(self, *, data_dir: Path, config_path: Path | None = None,
                 max_matches: int = DEFAULT_MAX_MATCHES, slai_python: Path | None = None,
                 slai_checkout: Path | None = None):
        try:
            scenarios = load_scenarios(config_path, force_reload=True)
            for scenario in scenarios:
                new_game(scenario)
        except (AppError, OSError, ValueError, yaml.YAMLError) as exc:
            raise ApplicationStartupError(
                "Parallax scenario configuration could not be loaded.",
                hint="Check the configured YAML against docs/ENGINE.md and the shipped schema.",
            ) from exc
        self._scenarios = {s.id: s for s in scenarios}
        self._condition = Condition()
        self._active = 0
        self._closing = self._closed = False
        self._forecast_slots = BoundedSemaphore(FORECAST_WORKERS)
        # Private scenario/replay data must not be readable through the static
        # server or a shared Unix data directory. Windows uses the caller's ACL.
        root = Path(data_dir).expanduser().resolve()
        try:
            root.mkdir(mode=0o700, parents=True, exist_ok=True)
            if os.name == "posix" and (stat.S_IMODE(root.stat().st_mode) & 0o077
                                       or root.stat().st_uid != os.getuid()):
                raise ApplicationStartupError(
                    "The mission data directory must be private to the current user.",
                    hint="Choose an owned directory with permissions 0700.",
                )
        except OSError as exc:
            raise classify_oserror(exc, "initialize mission storage") from exc
        # Never replay old checkpoints using newer transition rules. Keep the
        # complete legacy SQLite database, WAL and receipts in their original
        # directory; the versioned directory has independent backups.
        self._legacy_saves_present = (root / MISSION_DB_NAME).exists() or (
            root / LEGACY_RULES_VERSION / MISSION_DB_NAME).exists()
        version_root = root / RULES_VERSION
        try:
            if version_root.is_symlink():
                raise ApplicationStartupError("Versioned mission directory must not be a symlink.")
            version_root.mkdir(mode=0o700, exist_ok=True)
            if os.name == "posix" and (stat.S_IMODE(version_root.stat().st_mode) & 0o077
                                       or version_root.stat().st_uid != os.getuid()):
                raise ApplicationStartupError("Versioned mission directory must be private.")
        except OSError as exc:
            raise classify_oserror(exc, "initialize versioned mission storage") from exc
        self._store = MissionStore(version_root / MISSION_DB_NAME, max_matches=max_matches)
        try:
            self._competitions = CompetitionStore(version_root / "competitions.sqlite3",
                runtime=ControllerRuntime(slai_python, slai_checkout), max_matches=max_matches)
        except BaseException:
            self._store.close()
            raise
        self._slai_configured = slai_python is not None and slai_checkout is not None
        logger.info("Parallax application initialized | scenarios=%d", len(scenarios))

    @contextmanager
    def _operation(self) -> Iterator[None]:
        with self._condition:
            if self._closing:
                raise ApplicationClosedError("Parallax is shutting down.")
            self._active += 1
        try:
            yield
        except sqlite3.Error as exc:
            raise classify_sqlite(exc, "access mission storage") from exc
        except OSError as exc:
            if isinstance(exc, AppError):
                raise
            raise classify_oserror(exc, "access mission storage") from exc
        finally:
            with self._condition:
                self._active -= 1
                self._condition.notify_all()

    def close(self) -> None:
        with self._condition:
            if self._closing:
                self._condition.wait_for(lambda: self._closed)
                return
            self._closing = True
            self._condition.wait_for(lambda: self._active == 0)
            try:
                try:
                    self._competitions.close()
                finally:
                    self._store.close()
            finally:
                self._closed = True
                self._condition.notify_all()
        logger.info("Parallax application closed")

    def __enter__(self) -> ParallaxApplication:
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()

    def health(self) -> dict[str, Any]:
        with self._operation():
            # No private paths, scenarios, tokens, digests or fictional agent status.
            return {"status": "ready", "api_version": API_VERSION, "rules_version": RULES_VERSION,
                    "schema_version": SCHEMA_VERSION, "mode": "solo", "scenario_count": len(self._scenarios),
                    "legacy_saves_present": self._legacy_saves_present}

    def check_storage(self) -> dict[str, int]:
        """Explicit full logical verification, not part of routine health polling."""
        with self._operation():
            return self._store.audit()

    def competition_health(self):
        with self._operation():
            return {"modes": list(MODES), "slai_configured": self._slai_configured}

    def competition_audit(self):
        with self._operation():
            return self._competitions.audit()

    def competition_create(self, request_id, mode, scenario_id):
        with self._operation():
            return self._competitions.create(request_id, mode, scenario_id, self._lookup)

    def competition_list(self, *, offset, limit):
        with self._operation():
            return self._competitions.list(offset=offset, limit=limit)

    def competition_view(self, match_id):
        with self._operation():
            return self._competitions.view(match_id)

    def competition_step(self, match_id, request_id, revision, token, actions):
        with self._operation():
            return self._competitions.step(match_id, request_id, revision, token, actions)

    def competition_project(self, match_id, revision, token, actions, *, horizon, max_hypotheses, node_budget):
        with self._operation():
            if not self._forecast_slots.acquire(blocking=False):
                raise ForecastBusyError("Forecast capacity is busy.")
            try:
                pair = self._competitions.pair(match_id)
                if (pair.status != "active" or not pair.human or pair.left.phase != "planning"
                        or pair.revision != revision):
                    raise MatchStateError("Forecast requires current active human planning revision.")
                observation = observe(pair.left)
                if observation_digest(observation) != token:
                    raise MatchStateError("Observation token is stale.")
                result = forecast(observation, actions, horizon=horizon,
                                  max_hypotheses=max_hypotheses, node_budget=node_budget)
                return {"match_id": match_id, "revision": revision, "observation_token": token,
                        "forecast": to_primitive(result)}
            finally:
                self._forecast_slots.release()

    def competition_cancel(self, match_id, request_id, revision):
        with self._operation():
            return self._competitions.cancel(match_id, request_id, revision)

    def competition_replay(self, match_id, side):
        with self._operation():
            return self._competitions.replay(match_id, side)

    def scenarios(self) -> tuple[dict[str, Any], ...]:
        with self._operation():
            return tuple({"id": s.id, "title": s.title, "rounds": s.rounds,
                          "relay_count": len(s.relays), "trunk_count": len(s.trunks),
                          "qualification_profile": s.qualification_profile}
                         for s in self._scenarios.values())

    def _lookup(self, scenario_id: str) -> Scenario:
        try:
            return self._scenarios[scenario_id]
        except KeyError as exc:
            raise ScenarioValidationError("Unknown scenario ID.") from exc

    def create(self, request_id: str, scenario_id: str) -> MutationReceipt:
        with self._operation():
            return self._store.create(request_id, scenario_id, self._lookup)

    def matches(self, *, offset: int, limit: int) -> dict[str, Any]:
        with self._operation():
            return self._store.list(offset=offset, limit=limit)

    def view(self, match_id: str):
        with self._operation():
            return self._store.session(match_id).view(match_id, PARTICIPANT)

    def mutate(self, match_id: str, request_id: str, operation: str, revision: int,
               *, token: str | None = None, actions: list[dict[str, Any]] | None = None) -> MutationReceipt:
        with self._operation():
            return self._store.mutate(match_id, request_id, operation, revision,
                                      token=token, actions=actions)

    def project(self, match_id: str, revision: int, token: str, actions: list[dict[str, Any]],
                *, horizon: int, max_hypotheses: int, node_budget: int) -> dict[str, Any]:
        with self._operation():
            if not self._forecast_slots.acquire(blocking=False):
                raise ForecastBusyError("Forecast capacity is busy. Retry when a projection finishes.")
            try:
                view = self._store.session(match_id).view(match_id, PARTICIPANT)
                if view.revision != revision or view.observation_token != token or view.committed:
                    raise MatchStateError("Forecast requires the current uncommitted planning revision.")
                result = forecast(view.observation, actions, horizon=horizon,
                                  max_hypotheses=max_hypotheses, node_budget=node_budget)
                return {"match_id": match_id, "revision": revision, "observation_token": token,
                        "forecast": to_primitive(result)}
            finally:
                self._forecast_slots.release()

    def debrief(self, match_id: str, *, start_round: int, limit: int) -> dict[str, Any]:
        with self._operation():
            return self._store.session(match_id).trusted_debrief(start_round=start_round, limit=limit)

    def export_replay(self, match_id: str) -> bytes:
        with self._operation():
            session = self._store.session(match_id)
            if session.view(match_id, PARTICIPANT).observation.phase != "terminal":
                raise MatchStateError("Private replay export is available only after mission termination.")
            return session.trusted_checkpoint()
