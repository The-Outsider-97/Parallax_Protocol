"""Single operation catalogue, public validation, batch effects and load intents."""
from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, replace
from typing import Any

from utils.pp_errors import InvalidActionError, MatchStateError, ResourceConflictError
from utils.pp_helpers import canonical_edge, clamp_int
from .network import apply_load_operations, quarantined
from .observation import Observation, RelayView, ghost_load_distortion, observation_digest
from .state import Action, ActionResult, Relay, Resources, Trunk, Tuning, ZERO


@dataclass(frozen=True)
class Operation:
    target_type: str
    cost: Resources


def operations(t: Tuning) -> dict[str, Operation]:
    """One authoritative action-cost and target schema, used by all callers."""
    return {
        "stabilize": Operation("relay", Resources(t.stabilize_energy, 0, 0)),
        "hard_reset": Operation("relay", Resources(t.reset_energy, 0, 0)),
        "overhaul": Operation("relay", Resources(t.overhaul_energy, 0, t.overhaul_credits)),
        "repair": Operation("relay", Resources(t.repair_energy, 0, 0)),
        "reroute": Operation("route", Resources(0, t.reroute_bandwidth, 0)),
        "shed": Operation("relay", ZERO),
        "quarantine": Operation("relay", Resources(0, t.quarantine_bandwidth, 0)),
        "audit": Operation("relay", Resources(0, t.audit_bandwidth, 0)),
        "negotiate": Operation("faction", Resources(0, 0, t.negotiate_credits)),
        "reserve": Operation("self", ZERO),
    }


@dataclass(frozen=True)
class LockedBatch:
    round: int
    observation_token: str
    actions: tuple[Action, ...]
    cost: Resources


def _action(value: Any) -> Action:
    if type(value) is dict:
        if not {"kind"} <= set(value) <= {"kind", "target", "destination"}:
            raise InvalidActionError("Invalid action fields.")
        value = Action(value["kind"], value.get("target"), value.get("destination"))
    if type(value) is not Action or type(value.kind) is not str or len(value.kind) > 64:
        raise InvalidActionError("Invalid action schema.")
    if any(v is not None and (type(v) is not str or not v or len(v) > 64)
           for v in (value.target, value.destination)):
        raise InvalidActionError("Invalid action target.")
    return value


@dataclass(frozen=True)
class _ValidationContext:
    """Ephemeral public indexes shared by a batch or intent enumeration.

    Never cached across observations; never contains authoritative state.
    """

    token: str
    catalogue: dict[str, Operation]
    relays: dict[str, RelayView]
    edges: dict[tuple[str, str], int]
    factions: frozenset[str]
    damaged_incident: frozenset[str]


def _validation_context(observation: Observation) -> _ValidationContext:
    return _ValidationContext(
        observation_digest(observation),
        operations(observation.tuning),
        {r.id: r for r in observation.relays},
        {e.key: e.integrity for e in observation.trunks},
        frozenset(f.id for f in observation.factions),
        frozenset(rid for e in observation.trunks if e.integrity < 100 for rid in e.key),
    )


def validate_batch(observation: Observation, actions: Any) -> LockedBatch:
    return _validate_batch(observation, actions, _validation_context(observation))


def validate_locked_batch(observation: Observation, batch: LockedBatch) -> LockedBatch:
    """Check snapshot identity before revalidating its canonical commitment."""
    if observation.phase != "planning" or type(batch) is not LockedBatch:
        raise MatchStateError("A planning snapshot and locked batch are required.")
    if type(batch.round) is not int or batch.round != observation.round:
        raise MatchStateError("Locked batch does not match the planning snapshot.")
    context = _validation_context(observation)
    if batch.observation_token != context.token:
        raise MatchStateError("Locked batch does not match the planning snapshot.")
    expected = _validate_batch(observation, batch.actions, context)
    if batch != expected:
        raise MatchStateError("Locked batch does not match the planning snapshot.")
    return expected


def _validate_batch(observation: Observation, actions: Any, context: _ValidationContext) -> LockedBatch:
    """Validate only against public data. Never consult authoritative hidden state.

    Reported load is a lower bound. Hidden headroom/source constraints are
    handled after commitment by the allocator; accepted attempts are charged.
    """
    if observation.phase != "planning" or observation.outcome != "active":
        raise MatchStateError("Match is not accepting an action batch.")
    if type(actions) not in (tuple, list):
        raise InvalidActionError("Actions must be a sequence.")
    if len(actions) > observation.slots:
        raise ResourceConflictError("Action-slot budget exceeded.")
    batch = tuple(sorted((_action(a) for a in actions), key=lambda a: a.key))
    if len(set(batch)) != len(batch):
        raise InvalidActionError("Duplicate operation and target.")
    t = observation.tuning
    catalogue, relays, edges, factions = (
        context.catalogue, context.relays, context.edges, context.factions
    )
    outgoing: set[str] = set()
    cost = ZERO
    for action in batch:
        op = catalogue.get(action.kind)
        if op is None:
            raise InvalidActionError("Unknown operation.")
        if op.target_type == "self":
            if action.target is not None or action.destination is not None:
                raise InvalidActionError("Reserve Draw does not take a target.")
        elif op.target_type == "faction":
            if action.target not in factions or action.destination is not None:
                raise InvalidActionError("Invalid faction target.")
        else:
            r = relays.get(action.target)
            if r is None or (op.target_type != "route" and action.destination is not None):
                raise InvalidActionError("Invalid relay target.")
            if action.kind == "repair":
                if not r.offline or r.repair_due is not None:
                    raise InvalidActionError("Relay is not available for recovery.")
                if observation.round + t.repair_delay > observation.rounds:
                    raise InvalidActionError("Recovery cannot finish before the mission ends.")
            elif r.offline:
                raise InvalidActionError("Operation requires an online relay.")
            if action.kind == "hard_reset" and r.integrity < t.reset_min_integrity:
                raise InvalidActionError("Insufficient hardware integrity for reset.")
            if (action.kind == "overhaul" and r.integrity == 100
                    and r.id not in context.damaged_incident):
                raise InvalidActionError("No hardware or incident trunk requires overhaul.")
            if action.kind in ("reroute", "shed"):
                if r.id in outgoing:
                    raise InvalidActionError("Only one outgoing load operation per source is permitted.")
                outgoing.add(r.id)
                possible_load = r.load if r.verified else min(r.capacity, r.load + ghost_load_distortion(r.id, t))
                if possible_load <= t.min_source_load:
                    raise InvalidActionError("No publicly feasible source load.")
            if action.kind == "reroute":
                dest = relays.get(action.destination)
                if dest is None or dest.id == r.id or dest.offline:
                    raise InvalidActionError("Invalid reroute destination.")
                if edges.get(canonical_edge(r.id, dest.id), 0) < t.route_min_integrity:
                    raise InvalidActionError("No eligible connecting trunk.")
                if dest.load >= dest.capacity:
                    raise InvalidActionError("Destination has no publicly feasible headroom.")
        cost = cost.add(op.cost)
    if not observation.resources.covers(cost):
        raise ResourceConflictError("Resource budget exceeded.")
    return LockedBatch(observation.round, context.token, batch, cost)


def legal_intents(observation: Observation) -> tuple[Action, ...]:
    """Enumerate public admissible single-operation intents, not a batch oracle."""
    if observation.phase != "planning" or observation.outcome != "active":
        return ()
    context = _validation_context(observation)
    result = []
    candidates = []
    for kind, op in context.catalogue.items():
        if op.target_type == "self":
            candidates.append(Action(kind))
        elif op.target_type == "faction":
            candidates.extend(Action(kind, f.id) for f in observation.factions)
        elif op.target_type == "route":
            for e in observation.trunks:
                candidates.extend((Action(kind, e.a, e.b), Action(kind, e.b, e.a)))
        else:
            candidates.extend(Action(kind, r.id) for r in observation.relays)
    for action in candidates:
        try:
            _validate_batch(observation, (action,), context)
        except (InvalidActionError, ResourceConflictError):
            continue
        result.append(action)
    return tuple(sorted(result, key=lambda a: a.key))


@dataclass(frozen=True)
class BatchEffects:
    relays: tuple[Relay, ...]
    trunks: tuple[Trunk, ...]
    results: tuple[ActionResult, ...]
    shed: int
    reserve_due: int | None
    audited: bool


def apply_batch(relays: tuple[Relay, ...], trunks: tuple[Trunk, ...],
                actions: tuple[Action, ...], tuning: Tuning, round_no: int) -> BatchEffects:
    """Trusted resolver only. Derive deltas from a common snapshot.

    Newly activated quarantine and audit participate in combinations. Overhaul
    chooses the weakest incident trunk in the post-event snapshot, including
    destroyed trunks; multiple repairs aggregate before clamping. Reroutes use
    post-event, pre-overhaul trunk integrity; outgoing transfers do not create
    same-batch destination headroom.
    """
    nodes = {r.id: r for r in relays}
    audits = {a.target for a in actions if a.kind == "audit"}
    contained = {a.target for a in actions if a.kind == "quarantine"}
    strain: dict[str, int] = defaultdict(int)
    integrity: dict[str, int] = defaultdict(int)
    edge_delta: dict[tuple[str, str], int] = defaultdict(int)
    timers: dict[str, dict[str, int]] = defaultdict(dict)
    result: dict[Action, ActionResult] = {}
    reserve_due = None
    for a in actions:
        r = nodes.get(a.target)
        result[a] = ActionResult(a, "applied")
        if a.kind == "stabilize":
            calibrated = r.id in audits
            strain[r.id] -= tuning.calibrated_strain if calibrated else tuning.stabilize_strain
            integrity[r.id] -= 0 if calibrated else tuning.stabilize_wear
        elif a.kind == "hard_reset":
            strain[r.id] -= tuning.reset_strain
            integrity[r.id] -= tuning.reset_wear
            if r.id not in contained and not quarantined(r, round_no):
                for edge in trunks:
                    if r.id not in edge.key:
                        continue
                    dest = nodes[edge.b if edge.a == r.id else edge.a]
                    if not dest.offline:
                        coupling = edge.integrity // 2 if (
                            dest.id in contained or quarantined(dest, round_no)
                        ) else edge.integrity
                        strain[dest.id] += tuning.reset_splash * coupling // 100
        elif a.kind == "overhaul":
            integrity[r.id] += tuning.overhaul_integrity
            strain[r.id] += tuning.overhaul_strain
            incident = [e for e in trunks if r.id in e.key]
            if incident:
                weakest = min(incident, key=lambda e: (e.integrity, e.key))
                edge_delta[weakest.key] += tuning.overhaul_edge
        elif a.kind == "repair":
            timers[r.id]["repair_due"] = round_no + tuning.repair_delay
        elif a.kind == "audit":
            timers[r.id]["audit_until"] = round_no + tuning.audit_rounds
        elif a.kind == "quarantine":
            timers[r.id]["quarantine_until"] = round_no + tuning.quarantine_rounds - 1
        elif a.kind == "reserve":
            reserve_due = round_no + 1
    loaded, amounts, shed = apply_load_operations(relays, trunks, actions, tuning)
    for action, amount in amounts.items():
        desired = tuning.reroute_load if action.kind == "reroute" else tuning.shed_load
        result[action] = ActionResult(action, "applied" if amount == desired else "partial" if amount else "no_effect", amount)
    updated = tuple(replace(
        r,
        strain=r.strain if r.offline else clamp_int(r.strain + strain[r.id], 0, 100),
        integrity=clamp_int(r.integrity + integrity[r.id], 0, 100),
        **timers[r.id],
    ) for r in loaded)
    updated_edges = tuple(replace(e, integrity=clamp_int(e.integrity + edge_delta[e.key], 0, 100))
                          for e in trunks)
    return BatchEffects(updated, updated_edges, tuple(result[a] for a in actions),
                        shed, reserve_due, bool(audits))
