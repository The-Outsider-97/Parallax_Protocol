"""Versioned deterministic replay and resumable planning/review checkpoints.

Replay is private authoritative data: it includes the complete initial
scenario, hidden events and trusted digests. Authorization and durable atomic
storage belong to the host. SHA-256 detects inconsistency, not authenticity.
"""
from __future__ import annotations

from typing import Any

from core.rules import begin_round, new_game, step
from core.scenario import parse_scenario, parse_tuning
from core.state import GameState, Scenario, RULES_VERSION, SCHEMA_VERSION, state_digest, to_primitive
from utils.pp_errors import PPError, ReplayIntegrityError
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


def build_replay(state: GameState) -> bytes:
    """Re-execute committed history and encode a verified checkpoint."""
    current = new_game(state.scenario)
    records = []
    for record in state.history:
        if current.phase == "review":
            current = begin_round(current)
        actions = tuple(item.action for item in record.actions)
        current = step(current, actions)
        records.append({
            "round": record.round,
            "actions": [to_primitive(a) for a in actions],
            "digest": state_digest(current),
        })
    if state.phase == "planning" and current.phase == "review":
        current = begin_round(current)
    if current != state:
        raise ReplayIntegrityError("Checkpoint does not match reconstructed history.")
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
