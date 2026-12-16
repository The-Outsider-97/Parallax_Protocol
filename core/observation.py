"""Explicit allowlisted public observation contract, not a redacted GameState."""
from __future__ import annotations

from dataclasses import dataclass
from hashlib import sha256

from utils.pp_helpers import canonical_sha256, round_half_up

from .economy import action_slots, leverage_income
from .network import delivered_service
from .state import (
    ActionResult, Event, EventResult, Faction, GameState, Reading, Resources,
    RULES_VERSION, SCHEMA_VERSION, StartEffects, Tuning, Trunk, to_primitive,
)


@dataclass(frozen=True)
class RelayView:
    id: str
    capacity: int
    strain: int
    load: int
    integrity: int
    offline: bool
    verified: bool
    status: str  # observable label only
    repair_due: int | None
    audit_until: int | None
    quarantine_until: int | None


@dataclass(frozen=True)
class Review:
    round: int
    start_effects: StartEffects
    actions: tuple[ActionResult, ...]
    events: tuple[EventResult, ...]
    cost: Resources
    income: Resources
    delivered: int
    demand: int
    offline: int
    readings: tuple[Reading, ...]
    discrepancy: int
    resources: Resources
    faction_trust: tuple[tuple[str, int], ...]


@dataclass(frozen=True)
class Observation:
    rules_version: str
    schema_version: int
    scenario_id: str
    title: str
    round: int
    last_completed: int
    rounds: int
    phase: str
    outcome: str
    tuning: Tuning  # all tuning fields are intentionally public
    demand_schedule: tuple[int, ...]
    collapse_offline: int
    base_slots: int
    max_slots: int
    relays: tuple[RelayView, ...]
    trunks: tuple[Trunk, ...]  # trunk integrity is public
    factions: tuple[Faction, ...]  # all faction conditions in v1 are public
    resources: Resources
    slots: int
    leverage: Resources
    assigned_meter: int
    delivered: int
    demand: int
    unserved: int
    shed: int
    discrepancy: int
    estimated_stability: int
    reserve_due: int | None
    start_effects: StartEffects
    events: tuple[Event, ...]  # disclosed only; never full private schedule
    history: tuple[Review, ...]


def ghost_load_distortion(relay_id: str, tuning: Tuning) -> int:
    """Public deterministic per-relay distortion, independent of hidden state.

    The configured drop is a nominal value. Nonzero distortion varies by one
    unit either side, bounded to 1..20; zero disables load distortion.
    The versioned hash domain fixes the mapping across runtimes and replays.
    This reduces count identifiability, not all information about compromise.
    """
    nominal = tuning.ghost_load_drop
    if nominal == 0:
        return 0
    digest = sha256(("pp-core-2/telemetry/" + relay_id).encode("utf-8")).digest()
    offset = int.from_bytes(digest[:8], "big") % 3 - 1
    return max(1, min(20, nominal + offset))


def readings(relays, tuning: Tuning, round_no: int) -> tuple[Reading, ...]:
    values = []
    for r in relays:
        verified = r.audit_until is not None and r.audit_until >= round_no
        if r.offline:
            strain, load = 100, 0
        elif verified:
            strain, load = r.strain, r.load
        else:
            strain = round_half_up(r.strain, tuning.quantize) * tuning.quantize
            load = r.load
            if r.compromised:
                strain = min(strain, tuning.ghost_cap)
                load = max(0, load - ghost_load_distortion(r.id, tuning))
        values.append(Reading(r.id, strain, load, verified))
    return tuple(values)


def estimated_stability(values: tuple[Reading, ...]) -> int:
    return round_half_up(sum(100 - r.strain for r in values), len(values))


def discrepancy(relays, values: tuple[Reading, ...]) -> int:
    return sum(r.load for r in relays) - sum(v.load for v in values)


def disclosed_events(state: GameState) -> tuple[Event, ...]:
    return tuple(e for e in state.scenario.events if (
        e.reveal_phase == "pre_commit" and e.reveal_round <= state.round
    ) or (
        e.reveal_phase == "post_commit" and e.reveal_round <= state.last_completed
    ))


def observe(state: GameState) -> Observation:
    s, t = state.scenario, state.scenario.tuning
    visible = readings(state.relays, t, state.round)
    views = tuple(RelayView(
        r.id, r.capacity, v.strain, v.load, r.integrity, r.offline, v.verified,
        "offline" if r.offline else "degrading" if v.strain >= t.degrading_at else "stable",
        r.repair_due, r.audit_until, r.quarantine_until,
    ) for r, v in zip(state.relays, visible))
    history = tuple(Review(h.round, h.start_effects, h.actions, h.events, h.cost, h.income,
                           h.delivered, h.demand, h.offline, h.readings, h.discrepancy,
                           h.resources, h.faction_trust) for h in state.history)
    return Observation(
        RULES_VERSION, SCHEMA_VERSION, s.id, s.title, state.round, state.last_completed,
        s.rounds, state.phase, state.outcome, t, s.demand, s.collapse_offline,
        s.base_slots, s.max_slots, views, state.trunks, state.factions,
        state.resources, action_slots(s, state.factions) if state.phase == "planning" else 0,
        leverage_income(state.factions), sum(r.load for r in state.relays),
        delivered_service(state.relays, t, state.round), s.demand[max(0, state.round - 1)],
        state.unserved, state.shed, discrepancy(state.relays, visible),
        estimated_stability(visible), state.reserve_due, state.start_effects, disclosed_events(state), history,
    )


def observation_digest(observation: Observation) -> str:
    """Public version token; depends exclusively on disclosed data."""
    return canonical_sha256(to_primitive(observation))
