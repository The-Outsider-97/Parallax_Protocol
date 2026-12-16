"""Versioned deterministic replay and resumable planning/review checkpoints.

Replay is private authoritative data: it includes the complete initial
scenario, hidden events and trusted digests. Authorization and durable atomic
storage belong to the host. SHA-256 detects inconsistency, not authenticity.
"""
from __future__ import annotations

from typing import Any

from core.rules import begin_round, new_game, step, terminal_debrief
from core.observation import observe
from core.scenario import parse_scenario, parse_tuning
from core.state import GameState, Scenario, RULES_VERSION, SCHEMA_VERSION, state_digest, to_primitive
from utils.pp_errors import InvalidActionError, PPError, ReplayIntegrityError
from utils.pp_helpers import canonical_json_bytes, decode_json

MAX_REPLAY_BYTES = 16 << 20


def _scenario_document(s: Scenario) -> dict[str, Any]:
    value = to_primitive(s)
    value.pop("tuning")
    for r in value["relays"]:
        for key in ("repair_due", "audit_until", "quarantine_until"):
            if r.pop(key) is not None:
                raise ReplayIntegrityError("Initial scenario contains runtime deadlines.")
    return value


def _reconstruct(state: GameState):
    """Yield real planning/review frames and verify the complete final state."""
    current = new_game(state.scenario)
    for record in state.history:
        if current.phase == "review":
            current = begin_round(current)
        before = current
        current = step(before, tuple(item.action for item in record.actions))
        yield before, current
    if state.phase == "planning" and current.phase == "review":
        current = begin_round(current)
    if current != state:
        raise ReplayIntegrityError("Checkpoint does not match reconstructed history.")


def build_replay(state: GameState) -> bytes:
    """Re-execute committed history and encode a verified checkpoint."""
    records = []
    for before, current in _reconstruct(state):
        record = current.history[-1]
        records.append({
            "round": record.round,
            "actions": [to_primitive(a.action) for a in record.actions],
            "digest": state_digest(current),
        })
    raw = canonical_json_bytes({
        "schema_version": SCHEMA_VERSION, "rules_version": RULES_VERSION,
        "tuning": to_primitive(state.scenario.tuning), "scenario": _scenario_document(state.scenario),
        "rounds": records, "phase": state.phase, "digest": state_digest(state),
    })
    if len(raw) > MAX_REPLAY_BYTES:
        raise ReplayIntegrityError("Replay exceeds its size limit.")
    return raw


def restore_replay(raw: bytes) -> GameState:
    """Validate all recorded round digests before returning any restored state."""
    if type(raw) is not bytes or not 0 < len(raw) <= MAX_REPLAY_BYTES:
        raise ReplayIntegrityError("Replay is empty or outside its size limit.")
    try:
        doc = decode_json(raw)
        if type(doc) is dict and doc.get("rules_version") == "pp-core-1":
            raise ReplayIntegrityError("Replay made with pp-core-1; use the matching legacy engine.")
        if (type(doc) is not dict or set(doc) != {
            "schema_version", "rules_version", "tuning", "scenario", "rounds", "phase", "digest"
        } or type(doc["schema_version"]) is not int or doc["schema_version"] != SCHEMA_VERSION
            or doc["rules_version"] != RULES_VERSION or doc["phase"] not in ("planning", "review", "terminal")
            or type(doc["rounds"]) is not list):
            raise ReplayIntegrityError("Unsupported replay contract.")
        # Canonical encoding also rejects unsupported value domains and nesting.
        canonical_json_bytes(doc)
        s = parse_scenario(doc["scenario"], parse_tuning(doc["tuning"]))
        if len(doc["rounds"]) > s.rounds:
            raise ReplayIntegrityError("Replay contains too many rounds.")
        current = new_game(s)
        for expected_round, record in enumerate(doc["rounds"], 1):
            if (type(record) is not dict or set(record) != {"round", "actions", "digest"}
                    or type(record["round"]) is not int or record["round"] != expected_round
                    or type(record["actions"]) is not list):
                raise ReplayIntegrityError("Invalid replay round record.")
            if current.phase == "review":
                current = begin_round(current)
            current = step(current, record["actions"])
            if state_digest(current) != record["digest"]:
                raise ReplayIntegrityError("Replay round digest mismatch.")
        if doc["phase"] == "planning" and current.phase == "review":
            current = begin_round(current)
        if current.phase != doc["phase"] or state_digest(current) != doc["digest"]:
            raise ReplayIntegrityError("Replay checkpoint digest or phase mismatch.")
        return current
    except ReplayIntegrityError:
        raise
    except (PPError, ValueError, TypeError, RecursionError, KeyError) as exc:
        raise ReplayIntegrityError("Replay could not be verified.") from exc


def build_debrief(state: GameState, *, start_round: int = 1, limit: int | None = None) -> dict[str, Any]:
    """Authorized terminal review of actual and observable historical states.

    Reconstruct actual frames from the recorded actions instead of inventing
    hidden history. The caller must enforce terminal disclosure permissions.
    """
    summary = terminal_debrief(state)
    if type(start_round) is not int or not 1 <= start_round <= state.last_completed + 1:
        raise InvalidActionError("Debrief start round is outside the completed mission.")
    if limit is not None and (type(limit) is not int or limit < 1):
        raise InvalidActionError("Debrief page limit must be positive.")
    stop = state.last_completed + 1 if limit is None else min(state.last_completed + 1, start_round + limit)
    frames = []
    for before, after in _reconstruct(state):
        if not start_round <= after.round < stop:
            continue
        frames.append({
            "round": after.round,
            "planning_observation": to_primitive(observe(before)),
            "true_planning_relays": to_primitive(before.relays),
            "resolved_actions": to_primitive(after.history[-1].actions),
            "resolved_events": to_primitive(after.history[-1].events),
            "true_resolved_relays": to_primitive(after.relays),
            "true_stability": after.history[-1].stability,
            "resolved_observation": to_primitive(observe(after)),
        })
    return {"summary": summary, "scenario_id": state.scenario.id, "frames": frames,
            "total_frames": state.last_completed, "start_round": start_round,
            "next_round": stop if stop <= state.last_completed else None}
