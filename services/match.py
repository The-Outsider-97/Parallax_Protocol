"""Thread-safe in-process authoritative mission session.

This is a trusted host primitive, not an HTTP authorization or persistence
layer. One owner is assigned by the caller; authentication, durable storage,
network transport and competitive orchestration are separate responsibilities.
"""
from __future__ import annotations

from dataclasses import dataclass
from threading import RLock
from typing import Any

from core.actions import LockedBatch, legal_intents
from core.observation import Observation, observe, observation_digest
from core.rules import begin_round, commit_batch, new_game, resolve_round, terminal_debrief
from core.state import Action, GameState, Scenario
from services.replay import build_replay, restore_replay
from utils.pp_errors import MatchStateError, ObservationAccessError


@dataclass(frozen=True)
class MissionView:
    match_id: str
    participant: str
    revision: int
    committed: bool
    observation_token: str
    observation: Observation
    legal_actions: tuple[Action, ...]


class MissionSession:
    """Single mission with immutable commits and optimistic revision guards.

    Every mutation is locked and publishes its successor only after full
    validation. Repeated/stale requests fail without duplicate execution.
    Checkpoints are allowed only without an unresolved commitment.
    """
    def __init__(self, match_id: str, participant: str, scenario: Scenario):
        if any(type(x) is not str or not x or len(x) > 128 for x in (match_id, participant)):
            raise ValueError("Invalid host-supplied mission identity.")
        self._match_id = match_id
        self._participant = participant
        self._state = new_game(scenario)
        self._lock = RLock()
        self._revision = 0
        self._batch: LockedBatch | None = None

    @classmethod
    def restore(cls, match_id: str, participant: str, replay: bytes) -> MissionSession:
        state = restore_replay(replay)
        session = cls(match_id, participant, state.scenario)
        session._state = state
        # A restore must use a fresh host-assigned match ID; no stale request
        # from a prior session should be routed to this restored instance.
        return session

    def _authorize(self, match_id: str, participant: str) -> None:
        if match_id != self._match_id or participant != self._participant:
            raise ObservationAccessError("Mission access is not authorized.")

    def _guard(self, match_id: str, participant: str, revision: int) -> None:
        self._authorize(match_id, participant)
        if type(revision) is not int or revision != self._revision:
            raise MatchStateError("Mission revision is stale.")

    def _view(self) -> MissionView:
        observation = observe(self._state)
        return MissionView(self._match_id, self._participant, self._revision,
                           self._batch is not None, observation_digest(observation), observation,
                           () if self._batch is not None else legal_intents(observation))

    def view(self, match_id: str, participant: str) -> MissionView:
        with self._lock:
            self._authorize(match_id, participant)
            return self._view()

    def commit(self, match_id: str, participant: str, revision: int,
               observation_token: str, actions: Any) -> MissionView:
        with self._lock:
            self._guard(match_id, participant, revision)
            if self._batch is not None:
                raise MatchStateError("A batch is already committed.")
            batch = commit_batch(self._state, actions)
            if observation_token != batch.observation_token:
                raise MatchStateError("Observation token is stale.")
            self._batch = batch
            self._revision += 1
            return self._view()

    def resolve(self, match_id: str, participant: str, revision: int) -> MissionView:
        with self._lock:
            self._guard(match_id, participant, revision)
            if self._batch is None:
                raise MatchStateError("No committed batch.")
            self._state = resolve_round(self._state, self._batch)
            self._batch = None
            self._revision += 1
            return self._view()

    def advance(self, match_id: str, participant: str, revision: int) -> MissionView:
        with self._lock:
            self._guard(match_id, participant, revision)
            if self._batch is not None or self._state.phase != "review":
                raise MatchStateError("Mission is not ready to advance.")
            self._state = begin_round(self._state)
            self._revision += 1
            return self._view()

    def trusted_checkpoint(self) -> bytes:
        """Host-only private replay; never return it as an active client response."""
        with self._lock:
            if self._batch is not None:
                raise MatchStateError("Resolve the committed batch before checkpointing.")
            return build_replay(self._state)

    def trusted_debrief(self) -> dict[str, Any]:
        with self._lock:
            return terminal_debrief(self._state)
