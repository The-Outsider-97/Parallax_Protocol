"""Shared bounded forecast-only and agent-directed candidate search.

Both arms score the exact same legal pool with the same public hypotheses.
SLAI intent/targets can break safety-equivalent choices; no oracle or fallback.
The original reference-4 policies remain unchanged for historic comparison.
"""
from __future__ import annotations

from dataclasses import dataclass

from controllers.npc import (
    combined, diplomacy, highest_strain, investigative, preventive, reactive, workload,
    LOOKAHEAD_HORIZON, LOOKAHEAD_HYPOTHESES, LOOKAHEAD_NODES,
)
from controllers.protocol import INTENTS, INTENT_KINDS
from core.actions import legal_intents, validate_batch
from core.observation import Observation
from core.state import Action
from services.forecast import forecast_many
from utils.pp_errors import InvalidActionError, ResourceConflictError

SEARCH_VERSION = "shared-search-1"
MAX_CANDIDATES = 30


@dataclass(frozen=True)
class SearchDecision:
    actions: tuple[Action, ...]
    candidate_count: int
    hypothesis_count: int
    search_nodes: int
    score: tuple[int, ...]


def candidate_pool(obs: Observation) -> tuple[tuple[Action, ...], ...]:
    """Seed each operational family with a legal single and a legal pair.

    Stable ordering and identical candidate limits for all experimental arms.
    """
    legal = legal_intents(obs)
    relays = {r.id: r for r in obs.relays}
    factions = {f.id: f for f in obs.factions}
    pool: dict[tuple[Action, ...], None] = {}
    def add(actions):
        try:
            batch = validate_batch(obs, actions).actions
        except (InvalidActionError, ResourceConflictError):
            return
        if len(pool) < MAX_CANDIDATES:
            pool[batch] = None
    add(())
    for policy in (reactive, preventive, workload, diplomacy, combined, highest_strain, investigative):
        add(policy(obs))
    def priority(a):
        if a.kind == "negotiate":
            return 100 - factions[a.target].trust
        if a.target in relays:
            r = relays[a.target]
            if a.kind == "reroute":
                dest = relays[a.destination]
                return r.strain - dest.strain + r.load - dest.load
            if a.kind == "repair":
                return 100
            return r.strain
        return 0
    maintenance = highest_strain(obs)
    for intent in INTENTS:
        ranked = sorted((a for a in legal if a.kind in INTENT_KINDS[intent]),
                        key=lambda a: (-priority(a), a.key))
        for a in ranked[:2]:
            add((a,))
            # Audit + stabilize is meaningful; for other operations add the
            # best distinct maintenance intent, subject to real validation.
            pair = Action("stabilize", a.target) if a.kind == "audit" else next(
                (m for m in maintenance if m != a), None)
            if pair is not None and pair in legal and pair != a:
                add((a, pair))
    return tuple(sorted(pool, key=lambda actions: tuple(a.key for a in actions)))


def available_intents(pool: tuple[tuple[Action, ...], ...]) -> list[str]:
    kinds = {a.kind for batch in pool for a in batch}
    return [i for i in INTENTS if i == "hold" or kinds & INTENT_KINDS[i]]


def intent_matches(actions: tuple[Action, ...], intent: str | None) -> int:
    if intent is None:
        return 0
    if intent == "hold":
        return int(not actions)
    return sum(a.kind in INTENT_KINDS[intent] for a in actions)


def select(obs: Observation, pool: tuple[tuple[Action, ...], ...], *,
           intent: str | None = None, targets: tuple[str, ...] = ()) -> SearchDecision:
    if intent is not None and intent not in available_intents(pool):
        raise InvalidActionError("SLAI selected an unavailable intent.")
    projections = forecast_many(obs, pool, horizon=LOOKAHEAD_HORIZON,
                                max_hypotheses=LOOKAHEAD_HYPOTHESES, node_budget=LOOKAHEAD_NODES)
    best = None
    for actions, projection in zip(pool, projections, strict=True):
        points = projection.points
        cost = validate_batch(obs, actions).cost.weighted(obs.tuning.cost_weights)
        # Trust is public and the engine forecasts it; no hidden-state score.
        trust_deficit = sum(max(0, obs.tuning.hostile_trust + 1 - lo)
                            for p in points for _, lo, _ in p.faction_trust_ranges)
        intent_match = intent_matches(actions, intent)
        target_match = sum(a.target in targets and a.kind in ("audit", "stabilize", "quarantine", "reroute")
                           for a in actions) if intent else 0
        score = (
            -sum(p.collapse_samples for p in points),
            sum(p.victory_samples for p in points),
            -max(p.offline_range[1] for p in points),
            -sum(max(0, p.demand - p.delivered_range[0]) for p in points),
            -trust_deficit,
            intent_match, target_match,
            min(p.stability_range[0] for p in points),
            sum(p.stability_range[0] for p in points),
            -cost,
        )
        result = SearchDecision(actions, len(pool), projection.hypothesis_count,
                                projection.search_nodes, score)
        if best is None or result.score > best.score:
            best = result
    if best is None:
        raise InvalidActionError("No candidate was evaluated.")
    return best


def forecast_only(obs: Observation) -> tuple[Action, ...]:
    return select(obs, candidate_pool(obs)).actions
