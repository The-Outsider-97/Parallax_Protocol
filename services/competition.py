"""Parallel Operations: two independent authoritative missions.

A round is all-or-nothing. Each controller receives only its own observation,
and neither opponent's terminal outcome nor private replay is disclosed until
both missions terminate. This is a trusted host service, not remote multiplayer.
"""
from __future__ import annotations

from dataclasses import dataclass, replace
from pathlib import Path
from secrets import token_hex
import re
from typing import Any

from controllers.base import decide
from controllers.npc import investigative, POLICY_VERSION as NPC_VERSION
from controllers.slai import AgentCall, SLAIController, POLICY_VERSION as SLAI_VERSION, _check_checkout
from controllers.protocol import AGENT_OPERATIONS, INTENTS, valid_runtime_identity
from utils.slai_runtime import worker_checkout_allowed
from utils.runtime_identity import bind_runtime_identity
from core.actions import legal_intents, operations
from core.observation import observe, observation_digest
from core.rules import begin_round, commit_batch, compare_missions, new_game, resolve_round, terminal_debrief
from core.state import Action, GameState, Scenario, scenario_digest, to_primitive
from utils.pp_helpers import canonical_sha256, is_sha256_digest
from services.replay import build_replay, restore_replay
from services.scenario_variants import competitive_variant, COMPETITIVE_VERSION
from utils.pp_errors import (
    APIRequestError, CheckpointIntegrityError, ControllerDependencyError,
    MatchStateError, ObservationAccessError,
)

VERSION = "pp-parallel-1"
MODES = {"PvN": ("P", "N"), "PvS": ("P", "S"), "NvS": ("N", "S"), "SvS": ("S", "S")}
SIDES = ("left", "right")


@dataclass(frozen=True)
class AgentAudit:
    side: str
    round: int
    request_id: str
    observation_token: str
    intent: str
    actions_sha256: str
    calls: tuple[AgentCall, ...]
    worker_ms: int
    search_ms: int


@dataclass(frozen=True)
class ControllerRuntime:
    """Explicit local agent runtime. Workers are fresh per decision.

    No learned or mutable worker state is carried across a durable restart.
    This costs startup time but gives restart-independent policy input.
    """
    python: Path | None = None
    checkout: Path | None = None

    def revision(self) -> str:
        if self.python is None or self.checkout is None:
            raise ControllerDependencyError("Configure an explicit SLAI interpreter and checkout.")
        if not self.python.is_file():
            raise ControllerDependencyError("SLAI interpreter is unavailable.")
        if not worker_checkout_allowed(self.checkout):
            raise ControllerDependencyError("Use the native SLAI parent or a separate worker checkout.")
        return _check_checkout(self.checkout, allow_local=True)

    def actions(self, kind: str, observation, revision: str | None, side: str):
        if kind == "N":
            return decide(investigative, observation), None
        if kind != "S" or revision is None:
            raise ControllerDependencyError("Unsupported autonomous controller.")
        if self.python is None or self.checkout is None:
            raise ControllerDependencyError("The frozen SLAI runtime is not configured.")
        with SLAIController(python=self.python, checkout=self.checkout, mode="full", allow_local=True) as worker:
            if worker.revision != revision:
                raise ControllerDependencyError("SLAI runtime changed during startup.")
            actions = decide(worker, observation)
            trace = worker.last_decision
            if (trace is None or trace.agents != ("reasoning", "planning")
                    or trace.actions != actions or trace.observation_token != observation_digest(observation)):
                raise ControllerDependencyError("Required agent execution evidence is absent.")
            audit = AgentAudit(side, observation.round, trace.request_id, trace.observation_token,
                               trace.intent, canonical_sha256(to_primitive(actions)), trace.calls,
                               trace.worker_ms, trace.search_ms)
            return actions, audit


@dataclass(frozen=True)
class Competition:
    id: str
    mode: str
    revision: int
    left: GameState
    right: GameState
    slai_revision: str | None
    npc_version: str
    slai_version: str
    canceled: bool = False
    seed: str | None = None
    agent_evidence: tuple[AgentAudit, ...] = ()

    @property
    def status(self) -> str:
        if self.canceled:
            return "canceled"
        if self.left.phase == self.right.phase == "terminal":
            return "terminal"
        return "active"

    @property
    def human(self) -> bool:
        return MODES[self.mode][0] == "P"


def create_competition(match_id: str, mode: str, scenario: Scenario, runtime: ControllerRuntime) -> Competition:
    if type(mode) is not str or mode not in MODES:
        raise APIRequestError("Unsupported Parallel Operations mode.")
    revision = runtime.revision() if "S" in MODES[mode] else None
    seed = token_hex(16) if scenario.qualification_profile == "advanced" else None
    frozen = competitive_variant(scenario, seed) if seed is not None else scenario
    return Competition(match_id, mode, 0, new_game(frozen), new_game(frozen),
                       revision, NPC_VERSION, SLAI_VERSION, seed=seed)


def assert_pair(pair: Competition) -> None:
    if (pair.mode not in MODES or type(pair.revision) is not int or pair.revision < 0
            or type(pair.canceled) is not bool
            or ("S" in MODES[pair.mode]) != (pair.slai_revision is not None)
            or (pair.slai_revision is not None and not valid_runtime_identity(pair.slai_revision))
            or any(type(v) is not str or not v or len(v) > 128 for v in (pair.npc_version, pair.slai_version))
            or type(pair.agent_evidence) is not tuple
            or (pair.left.scenario.qualification_profile == "advanced") != (pair.seed is not None)
            or (pair.seed is not None and (type(pair.seed) is not str or not re.fullmatch(r"[a-f0-9]{32}", pair.seed)))
            or scenario_digest(pair.left.scenario) != scenario_digest(pair.right.scenario)):
        raise CheckpointIntegrityError("Invalid competitive checkpoint.")
    states = (pair.left, pair.right)
    completed = max(s.last_completed for s in states)
    if (pair.revision != completed + int(pair.canceled)
            or any(s.phase not in ("planning", "terminal") or
                   (s.phase == "planning" and s.last_completed != completed) for s in states)
            or (pair.canceled and all(s.phase == "terminal" for s in states))):
        raise CheckpointIntegrityError("Competitive round lifecycle is inconsistent.")
    expected = {(side, record.round): canonical_sha256(to_primitive(tuple(a.action for a in record.actions)))
                for side, kind, state in zip(SIDES, MODES[pair.mode], states, strict=True)
                if kind == "S" for record in state.history}
    keys = [(a.side, a.round) for a in pair.agent_evidence]
    if (len(keys) != len(expected) or set(keys) != set(expected)
            or len({a.request_id for a in pair.agent_evidence}) != len(keys)):
        raise CheckpointIntegrityError("Competitive agent evidence inventory is incomplete.")
    for audit in pair.agent_evidence:
        if (type(audit.round) is not int or type(audit.request_id) is not str
                or not re.fullmatch(r"[a-f0-9]{32}", audit.request_id)
                or not is_sha256_digest(audit.observation_token)
                or audit.intent not in INTENTS
                or audit.actions_sha256 != expected[(audit.side, audit.round)]
                or tuple((c.agent, c.operation) for c in audit.calls) != tuple(AGENT_OPERATIONS.items())
                or any(type(n) is not int or n < 0 for n in
                       (audit.worker_ms, audit.search_ms, *(c.elapsed_us for c in audit.calls)))):
            raise CheckpointIntegrityError("Competitive agent evidence is invalid.")


def summary(pair: Competition) -> dict[str, Any]:
    """Active/aborted summaries intentionally reveal no opponent progress."""
    return {"match_id": pair.id, "mode": pair.mode, "scenario_id": pair.left.scenario.id,
            "revision": pair.revision, "status": pair.status}


def public_view(pair: Competition) -> dict[str, Any]:
    result = summary(pair)
    result["controllers"] = list(MODES[pair.mode])
    result["human"] = None
    result["result"] = None
    if pair.status == "active" and pair.human:
        observation = observe(pair.left)
        result["human"] = {
            "observation": to_primitive(observation),
            "observation_token": observation_digest(observation),
            "legal_actions": to_primitive(legal_intents(observation)) if pair.left.phase == "planning" else [],
            "operation_costs": {k: to_primitive(v.cost) for k, v in operations(observation.tuning).items()},
        }
    elif pair.status == "terminal":
        comparison = compare_missions(pair.left, pair.right)
        result["result"] = {"winner": "left" if comparison > 0 else "right" if comparison < 0 else "tie",
                            "left": terminal_debrief(pair.left), "right": terminal_debrief(pair.right),
                            "npc_version": pair.npc_version, "slai_version": pair.slai_version,
                            "slai_revision": pair.slai_revision, "seed": pair.seed,
                            "generator_version": COMPETITIVE_VERSION if pair.seed else None,
                            "agent_evidence": to_primitive(pair.agent_evidence)}
    return result


def advance_pair(pair: Competition, revision: int, token: str | None, actions: list | None,
                 runtime: ControllerRuntime) -> Competition:
    assert_pair(pair)
    if pair.status != "active" or type(revision) is not int or revision != pair.revision:
        raise MatchStateError("Competition is not active or its revision is stale.")
    if pair.npc_version != NPC_VERSION:
        raise ControllerDependencyError("The frozen NPC policy version is unavailable.")
    if pair.slai_revision is not None:
        try:
            current = runtime.revision()
            bound = bind_runtime_identity(pair.slai_revision, current, completed_rounds=pair.revision)
        except ValueError as exc:
            raise ControllerDependencyError(str(exc)) from exc
        # A local round-zero match has no executed agent evidence. Adopt the
        # current policy and identity in the same transaction as its first
        # successful round. Played and formally pinned matches stay frozen.
        if pair.revision == 0 and bound.startswith("local-v2:"):
            pair = replace(pair, slai_revision=bound, slai_version=SLAI_VERSION)
        elif pair.slai_version != SLAI_VERSION:
            raise ControllerDependencyError("The frozen SLAI policy version is unavailable. Start a new match.")
    human_planning = pair.human and pair.left.phase == "planning"
    if human_planning:
        if type(actions) is not list or token != observation_digest(observe(pair.left)):
            raise MatchStateError("Current human observation token and action array are required.")
        human_batch = commit_batch(pair.left, actions)
    elif actions is not None or token is not None:
        raise APIRequestError("This round does not accept a human action batch.")
    else:
        human_batch = None

    # Collect BOTH locks before resolving EITHER mission. An error on either
    # side aborts the whole pure operation, never changes the stored pair.
    states = (pair.left, pair.right)
    locks = []
    evidence = list(pair.agent_evidence)
    for side, kind, state in zip(SIDES, MODES[pair.mode], states, strict=True):
        if state.phase == "terminal":
            locks.append(None)
        elif kind == "P":
            locks.append(human_batch)
        else:
            batch, audit = runtime.actions(kind, observe(state), pair.slai_revision, side)
            locks.append(commit_batch(state, batch))
            if audit is not None:
                evidence.append(audit)
    successors = []
    for state, locked in zip(states, locks, strict=True):
        if locked is not None:
            state = resolve_round(state, locked)
            if state.phase == "review":
                state = begin_round(state)
        successors.append(state)
    result = replace(pair, revision=pair.revision + 1, left=successors[0], right=successors[1],
                     agent_evidence=tuple(evidence))
    assert_pair(result)
    return result


def cancel_pair(pair: Competition, revision: int) -> Competition:
    if pair.status != "active" or type(revision) is not int or revision != pair.revision:
        raise MatchStateError("Competition is not active or its revision is stale.")
    result = replace(pair, canceled=True, revision=pair.revision + 1)
    assert_pair(result)
    return result


def terminal_replay(pair: Competition, side: str) -> bytes:
    if pair.status != "terminal":
        raise ObservationAccessError("Both missions must terminate before replay disclosure.")
    if side not in SIDES:
        raise APIRequestError("Unknown competition side.")
    state = pair.left if side == "left" else pair.right
    raw = build_replay(state)
    if restore_replay(raw) != state:
        raise CheckpointIntegrityError("Competitive replay verification failed.")
    return raw
