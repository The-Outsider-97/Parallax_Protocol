"""Local Parallax application lifecycle and use-case orchestration.

The HTTP server and database are shared SLAI infrastructure. This object owns
the catalog, durable mission store and bounded forecast workload. It never
loads a fallback engine or supplies artificial controller responses.
"""
from __future__ import annotations

from contextlib import contextmanager
from pathlib import Path
from threading import BoundedSemaphore, Condition
from typing import Any, Iterator

import yaml
from applications.tools.errors import AppError
from logs.logger import get_logger

from core.scenario import load_scenarios
from core.state import RULES_VERSION, SCHEMA_VERSION, Scenario, to_primitive
from services.forecast import forecast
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


class ParallaxApplication:
    """One authenticated local operator; not a multi-user/remote deployment."""

    def __init__(self, *, data_dir: Path, config_path: Path | None = None,
                 max_matches: int = DEFAULT_MAX_MATCHES):
        try:
            scenarios = load_scenarios(config_path, force_reload=True)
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
        self._store = MissionStore(Path(data_dir) / "missions.sqlite3", max_matches=max_matches)
        logger.info("Parallax application initialized | scenarios=%d", len(scenarios))

    @contextmanager
    def _operation(self) -> Iterator[None]:
        with self._condition:
            if self._closing:
                raise ApplicationClosedError("Parallax is shutting down.")
            self._active += 1
        try:
            yield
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
                    "schema_version": SCHEMA_VERSION, "mode": "solo", "scenario_count": len(self._scenarios)}

    def check_storage(self) -> bool:
        with self._operation():
            return self._store.integrity()

    def scenarios(self) -> tuple[dict[str, Any], ...]:
        with self._operation():
            return tuple({"id": s.id, "title": s.title, "rounds": s.rounds,
                          "relay_count": len(s.relays), "trunk_count": len(s.trunks)}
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
