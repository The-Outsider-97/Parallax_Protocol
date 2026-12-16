"""Immutable authoritative state, public record primitives and invariant checks.

Only trusted engine code should hold GameState. Controllers receive Observation
from core.observation instead. Dataclass instances are immutable, including
nested collections; no shared mutable YAML dictionary enters a live match.
"""
from __future__ import annotations

from dataclasses import dataclass, fields, is_dataclass
from typing import Any

from utils.pp_errors import StateInvariantError
from utils.pp_helpers import MAX_SAFE_INTEGER, canonical_sha256, round_half_up

RULES_VERSION = "pp-core-1"
SCHEMA_VERSION = 1
RESOURCE_NAMES = ("energy", "bandwidth", "credits")
FACTION_IDS = ("helios", "meridian", "verdant")


@dataclass(frozen=True)
class Resources:
    energy: int
    bandwidth: int
    credits: int

    def add(self, other: Resources) -> Resources:
        return Resources(*(getattr(self, k) + getattr(other, k) for k in RESOURCE_NAMES))

    def subtract(self, other: Resources) -> Resources:
        return Resources(*(getattr(self, k) - getattr(other, k) for k in RESOURCE_NAMES))

    def covers(self, other: Resources) -> bool:
        return all(getattr(self, k) >= getattr(other, k) for k in RESOURCE_NAMES)

    def capped(self, caps: Resources) -> Resources:
        return Resources(*(min(getattr(self, k), getattr(caps, k)) for k in RESOURCE_NAMES))

    def weighted(self, weights: Resources) -> int:
        return sum(getattr(self, k) * getattr(weights, k) for k in RESOURCE_NAMES)


ZERO = Resources(0, 0, 0)


@dataclass(frozen=True)
class Tuning:
    base_start: int
    base_ramp_every: int
    pressure_gain: int
    load_divisor: int
    compromised_growth: int
    damage_divisor: int
    damage_cap: int
    degrading_at: int
    compromised_at: int
    recovered_at: int
    offline_at: int
    quantize: int
    ghost_cap: int
    ghost_load_drop: int
    min_source_load: int
    route_min_integrity: int
    reset_min_integrity: int
    stabilize_energy: int
    stabilize_strain: int
    stabilize_wear: int
    calibrated_strain: int
    reset_energy: int
    reset_strain: int
    reset_wear: int
    reset_splash: int
    overhaul_energy: int
    overhaul_credits: int
    overhaul_integrity: int
    overhaul_edge: int
    overhaul_strain: int
    repair_energy: int
    repair_delay: int
    repair_strain: int
    repair_integrity: int
    repair_load: int
    reroute_bandwidth: int
    reroute_load: int
    shed_load: int
    shed_trust: int
    quarantine_bandwidth: int
    quarantine_rounds: int
    quarantine_service: int
    audit_bandwidth: int
    audit_rounds: int
    negotiate_credits: int
    negotiate_high_pct: int
    negotiate_low_pct: int
    briefing_bonus: int
    reserve_energy: int
    reserve_trust: int
    reset_helios_trust: int
    helios_offline_penalty: int
    helios_stable_bonus: int
    verdant_shortfall_rate: int
    verdant_shortfall_cap: int
    meridian_discrepancy_penalty: int
    meridian_verified_bonus: int
    slot_trust_threshold: int
    hostile_trust: int
    victory_stability: int
    streak_stability: int
    streak_rounds: int
    income: Resources
    caps: Resources
    cost_weights: Resources


@dataclass(frozen=True)
class Relay:
    id: str
    capacity: int
    strain: int
    load: int
    integrity: int
    offline: bool
    compromised: bool
    repair_due: int | None = None
    audit_until: int | None = None
    quarantine_until: int | None = None


@dataclass(frozen=True)
class Trunk:
    a: str
    b: str
    integrity: int

    @property
    def key(self) -> tuple[str, str]:
        return self.a, self.b


@dataclass(frozen=True)
class Faction:
    id: str
    trust: int
    leverage_threshold: int
    leverage: Resources


@dataclass(frozen=True)
class Event:
    id: str
    round: int
    reveal_round: int
    reveal_phase: str
    kind: str
    target: str | None
    destination: str | None
    amount: int
    text: str


@dataclass(frozen=True)
class Scenario:
    id: str
    title: str
    tuning: Tuning
    rounds: int
    relays: tuple[Relay, ...]
    trunks: tuple[Trunk, ...]
    factions: tuple[Faction, ...]
    events: tuple[Event, ...]
    demand: tuple[int, ...]
    resources: Resources
    initial_unserved: int
    base_slots: int
    max_slots: int
    collapse_offline: int

    @property
    def initial_workload(self) -> int:
        return sum(r.load for r in self.relays) + self.initial_unserved


@dataclass(frozen=True)
class Action:
    kind: str
    target: str | None = None
    destination: str | None = None

    @property
    def key(self) -> tuple[str, str, str]:
        return self.kind, self.target or "", self.destination or ""


@dataclass(frozen=True)
class ActionResult:
    action: Action
    status: str
    amount: int | None = None


@dataclass(frozen=True)
class EventResult:
    id: str
    amount: int


@dataclass(frozen=True)
class Reading:
    id: str
    strain: int
    load: int
    verified: bool


@dataclass(frozen=True)
class StartEffects:
    reserve_credited: int
    recovered: tuple[tuple[str, int], ...]


NO_START_EFFECTS = StartEffects(0, ())


@dataclass(frozen=True)
class RoundRecord:
    round: int
    start_effects: StartEffects
    actions: tuple[ActionResult, ...]
    events: tuple[EventResult, ...]
    cost: Resources
    income: Resources
    delivered: int
    demand: int
    stability: int  # PRIVATE until authorized terminal review
    offline: int
    readings: tuple[Reading, ...]
    discrepancy: int
    resources: Resources
    faction_trust: tuple[tuple[str, int], ...]


@dataclass(frozen=True)
class GameState:
    scenario: Scenario
    round: int
    last_completed: int
    phase: str  # planning, review, terminal
    outcome: str  # active, victory, complete, collapse
    relays: tuple[Relay, ...]
    trunks: tuple[Trunk, ...]
    factions: tuple[Faction, ...]
    resources: Resources
    unserved: int
    shed: int
    added: int
    withdrawn: int
    reserve_due: int | None
    start_effects: StartEffects
    gross_spent: Resources
    streak: int
    longest_streak: int
    ever_offline: bool
    ever_shortfall: bool
    cumulative_service: int
    history: tuple[RoundRecord, ...]


def to_primitive(value: Any) -> Any:
    """Convert frozen internal contracts to canonical JSON-domain data.

    This is NOT a public serializer. Never use on GameState for a client.
    """
    if is_dataclass(value) and not isinstance(value, type):
        return {field.name: to_primitive(getattr(value, field.name)) for field in fields(value)}
    if isinstance(value, tuple):
        return [to_primitive(item) for item in value]
    if type(value) in (str, int, bool) or value is None:
        return value
    raise StateInvariantError("Unsupported internal canonical value.")


def state_digest(state: GameState) -> str:
    """Trusted replay digest; never a planning observation token."""
    return canonical_sha256({"rules": RULES_VERSION, "schema": SCHEMA_VERSION,
                             "state": to_primitive(state)})


def scenario_digest(scenario: Scenario) -> str:
    return canonical_sha256({"rules": RULES_VERSION, "schema": SCHEMA_VERSION,
                             "scenario": to_primitive(scenario)})


def stability_total(relays: tuple[Relay, ...]) -> int:
    """Exact stability numerator for comparisons within a frozen scenario."""
    return sum(100 - (100 if r.offline else r.strain) for r in relays)


def true_stability(relays: tuple[Relay, ...]) -> int:
    return round_half_up(stability_total(relays), len(relays))


def average_trust(factions: tuple[Faction, ...]) -> int:
    return round_half_up(sum(f.trust for f in factions), len(factions))


def _require(condition: bool, message: str) -> None:
    if not condition:
        raise StateInvariantError(message)


def _integer(value: int, low: int = 0, high: int = MAX_SAFE_INTEGER) -> bool:
    return type(value) is int and low <= value <= high


def assert_invariants(state: GameState) -> None:
    """Check authoritative boundaries; never return partial state after failure."""
    s, t = state.scenario, state.scenario.tuning
    _require(state.phase in ("planning", "review", "terminal"), "Invalid phase.")
    _require(state.outcome in ("active", "victory", "complete", "collapse"), "Invalid outcome.")
    _require((state.phase == "terminal") == (state.outcome != "active"), "Terminal outcome mismatch.")
    _require(_integer(state.last_completed, 0, s.rounds) and _integer(state.round, 0, s.rounds),
             "Round index outside mission.")
    _require(state.round == state.last_completed + int(state.phase == "planning"), "Round lifecycle mismatch.")
    _require(state.phase == "terminal" or state.last_completed < s.rounds, "Active mission beyond deadline.")
    _require(tuple(r.id for r in state.relays) == tuple(r.id for r in s.relays), "Relay identity changed.")
    _require(tuple(e.key for e in state.trunks) == tuple(e.key for e in s.trunks), "Trunk identity changed.")
    _require(tuple(f.id for f in state.factions) == FACTION_IDS, "Faction identity changed.")
    for r, original in zip(state.relays, s.relays):
        _require(r.capacity == original.capacity and _integer(r.capacity, 1, 1000), "Capacity changed.")
        _require(_integer(r.strain, 0, 100) and _integer(r.integrity, 0, 100)
                 and _integer(r.load, 0, r.capacity), "Relay outside bounds.")
        _require(type(r.offline) is bool and type(r.compromised) is bool, "Invalid relay flags.")
        _require(not r.offline or (r.load == 0 and r.strain == 100 and not r.compromised),
                 "Offline relay invariant failed.")
        _require(r.offline or r.strain < t.offline_at, "Online relay exceeds offline threshold.")
        _require(r.offline or ((not r.compromised or r.strain > t.recovered_at)
                 and (r.compromised or r.strain < t.compromised_at)), "Hysteresis invariant failed.")
        _require(r.repair_due is None or (r.offline and _integer(r.repair_due, state.round + 1)),
                 "Invalid pending recovery.")
        for deadline in (r.audit_until, r.quarantine_until):
            _require(deadline is None or _integer(deadline, state.round), "Expired timed effect retained.")
    for e in state.trunks:
        _require(_integer(e.integrity, 0, 100), "Trunk outside bounds.")
    for f, original in zip(state.factions, s.factions):
        _require(_integer(f.trust, 0, 100) and f.leverage == original.leverage
                 and f.leverage_threshold == original.leverage_threshold, "Faction invariant failed.")
    for name in RESOURCE_NAMES:
        _require(_integer(getattr(state.resources, name), 0, getattr(t.caps, name))
                 and _integer(getattr(state.gross_spent, name)), "Resource invariant failed.")
    _require(all(_integer(v) for v in (state.unserved, state.shed, state.added, state.withdrawn,
                                       state.cumulative_service)), "Invalid workload ledger.")
    _require(sum(r.load for r in state.relays) + state.unserved + state.shed ==
             s.initial_workload + state.added - state.withdrawn, "Workload conservation failed.")
    _require(state.reserve_due is None or state.reserve_due == state.round + 1,
             "Invalid reserve deadline.")
    _require(len(state.history) == state.last_completed and
             all(record.round == i for i, record in enumerate(state.history, 1)), "History discontinuity.")
    _require(_integer(state.streak, 0, state.longest_streak)
             and _integer(state.longest_streak, 0, state.last_completed), "Invalid objective streak.")
    _require(type(state.ever_offline) is bool and type(state.ever_shortfall) is bool, "Invalid objective flags.")
    _require(state.cumulative_service == sum(min(h.delivered, h.demand) for h in state.history),
             "Cumulative service mismatch.")
    totals = ZERO
    balance = s.resources
    run = longest = 0
    for h in state.history:
        totals = totals.add(h.cost)
        opening = balance.add(Resources(h.start_effects.reserve_credited, 0, 0))
        _require(t.caps.covers(opening) and opening.covers(h.cost), "Historical spending was not funded.")
        _require(all(_integer(getattr(h.income, name)) and _integer(getattr(h.cost, name))
                     for name in RESOURCE_NAMES), "Invalid historical resource changes.")
        balance = opening.subtract(h.cost).add(h.income)
        _require(balance == h.resources and t.caps.covers(balance), "Historical resource ledger mismatch.")
        _require(h.demand == s.demand[h.round - 1] and _integer(h.delivered, 0)
                 and _integer(h.stability, 0, 100) and _integer(h.offline, 0, len(state.relays)),
                 "Historical round metrics invalid.")
        run = run + 1 if h.stability >= t.streak_stability else 0
        longest = max(longest, run)
    if state.phase == "planning":
        balance = balance.add(Resources(state.start_effects.reserve_credited, 0, 0))
    elif state.history:
        _require(state.start_effects == state.history[-1].start_effects, "Start-effect history mismatch.")
    _require(balance == state.resources and totals == state.gross_spent, "Resource ledger mismatch.")
    _require(state.streak == run and state.longest_streak == longest, "Objective streak mismatch.")
    _require(state.ever_offline == (any(r.offline for r in s.relays) or any(h.offline for h in state.history))
             and state.ever_shortfall == any(h.delivered < h.demand for h in state.history),
             "Objective history mismatch.")
    _require(_integer(state.start_effects.reserve_credited, 0, t.reserve_energy)
             and all(rid in {r.id for r in state.relays} and _integer(amount, 0, t.repair_load)
                     for rid, amount in state.start_effects.recovered), "Invalid start effects.")
    expected_events = tuple(sorted(e.id for e in s.events if e.round <= state.last_completed))
    actual_events = tuple(sorted(e.id for h in state.history for e in h.events))
    _require(actual_events == expected_events, "Event execution mismatch.")
