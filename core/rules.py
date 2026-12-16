"""Authoritative deterministic game lifecycle and round resolution.

Public callers use observe(), legal_intents() and commit_batch(). Only trusted
host code may own GameState and call resolve_round(). Nothing here uses random
numbers, wall time, external inference, filesystem I/O or mutable global state.
"""
from __future__ import annotations

from dataclasses import replace
from collections import defaultdict
from typing import Any

from utils.pp_errors import MatchStateError, StateInvariantError
from utils.pp_helpers import canonical_edge, clamp_int, round_half_up
from .actions import LockedBatch, apply_batch, validate_batch, legal_intents
from .economy import regenerate, reserve_income
from .factions import update_factions
from .network import complete_repairs, delivered_service, propagate
from .observation import observe, readings, discrepancy, estimated_stability
from .state import (
    EventResult, GameState, RoundRecord, Scenario, ZERO, assert_invariants,
    average_trust, scenario_digest, state_digest, true_stability,
)


def new_game(scenario: Scenario) -> GameState:
    """Create and prepare round one of a validated immutable scenario."""
    state = GameState(
        scenario=scenario, round=0, last_completed=0, phase="review", outcome="active",
        relays=scenario.relays, trunks=scenario.trunks, factions=scenario.factions,
        resources=scenario.resources, unserved=scenario.initial_unserved,
        shed=0, added=0, withdrawn=0, reserve_due=None, gross_spent=ZERO,
        streak=0, longest_streak=0, ever_offline=any(r.offline for r in scenario.relays),
        ever_shortfall=False, cumulative_service=0, history=(),
    )
    assert_invariants(state)
    return begin_round(state)


def begin_round(state: GameState) -> GameState:
    """Prepare a planning snapshot exactly once; idempotent while planning."""
    assert_invariants(state)
    if state.phase == "terminal":
        raise MatchStateError("Mission has ended.")
    if state.phase == "planning":
        return state
    round_no = state.last_completed + 1
    t = state.scenario.tuning
    relays, unserved = complete_repairs(state.relays, t, round_no, state.unserved)
    resources = reserve_income(state.resources, t) if state.reserve_due == round_no else state.resources
    prepared = replace(state, round=round_no, phase="planning", relays=relays, unserved=unserved,
                       resources=resources, reserve_due=None)
    assert_invariants(prepared)
    return prepared


def commit_batch(state: GameState, actions: Any) -> LockedBatch:
    """Validate and bind an immutable batch to the public planning token."""
    assert_invariants(state)
    return validate_batch(observe(state), actions)


def _apply_events_before_actions(state: GameState):
    """Trunk events execute before interventions; workload events adjust pool.

    Trunk deltas for the same edge aggregate and clamp once. Workload arrivals
    are credited to the pool before withdrawals; competing withdrawals consume
    the available pool in stable event-ID order. They never remove assigned
    workload implicitly. A strain event is handled after action deltas.
    """
    due = tuple(e for e in state.scenario.events if e.round == state.round)
    edge_delta = defaultdict(int)
    event_results = {}
    added = withdrawn = 0
    unserved = state.unserved
    for e in due:
        if e.kind == "trunk":
            edge_delta[canonical_edge(e.target, e.destination)] += e.amount
            event_results[e.id] = EventResult(e.id, e.amount)  # requested delta; aggregate clipping below
        elif e.kind == "workload" and e.amount > 0:
            added += e.amount
            unserved += e.amount
            event_results[e.id] = EventResult(e.id, e.amount)
    for e in due:
        if e.kind == "workload" and e.amount < 0:
            taken = min(unserved, -e.amount)
            withdrawn += taken
            unserved -= taken
            event_results[e.id] = EventResult(e.id, -taken)
    trunks = tuple(replace(e, integrity=clamp_int(e.integrity + edge_delta[e.key], 0, 100))
                   for e in state.trunks)
    return due, trunks, unserved, added, withdrawn, event_results


def _outcome(state: GameState, stability: int, offline: int, factions, delivered: int, demand: int) -> str:
    t = state.scenario.tuning
    if stability <= 0 or offline >= state.scenario.collapse_offline or all(
        f.trust <= t.hostile_trust for f in factions
    ):
        return "collapse"
    if state.round < state.scenario.rounds:
        return "active"
    if (stability >= t.victory_stability and offline == 0 and delivered >= demand
            and all(f.trust > t.hostile_trust for f in factions)):
        return "victory"
    return "complete"


def resolve_round(state: GameState, batch: LockedBatch) -> GameState:
    """Atomically resolve one locked batch, returning a fresh review/terminal state.

    Invalid or stale batches raise before mutation. The host must persist a
    single accepted successor and enforce match/participant identity and
    idempotency; a pure function cannot prevent a caller retaining old states.
    """
    assert_invariants(state)
    if state.phase != "planning" or type(batch) is not LockedBatch:
        raise MatchStateError("A planning snapshot and locked batch are required.")
    expected = commit_batch(state, batch.actions)
    if batch != expected:
        raise MatchStateError("Locked batch does not match the planning snapshot.")
    t, round_no = state.scenario.tuning, state.round
    demand = state.scenario.demand[round_no - 1]
    due, trunks, unserved, added, withdrawn, event_results = _apply_events_before_actions(state)
    effects = apply_batch(state.relays, trunks, batch, t, round_no)
    strain_delta = defaultdict(int)
    for event in due:
        if event.kind == "strain":
            strain_delta[event.target] += event.amount
            event_results[event.id] = EventResult(event.id, event.amount)  # requested delta
    relays = tuple(replace(r, strain=r.strain if r.offline else
                           clamp_int(r.strain + strain_delta[r.id], 0, 100)) for r in effects.relays)
    relays, displaced = propagate(relays, effects.trunks, t, round_no)
    unserved += displaced
    delivered = delivered_service(relays, t, round_no)
    off = sum(r.offline for r in relays)
    stable = true_stability(relays)
    visible = readings(relays, t, round_no)
    gap = discrepancy(relays, visible)
    factions = update_factions(
        state.factions, t, batch.actions, estimated_stability=estimated_stability(visible),
        offline=off, delivered=delivered, demand=demand, discrepancy=gap, audited=effects.audited,
    )
    resources, actual_income = regenerate(state.resources.subtract(batch.cost), t, factions)
    outcome = _outcome(state, stable, off, factions, delivered, demand)
    streak = state.streak + 1 if stable >= t.streak_stability else 0
    record = RoundRecord(round_no, effects.results, tuple(event_results[e.id] for e in due),
                         batch.cost, actual_income, delivered, demand, stable, off, visible,
                         gap, resources, tuple((f.id, f.trust) for f in factions))
    result = replace(
        state, last_completed=round_no, phase="review" if outcome == "active" else "terminal",
        outcome=outcome, relays=relays, trunks=effects.trunks, factions=factions,
        resources=resources, unserved=unserved, shed=state.shed + effects.shed,
        added=state.added + added, withdrawn=state.withdrawn + withdrawn,
        reserve_due=effects.reserve_due, gross_spent=state.gross_spent.add(batch.cost),
        streak=streak, longest_streak=max(state.longest_streak, streak),
        ever_offline=state.ever_offline or off > 0,
        ever_shortfall=state.ever_shortfall or delivered < demand,
        cumulative_service=state.cumulative_service + min(delivered, demand),
        history=state.history + (record,),
    )
    assert_invariants(result)
    return result


def step(state: GameState, actions: Any) -> GameState:
    """Convenience for trusted headless callers; returns review, not next plan."""
    return resolve_round(state, commit_batch(state, actions))


def objectives(state: GameState) -> tuple[str, str, str, str]:
    """Trusted objective lifecycle; exact stability streak remains private."""
    t = state.scenario.tuning
    terminal = state.phase == "terminal"
    return (
        "met" if state.longest_streak >= t.streak_rounds else "failed" if terminal else "pending",
        ("met" if all(f.trust >= f.leverage_threshold for f in state.factions) else "failed")
        if terminal else "ongoing",
        "failed" if state.ever_offline else "met" if terminal else "ongoing",
        "failed" if state.ever_shortfall else "met" if terminal else "ongoing",
    )


def ranking_key(state: GameState) -> tuple[int, ...]:
    """Exact lexicographic terminal ranking for equivalent scenario versions.

    Relay/faction counts are identical for comparable matches, so sums retain
    the exact ordering of the means without floating point or rounded ties.
    """
    if state.phase != "terminal":
        raise MatchStateError("Only completed missions may be ranked.")
    return (
        {"collapse": 0, "complete": 1, "victory": 2}[state.outcome],
        objectives(state).count("met"), state.cumulative_service, true_stability(state.relays),
        sum(r.integrity for r in state.relays), sum(f.trust for f in state.factions),
        -state.gross_spent.weighted(state.scenario.tuning.cost_weights),
    )


def compare_missions(left: GameState, right: GameState) -> int:
    """Return +1 for left win, -1 for right win, 0 for an exact tie."""
    if scenario_digest(left.scenario) != scenario_digest(right.scenario):
        raise MatchStateError("Missions must use the same frozen scenario and rules.")
    a, b = ranking_key(left), ranking_key(right)
    return (a > b) - (a < b)


def legacy_score(state: GameState) -> int:
    if state.phase != "terminal":
        raise MatchStateError("Only completed missions have a final score.")
    return (10 * true_stability(state.relays) + 5 * average_trust(state.factions)
            + 150 * objectives(state).count("met") - 80 * sum(r.offline for r in state.relays))


def terminal_debrief(state: GameState) -> dict[str, Any]:
    """Trusted terminal summary; host still owns authorization to disclose it."""
    if state.phase != "terminal":
        raise MatchStateError("Debrief is available only after termination.")
    return {
        "outcome": state.outcome, "completed_rounds": state.last_completed,
        "stability": true_stability(state.relays), "objectives": objectives(state),
        "cumulative_service": state.cumulative_service, "legacy_score": legacy_score(state),
        "ranking": ranking_key(state), "state_digest": state_digest(state),
    }


__all__ = [
    "new_game", "begin_round", "observe", "legal_intents", "commit_batch",
    "resolve_round", "step", "objectives", "ranking_key", "compare_missions",
    "legacy_score", "terminal_debrief",
]
