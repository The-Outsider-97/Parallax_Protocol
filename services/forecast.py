"""Bounded deterministic forecasting using ONLY the public Observation.

Hypotheses satisfy current local readings, assigned meter, delivered meter
and hysteresis; history is not exhaustively reconciled in v1. A selected
hypothesis range is not a proof of global bounds or a probability interval.
No unseen future events are invented or obtained from the real scenario.
"""
from __future__ import annotations

from dataclasses import dataclass
from hashlib import sha256
from itertools import islice, product

from core.actions import LockedBatch, validate_batch
from core.economy import reserve_income
from core.network import complete_repairs, delivered_service
from core.observation import Observation, RelayView, ghost_load_distortion, observation_digest, readings
from core.rules import RoundDynamics, RoundInput, resolve_dynamics
from core.state import Relay, Tuning, ZERO
from utils.pp_errors import InvalidActionError, MatchStateError, StateInvariantError


@dataclass(frozen=True)
class Hypotheses:
    states: tuple[tuple[Relay, ...], ...]
    examined: int
    exhaustive: bool


@dataclass(frozen=True)
class ForecastPoint:
    round: int
    samples: int
    stability_range: tuple[int, int]
    offline_range: tuple[int, int]
    delivered_range: tuple[int, int]
    demand: int
    terminal_samples: int
    # Public predicted readings, in canonical relay order. Each item contains
    # relay ID, min/max reported strain, min/max reported load.
    readings: tuple[tuple[str, int, int, int, int], ...]
    collapse_samples: int
    victory_samples: int
    faction_trust_ranges: tuple[tuple[str, int, int], ...]


@dataclass(frozen=True)
class Forecast:
    hypothesis_count: int
    search_nodes: int
    exhaustive_current_snapshot: bool
    requested_horizon: int
    points: tuple[ForecastPoint, ...]
    assumptions: tuple[str, ...]


def _options(view: RelayView, t: Tuning, round_no: int) -> tuple[Relay, ...]:
    def make(strain, load, compromised):
        return Relay(view.id, view.capacity, strain, load, view.integrity, view.offline,
                     compromised, view.repair_due, view.audit_until, view.quarantine_until)
    if view.offline:
        return (make(100, 0, False),) if (view.strain, view.load) == (100, 0) else ()
    candidates = []
    drop = ghost_load_distortion(view.id, t)
    for compromised in (False, True):
        start = t.recovered_at + 1 if compromised else 0
        stop = t.offline_at if compromised else t.compromised_at
        strains = (view.strain,) if view.verified else range(start, stop)
        if view.verified or not compromised:
            loads = (view.load,)
        elif view.load == 0:
            loads = range(min(drop, view.capacity) + 1)
        else:
            loads = (view.load + drop,)
        for strain in strains:
            if not start <= strain < stop:
                continue
            for load in loads:
                if not 0 <= load <= view.capacity:
                    continue
                relay = make(strain, load, compromised)
                reading = readings((relay,), t, round_no)[0]
                if (reading.strain, reading.load, reading.verified) == (view.strain, view.load, view.verified):
                    candidates.append(relay)
    candidates.sort(key=lambda r: (r.strain, r.load, r.compromised))
    # Alternate lower and upper candidates for deterministic coverage of extremes.
    order = []
    lo, hi = 0, len(candidates) - 1
    while lo <= hi:
        order.append(candidates[lo])
        lo += 1
        if lo <= hi:
            order.append(candidates[hi])
            hi -= 1
    return tuple(order)


def build_hypotheses(observation: Observation, *, max_hypotheses: int = 64,
                     node_budget: int = 100000) -> Hypotheses:
    """Preserve exhaustive results; diversify truncated public hypotheses.

    The second pass is limited to the remaining search budget. Every sampled
    state satisfies the same meter constraints; no probability is implied.
    """
    searched = _search_hypotheses(observation, max_hypotheses=max_hypotheses,
                                 node_budget=node_budget)
    remaining = node_budget - searched.examined
    if searched.exhaustive or not searched.states or remaining <= 0:
        return searched
    t = observation.tuning
    groups = []
    for view in observation.relays:
        by_key: dict[tuple[bool, int], list[Relay]] = {}
        for relay in _options(view, t, observation.round):
            by_key.setdefault((relay.compromised, relay.load), []).append(relay)
        groups.append([by_key[k] for k in sorted(by_key)])
    patterns = []
    examined = searched.examined
    for combo in islice(product(*groups), remaining):
        examined += 1
        reps = tuple(g[0] for g in combo)
        if (sum(r.load for r in reps) == observation.assigned_meter
                and delivered_service(reps, t, observation.round) == observation.delivered):
            patterns.append(combo)
    if not patterns:
        return Hypotheses(searched.states, examined, False)
    token = observation_digest(observation)

    def pick(*parts, size: int) -> int:
        key = "|".join(map(str, (token, *parts))).encode()
        return int.from_bytes(sha256(key).digest()[:8], "big") % size

    offset = pick("offset", size=len(patterns))
    states: dict[tuple[Relay, ...], None] = {}
    for i in range(max_hypotheses):
        index = (offset + i * len(patterns) // max_hypotheses
                 if len(patterns) > max_hypotheses else offset + i)
        combo = patterns[index % len(patterns)]
        states[tuple(g[pick(i, j, size=len(g))] for j, g in enumerate(combo))] = None
    # Fill duplicate sample slots with already validated DFS results.
    for state in searched.states:
        if len(states) >= max_hypotheses:
            break
        states[state] = None
    return Hypotheses(tuple(states), examined, False)


def _search_hypotheses(observation: Observation, *, max_hypotheses: int = 64,
                     node_budget: int = 100000) -> Hypotheses:
    if observation.phase != "planning" or observation.outcome != "active":
        raise MatchStateError("Forecasting requires a planning observation.")
    if (type(max_hypotheses) is not int or not 1 <= max_hypotheses <= 1024
            or type(node_budget) is not int or not 1 <= node_budget <= 1000000):
        raise InvalidActionError("Forecast search budget outside supported limits.")
    t = observation.tuning
    options = tuple(_options(v, t, observation.round) for v in observation.relays)
    if not all(options):
        raise StateInvariantError("Observation contains inconsistent relay readings.")
    def service(r):
        return delivered_service((r,), t, observation.round)
    n = len(options)
    min_load, max_load, min_service, max_service = ([0] * (n + 1) for _ in range(4))
    for i in range(n - 1, -1, -1):
        choices = options[i]
        min_load[i] = min_load[i+1] + min(r.load for r in choices)
        max_load[i] = max_load[i+1] + max(r.load for r in choices)
        min_service[i] = min_service[i+1] + min(service(r) for r in choices)
        max_service[i] = max_service[i+1] + max(service(r) for r in choices)
    found = []
    examined = 0
    truncated = False
    def visit(i, load, delivered, path):
        nonlocal examined, truncated
        if not (load + min_load[i] <= observation.assigned_meter <= load + max_load[i]
                and delivered + min_service[i] <= observation.delivered <= delivered + max_service[i]):
            return
        if i == n:
            if len(found) == max_hypotheses:
                truncated = True
            else:
                found.append(tuple(path))
            return
        for relay in options[i]:
            if truncated:
                return
            if examined >= node_budget:
                truncated = True
                return
            examined += 1
            path.append(relay)
            visit(i+1, load + relay.load, delivered + service(relay), path)
            path.pop()
    visit(0, 0, 0, [])
    return Hypotheses(tuple(found), examined, not truncated)


def _extend(bounds: tuple[int, int], value: int) -> tuple[int, int]:
    return min(bounds[0], value), max(bounds[1], value)


def _accumulate(point: ForecastPoint | None, result: RoundDynamics,
                round_no: int, demand: int) -> ForecastPoint:
    """Retain only sufficient statistics, never complete projected trajectories."""
    terminal = int(result.outcome != "active")
    if point is None:
        return ForecastPoint(
            round_no, 1, (result.stability, result.stability),
            (result.offline, result.offline), (result.delivered, result.delivered),
            demand, terminal,
            tuple((r.id, r.strain, r.strain, r.load, r.load) for r in result.readings),
            int(result.outcome == "collapse"), int(result.outcome == "victory"),
            tuple((f.id, f.trust, f.trust) for f in result.factions),
        )
    reports = tuple(
        (rid, *_extend((lo_s, hi_s), r.strain), *_extend((lo_l, hi_l), r.load))
        for (rid, lo_s, hi_s, lo_l, hi_l), r in zip(point.readings, result.readings, strict=True)
    )
    return ForecastPoint(
        round_no, point.samples + 1,
        _extend(point.stability_range, result.stability),
        _extend(point.offline_range, result.offline),
        _extend(point.delivered_range, result.delivered),
        demand, point.terminal_samples + terminal, reports,
        point.collapse_samples + int(result.outcome == "collapse"),
        point.victory_samples + int(result.outcome == "victory"),
        tuple((fid, *_extend((lo, hi), f.trust))
              for (fid, lo, hi), f in zip(point.faction_trust_ranges, result.factions, strict=True)),
    )


def forecast(observation: Observation, actions=(), *, horizon: int = 5,
             max_hypotheses: int = 64, node_budget: int = 100000) -> Forecast:
    """Apply the proposed batch, then pass through the remaining horizon.

    No oracle state parameter exists. No unsupported probabilities or fake
    fallback projection are emitted when the search budget yields no samples.
    """
    return forecast_many(observation, (actions,), horizon=horizon,
                         max_hypotheses=max_hypotheses, node_budget=node_budget)[0]


def forecast_many(observation: Observation, candidates: tuple, *, horizon: int = 5,
                  max_hypotheses: int = 64, node_budget: int = 100000) -> tuple[Forecast, ...]:
    """Project up to 30 legal batches on one identical public hypothesis set.

    This shares search work within a single call, never across observations.
    A caller cannot inject hidden hypotheses or alter the authoritative kernel.
    """
    if type(horizon) is not int or not 1 <= horizon <= 20:
        raise InvalidActionError("Forecast horizon must be from 1 to 20 rounds.")
    if type(candidates) is not tuple or not 1 <= len(candidates) <= 30:
        raise InvalidActionError("Forecast candidate count must be from 1 to 30.")
    # Bound total projection work as well as the shared search.
    if type(max_hypotheses) is not int or len(candidates) * max_hypotheses * horizon > 655360:
        raise InvalidActionError("Forecast projection budget exceeded.")
    batches = tuple(validate_batch(observation, actions) for actions in candidates)
    hypotheses = build_hypotheses(observation, max_hypotheses=max_hypotheses, node_budget=node_budget)
    if not hypotheses.states:
        if hypotheses.exhaustive:
            raise StateInvariantError("No current-snapshot hypothesis is consistent with the meters.")
        raise InvalidActionError("Forecast search budget exhausted before finding a consistent hypothesis.")
    return tuple(_project(observation, batch, hypotheses, horizon) for batch in batches)


def _project(observation: Observation, batch: LockedBatch, hypotheses: Hypotheses,
             horizon: int) -> Forecast:
    s, t = observation, observation.tuning
    horizon_end = min(s.rounds, s.round + horizon - 1)
    results: dict[int, ForecastPoint] = {}
    for initial in hypotheses.states:
        relays, trunks, factions, resources, unserved = initial, s.trunks, s.factions, s.resources, s.unserved
        pending_reserve = None
        for round_no in range(s.round, horizon_end + 1):
            if round_no != s.round:
                relays, unserved = complete_repairs(relays, t, round_no, unserved)
                if pending_reserve == round_no:
                    resources = reserve_income(resources, t)
            snapshot = RoundInput(round_no, s.rounds, s.collapse_offline, s.demand_schedule[round_no-1],
                                  t, relays, trunks, factions, resources, unserved, s.events)
            d = resolve_dynamics(snapshot, batch.actions if round_no == s.round else (),
                                 batch.cost if round_no == s.round else ZERO)
            results[round_no] = _accumulate(
                results.get(round_no), d, round_no, s.demand_schedule[round_no - 1]
            )
            if d.outcome != "active":
                break
            relays, trunks, factions, resources, unserved = d.relays, d.trunks, d.factions, d.resources, d.unserved
            pending_reserve = d.reserve_due
    points = tuple(results[r] for r in sorted(results))
    return Forecast(len(hypotheses.states), hypotheses.examined, hypotheses.exhaustive, horizon,
                    points, (
                        "Selected hypotheses match current relay readings and public meters, not necessarily every historical reading.",
                        "Only already disclosed events are simulated; undisclosed future events are unknown.",
                        "The proposed batch is applied once; subsequent projected rounds pass.",
                        "Ranges describe the evaluated hypotheses; they are not probabilities or guaranteed global bounds.",
                        "Terminated trajectories are not extrapolated into later rounds.",
                    ))
