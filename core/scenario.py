"""Strict scenario and tuning loading through the canonical SLAI YAML facade.

No default gameplay settings are manufactured in Python. Configuration is
validated once, converted into immutable domain records and frozen per match.
"""
from __future__ import annotations

import re
from dataclasses import fields
from pathlib import Path
from typing import Any, Mapping

from utils.config_loader import load_global_config
from utils.pp_errors import ConfigurationError, ScenarioValidationError
from utils.pp_helpers import canonical_edge, is_utf8_text

from .state import (
    FACTION_IDS, RESOURCE_NAMES, RULES_VERSION, SCHEMA_VERSION,
    Event, Faction, Relay, Resources, Scenario, Trunk, Tuning,
)

_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,63}\Z")
_MAX_ROUNDS = 200
_MAX_RELAYS = 64
_MAX_EVENTS = 2000


def _check(condition: bool, message: str) -> None:
    if not condition:
        raise ScenarioValidationError(message)


def _mapping(value: Any, keys: set[str], label: str) -> Mapping[str, Any]:
    _check(isinstance(value, Mapping) and set(value) == keys, f"Invalid {label} fields.")
    return value


def _number(value: Any, low: int, high: int, label: str) -> int:
    _check(type(value) is int and low <= value <= high, f"Invalid {label}.")
    return value


def _id(value: Any, label: str) -> str:
    _check(type(value) is str and _ID.fullmatch(value) is not None, f"Invalid {label}.")
    return value


def _text(value: Any, label: str, limit: int = 500) -> str:
    _check(is_utf8_text(value) and 0 < len(value) <= limit and value.strip() == value,
           f"Invalid {label}.")
    return value


def _items(value: Any, label: str, low: int, high: int) -> list:
    _check(type(value) is list and low <= len(value) <= high, f"Invalid {label} collection.")
    return value


def _resources(value: Any, label: str) -> Resources:
    m = _mapping(value, set(RESOURCE_NAMES), label)
    return Resources(*(_number(m[k], 0, 100000, label) for k in RESOURCE_NAMES))


def parse_tuning(raw: Any) -> Tuning:
    """Strict versioned tuning. Validate divisors, thresholds and related fields."""
    m = _mapping(raw, {f.name for f in fields(Tuning)}, "tuning")
    values = {}
    resource_fields = {"income", "caps", "cost_weights"}
    for k, v in m.items():
        values[k] = _resources(v, k) if k in resource_fields else _number(v, 0, 1000, k)
    t = Tuning(**values)
    for k in ("base_ramp_every", "load_divisor", "damage_divisor", "quantize",
              "repair_delay", "quarantine_rounds", "audit_rounds", "streak_rounds"):
        _check(getattr(t, k) > 0, f"{k} must be positive.")
    _check(0 <= t.degrading_at <= t.recovered_at < t.compromised_at < t.offline_at <= 100,
           "Invalid hysteresis thresholds.")
    _check(t.repair_strain < t.compromised_at and t.repair_integrity <= 100,
           "Recovery must restore an online, uncompromised relay.")
    _check(t.quantize <= 100 and 100 % t.quantize == 0 and t.ghost_cap <= 100
           and t.ghost_cap % t.quantize == 0, "Invalid telemetry quantization.")
    for k in ("pressure_gain", "damage_cap", "route_min_integrity", "reset_min_integrity",
              "negotiate_high_pct", "negotiate_low_pct", "slot_trust_threshold",
              "hostile_trust", "victory_stability", "streak_stability",
              "stabilize_strain", "stabilize_wear", "calibrated_strain", "reset_strain",
              "reset_wear", "reset_splash", "overhaul_integrity", "overhaul_edge",
              "overhaul_strain"):
        _number(getattr(t, k), 0, 100, k)
    _check(0 <= t.ghost_load_drop <= 20, "Nominal telemetry load distortion exceeds supported bound.")
    _check(t.route_min_integrity > 0 and t.reset_min_integrity > 0
           and t.repair_delay >= 1 and t.negotiate_high_pct >= t.negotiate_low_pct
           and t.calibrated_strain >= t.stabilize_strain, "Invalid operation tuning.")
    for k in RESOURCE_NAMES:
        _check(getattr(t.caps, k) > 0 and getattr(t.cost_weights, k) > 0,
               "Resource caps and efficiency weights must be positive.")
    for name, cost in (("energy", t.stabilize_energy), ("energy", t.reset_energy),
                       ("energy", t.overhaul_energy), ("energy", t.repair_energy),
                       ("credits", t.overhaul_credits), ("credits", t.negotiate_credits),
                       ("bandwidth", t.reroute_bandwidth), ("bandwidth", t.quarantine_bandwidth),
                       ("bandwidth", t.audit_bandwidth)):
        _check(0 < cost <= getattr(t.caps, name), "Operation cost outside resource cap.")
    _check(t.reroute_load > 0 and t.shed_load > 0 and t.reserve_energy > 0,
           "Load operations and reserve must have a positive effect.")
    return t


def parse_scenario(raw: Any, tuning: Tuning) -> Scenario:
    keys = {"id", "title", "qualification_profile", "rounds", "relays", "trunks", "factions", "events", "demand",
            "resources", "initial_unserved", "base_slots", "max_slots", "collapse_offline"}
    m = _mapping(raw, keys, "scenario")
    profile = m["qualification_profile"]
    _check(type(profile) is str and profile in ("tutorial", "advanced"), "Invalid qualification profile.")
    rounds = _number(m["rounds"], 1, _MAX_ROUNDS, "rounds")
    relays = []
    for value in _items(m["relays"], "relays", 2, _MAX_RELAYS):
        r = _mapping(value, {"id", "capacity", "strain", "load", "integrity", "offline", "compromised"}, "relay")
        capacity = _number(r["capacity"], 1, 1000, "capacity")
        strain = _number(r["strain"], 0, 100, "strain")
        load = _number(r["load"], 0, capacity, "load")
        offline, compromised = r["offline"], r["compromised"]
        _check(type(offline) is bool and type(compromised) is bool, "Invalid initial relay flags.")
        _check((offline and strain == 100 and load == 0 and not compromised) or
               (not offline and strain < tuning.offline_at and
                (strain > tuning.recovered_at if compromised else strain < tuning.compromised_at)),
               "Initial relay violates hysteresis or offline rules.")
        relays.append(Relay(_id(r["id"], "relay ID"), capacity, strain, load,
                            _number(r["integrity"], 0, 100, "relay integrity"), offline, compromised))
    relays.sort(key=lambda r: r.id)
    ids = {r.id for r in relays}
    _check(len(ids) == len(relays), "Duplicate relay ID.")
    trunks = []
    for value in _items(m["trunks"], "trunks", 1, len(relays) * (len(relays) - 1) // 2):
        e = _mapping(value, {"a", "b", "integrity"}, "trunk")
        a, b = _id(e["a"], "endpoint"), _id(e["b"], "endpoint")
        _check(a != b and a in ids and b in ids, "Invalid trunk endpoints.")
        a, b = canonical_edge(a, b)
        trunks.append(Trunk(a, b, _number(e["integrity"], 0, 100, "trunk integrity")))
    trunks.sort(key=lambda e: e.key)
    edge_keys = {e.key for e in trunks}
    _check(len(edge_keys) == len(trunks), "Duplicate undirected trunk.")
    # Connectivity of the physical topology, including repairable destroyed trunks.
    reached = {relays[0].id}
    while True:
        expanded = reached | {b for a, b in edge_keys if a in reached} | {a for a, b in edge_keys if b in reached}
        if expanded == reached:
            break
        reached = expanded
    _check(reached == ids, "Scenario topology must be connected.")
    factions = []
    for value in _items(m["factions"], "factions", len(FACTION_IDS), len(FACTION_IDS)):
        f = _mapping(value, {"id", "trust", "leverage_threshold", "leverage"}, "faction")
        threshold = _number(f["leverage_threshold"], tuning.hostile_trust + 1, 100, "leverage threshold")
        factions.append(Faction(_id(f["id"], "faction ID"), _number(f["trust"], 0, 100, "trust"),
                                threshold, _resources(f["leverage"], "leverage")))
    factions.sort(key=lambda f: f.id)
    _check(tuple(f.id for f in factions) == FACTION_IDS, "Exactly Helios, Meridian and Verdant are required.")
    events = []
    for value in _items(m["events"], "events", 0, _MAX_EVENTS):
        e = _mapping(value, {"id", "round", "reveal_round", "reveal_phase", "kind", "target",
                             "destination", "amount", "text"}, "event")
        due = _number(e["round"], 1, rounds, "event round")
        reveal = _number(e["reveal_round"], 1, due, "event disclosure round")
        phase = e["reveal_phase"]
        _check(phase in ("pre_commit", "post_commit") and (phase != "post_commit" or reveal == due),
               "Post-commit surprises must reveal on their execution round.")
        kind, target, destination = e["kind"], e["target"], e["destination"]
        amount = _number(e["amount"], -100000, 100000, "event amount")
        if kind == "strain":
            _check(type(target) is str and target in ids and destination is None and 0 < abs(amount) <= 100,
                   "Invalid strain event.")
        elif kind == "trunk":
            _check(type(target) is str and type(destination) is str and target != destination
                   and target in ids and destination in ids and canonical_edge(target, destination) in edge_keys
                   and 0 < abs(amount) <= 100, "Invalid trunk event.")
            target, destination = canonical_edge(target, destination)
        elif kind == "workload":
            _check(target is None and destination is None and amount != 0, "Invalid workload event.")
        else:
            raise ScenarioValidationError("Unknown event kind.")
        events.append(Event(_id(e["id"], "event ID"), due, reveal, phase, kind, target, destination,
                            amount, _text(e["text"], "event text")))
    _check(len({e.id for e in events}) == len(events), "Duplicate event ID.")
    events.sort(key=lambda e: (e.round, e.id))
    demand = tuple(_number(v, 0, sum(r.capacity for r in relays), "demand")
                   for v in _items(m["demand"], "demand", rounds, rounds))
    resources = _resources(m["resources"], "starting resources")
    _check(tuning.caps.covers(resources), "Starting resources exceed caps.")
    base = _number(m["base_slots"], 1, 12, "base slots")
    maximum = _number(m["max_slots"], base, 12, "max slots")
    collapse = _number(m["collapse_offline"], 1, len(relays), "collapse threshold")
    _check(sum(r.offline for r in relays) < collapse and
           any(f.trust > tuning.hostile_trust for f in factions), "Scenario begins collapsed.")
    return Scenario(_id(m["id"], "scenario ID"), _text(m["title"], "title"), profile, tuning, rounds,
                    tuple(relays), tuple(trunks), tuple(factions), tuple(events), demand, resources,
                    _number(m["initial_unserved"], 0, 100000, "initial unserved"), base, maximum, collapse)


def load_scenarios(config_path: str | Path | None = None, *, force_reload: bool = False) -> tuple[Scenario, ...]:
    """Load every scenario; reject invalid or duplicate definitions as a unit."""
    raw = load_global_config(config_path, force_reload=force_reload)
    try:
        root = _mapping({k: v for k, v in raw.items() if k != "__config_path__"},
                        {"schema_version", "rules_version", "tuning", "scenarios"}, "configuration")
        _check(type(root["schema_version"]) is int and root["schema_version"] == SCHEMA_VERSION
               and root["rules_version"] == RULES_VERSION, "Unsupported game configuration version.")
        tuning = parse_tuning(root["tuning"])
        scenarios = tuple(sorted((parse_scenario(v, tuning)
                                  for v in _items(root["scenarios"], "scenarios", 1, 1000)),
                                 key=lambda s: s.id))
        _check(len({s.id for s in scenarios}) == len(scenarios), "Duplicate scenario ID.")
        return scenarios
    except ScenarioValidationError as exc:
        raise ConfigurationError("Parallax configuration does not satisfy the versioned schema.") from exc


def load_scenario(scenario_id: str, config_path: str | Path | None = None,
                  *, force_reload: bool = False) -> Scenario:
    for s in load_scenarios(config_path, force_reload=force_reload):
        if s.id == scenario_id:
            return s
    raise ScenarioValidationError("Unknown scenario ID.")
