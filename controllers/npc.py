"""Deterministic observation-only NPC policies; the original reference registry.

The reference policy version and algorithm bodies are intentionally unchanged.
Experimental agent-assisted search is kept outside the qualification portfolio.
"""
from __future__ import annotations

from collections import Counter

from controllers.base import Policy
from core.actions import legal_intents, validate_batch
from core.observation import Observation
from core.state import Action
from services.forecast import forecast
from utils.pp_errors import InvalidActionError, ResourceConflictError

POLICY_VERSION = "reference-4"
LOOKAHEAD_HORIZON = 2
LOOKAHEAD_HYPOTHESES = 8
LOOKAHEAD_NODES = 100000
LOOKAHEAD_SINGLE_LIMIT = 4


def idle(observation: Observation) -> tuple[Action, ...]:
    return ()


def _greedy(observation: Observation, priorities: dict[Action, int]) -> tuple[Action, ...]:
    """Admit positive-priority legal operations through the real batch validator."""
    selected: tuple[Action, ...] = ()
    for action in sorted(priorities, key=lambda a: (-priorities[a], a.key)):
        if priorities[action] <= 0 or len(selected) >= observation.slots:
            break
        try:
            selected = validate_batch(observation, selected + (action,)).actions
        except (InvalidActionError, ResourceConflictError):
            continue
    return selected


def _priorities(obs: Observation, mode: str) -> dict[Action, int]:
    """Transparent heuristic priorities, not estimates of hidden strain.

    Weights are fixed reference-policy choices, not calibrated game parameters.
    Positive scores express intent to act; they are not probabilities or rewards.
    """
    t = obs.tuning
    relays = {r.id: r for r in obs.relays}
    factions = {f.id: f for f in obs.factions}
    pressure = Counter()
    for edge in obs.trunks:
        a, b = relays[edge.a], relays[edge.b]
        pressure[a.id] += b.strain * edge.integrity // 100
        pressure[b.id] += a.strain * edge.integrity // 100
    scores = {}
    for action in legal_intents(obs):
        node = relays.get(action.target)
        kind = action.kind
        score = 0
        if mode in ("reactive", "preventive", "combined", "workload"):
            if kind == "repair" and obs.round + t.repair_delay <= obs.rounds:
                score = 120 if mode != "workload" else 140
            elif node is not None and kind in ("stabilize", "hard_reset") and mode != "workload":
                risk = node.strain
                if mode != "reactive":
                    risk += pressure[node.id] * t.pressure_gain // 100
                    risk += node.load // t.load_divisor
                    risk += (100 - node.integrity) // t.damage_divisor
                    risk += sum(e.amount for e in obs.events if e.kind == "strain"
                                and e.target == node.id and e.round == obs.round)
                    if not node.verified and obs.discrepancy:
                        risk += t.quantize
                if kind == "stabilize":
                    score = risk - (t.degrading_at if mode == "reactive" else 15)
                elif risk >= t.compromised_at + 10:
                    score = risk - 30 + (10 if risk >= t.offline_at else 0)
            elif mode in ("preventive", "combined") and kind == "overhaul" and node is not None:
                score = max(0, 65 - node.integrity) - node.strain // 3
            elif mode in ("preventive", "combined") and kind == "audit" and node is not None:
                if not node.verified and obs.discrepancy:
                    score = node.strain // 2 + 5
            elif mode in ("workload", "combined") and kind == "reroute":
                dest = relays[action.destination]
                score = (node.strain - dest.strain) + 2 * (node.load - dest.load) - 15
            elif mode == "workload" and kind == "quarantine" and node is not None:
                if node.quarantine_until is None and obs.delivered - t.quarantine_service >= obs.demand:
                    score = node.strain - t.compromised_at
        if mode in ("diplomacy", "combined") and kind == "negotiate":
            faction = factions[action.target]
            score = max(0, faction.leverage_threshold - faction.trust) + (30 if faction.trust <= t.hostile_trust else 0)
            if mode == "diplomacy":
                score += (100 - faction.trust) // 2
        if kind == "reserve" and mode in ("preventive", "combined", "diplomacy"):
            if obs.round < obs.rounds and obs.resources.energy < t.stabilize_energy * 2:
                score = 25
        scores[action] = score
    return scores


def reactive(observation: Observation) -> tuple[Action, ...]:
    return _greedy(observation, _priorities(observation, "reactive"))


def highest_strain(obs: Observation) -> tuple[Action, ...]:
    """Deliberately simple baseline: stabilize highest reported strain only."""
    strain = {r.id: r.strain for r in obs.relays}
    return _greedy(obs, {a: strain[a.target] + 1 for a in legal_intents(obs)
                         if a.kind == "stabilize"})


def investigative(obs: Observation) -> tuple[Action, ...]:
    """Public-evidence maintenance, targeted verification and trust recovery.

    Keep at most one urgent negotiation and one audit-assisted maintenance
    pair per turn. The ordinary reactive priorities fill remaining slots.
    Scores are deterministic reference heuristics, not learned probabilities.
    """
    t = obs.tuning
    scores = _priorities(obs, "reactive")
    factions = {f.id: f for f in obs.factions}
    relays = {r.id: r for r in obs.relays}
    urgent = sorted((a for a in scores if a.kind == "negotiate"
                     and factions[a.target].trust <= t.hostile_trust + 10),
                    key=lambda a: (factions[a.target].trust, a.key))
    if urgent:
        scores[urgent[0]] = 300
    # Reserve two slots for a useful audit/stabilize pair and, if necessary,
    # one slot for urgent diplomacy. Do not audit at the expense of both.
    if obs.slots >= 2 + bool(urgent) and obs.discrepancy > 0:
        targets = sorted((a for a in scores if a.kind == "audit"
                          and not relays[a.target].verified
                          and relays[a.target].strain >= t.degrading_at
                          and Action("stabilize", a.target) in scores),
                         key=lambda a: (-relays[a.target].strain,
                                        relays[a.target].integrity, a.key))
        if targets:
            audit = targets[0]
            paired = Action("stabilize", audit.target)
            # Check joint legality, including budget, before ranking the pair.
            prefix = (urgent[0],) if urgent else ()
            try:
                validate_batch(obs, prefix + (audit, paired))
            except (InvalidActionError, ResourceConflictError):
                pass
            else:
                scores[paired] = 220
                scores[audit] = 210
    return _greedy(obs, scores)


def preventive(observation: Observation) -> tuple[Action, ...]:
    return _greedy(observation, _priorities(observation, "preventive"))


def workload(observation: Observation) -> tuple[Action, ...]:
    return _greedy(observation, _priorities(observation, "workload"))


def diplomacy(observation: Observation) -> tuple[Action, ...]:
    return _greedy(observation, _priorities(observation, "diplomacy"))


def combined(observation: Observation) -> tuple[Action, ...]:
    return _greedy(observation, _priorities(observation, "combined"))


def reserve_only(obs: Observation) -> tuple[Action, ...]:
    """Adversarial baseline: draw reserve whenever legal, never maintain."""
    return _greedy(obs, {a: 1 for a in legal_intents(obs) if a.kind == "reserve"})


def negotiate_only(obs: Observation) -> tuple[Action, ...]:
    """Adversarial baseline: repeatedly negotiate without other operations."""
    trust = {f.id: f.trust for f in obs.factions}
    return _greedy(obs, {a: 101 - trust[a.target] for a in legal_intents(obs)
                         if a.kind == "negotiate"})


def shed_only(obs: Observation) -> tuple[Action, ...]:
    """Adversarial baseline: maximize accepted shedding without maintenance."""
    load = {r.id: r.load for r in obs.relays}
    return _greedy(obs, {a: load[a.target] + 1 for a in legal_intents(obs)
                         if a.kind == "shed"})


def lookahead(obs: Observation) -> tuple[Action, ...]:
    """Bounded comparison of heuristic batches and four single intents.

    Optimizes selected-hypothesis ranges, not guaranteed bounds; no hidden
    state enters the candidate generation, scoring or tie-breaking.
    """
    scores = _priorities(obs, "combined")
    candidates = {(), reactive(obs), preventive(obs), workload(obs), diplomacy(obs),
                  _greedy(obs, scores)}
    ranked = sorted(scores, key=lambda a: (-scores[a], a.key))
    candidates.update((a,) for a in ranked[:LOOKAHEAD_SINGLE_LIMIT])
    best, best_score = (), None
    for actions in sorted(candidates, key=lambda batch: tuple(a.key for a in batch)):
        locked = validate_batch(obs, actions)
        projection = forecast(obs, locked.actions, horizon=LOOKAHEAD_HORIZON,
                              max_hypotheses=LOOKAHEAD_HYPOTHESES, node_budget=LOOKAHEAD_NODES)
        points = projection.points
        # Collapse remains failure on the final round. The prior early-only
        # count treated final collapse, completion and victory identically.
        score = (
            -sum(p.collapse_samples for p in points),
            sum(p.victory_samples for p in points),
            -max(p.offline_range[1] for p in points),
            -sum(max(0, p.demand - p.delivered_range[0]) for p in points),
            min(p.stability_range[0] for p in points),
            sum(p.stability_range[0] for p in points),
            -locked.cost.weighted(obs.tuning.cost_weights),
        )
        if best_score is None or score > best_score:
            best, best_score = locked.actions, score
    return best


POLICIES: tuple[tuple[str, Policy], ...] = (
    ("idle", idle), ("reactive", reactive), ("preventive", preventive),
    ("workload", workload), ("diplomacy", diplomacy), ("combined", combined),
    ("lookahead", lookahead), ("highest-strain", highest_strain),
    ("investigative", investigative),
)
STRESS_POLICIES: tuple[tuple[str, Policy], ...] = (
    ("reserve-only", reserve_only), ("negotiate-only", negotiate_only),
    ("shed-only", shed_only),
)


