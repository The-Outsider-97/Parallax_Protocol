"""Pure graph mechanics: coupling, load allocation, propagation and transitions."""
from __future__ import annotations

from dataclasses import replace
from collections import defaultdict

from utils.pp_helpers import clamp_int, canonical_edge
from .state import Action, Relay, Trunk, Tuning


def quarantined(relay: Relay, round_no: int) -> bool:
    return relay.quarantine_until is not None and relay.quarantine_until >= round_no


def delivered_service(relays: tuple[Relay, ...], tuning: Tuning, round_no: int) -> int:
    return sum(max(0, r.load - (tuning.quarantine_service if quarantined(r, round_no) else 0))
               for r in relays if not r.offline)


def effective_coupling(edge: Trunk, a: Relay, b: Relay, round_no: int) -> int:
    return edge.integrity // 2 if quarantined(a, round_no) or quarantined(b, round_no) else edge.integrity


def apply_load_operations(relays: tuple[Relay, ...], trunks: tuple[Trunk, ...],
                          actions: tuple[Action, ...], tuning: Tuning
                          ) -> tuple[tuple[Relay, ...], dict[Action, int], int]:
    """Allocate against pre-transfer load and headroom, not incoming/outgoing chains.

    Competing transfers receive proportional floors, then one residual unit
    per feasible request in canonical action order. Debits equal credits.
    """
    nodes = {r.id: r for r in relays}
    edges = {e.key: e.integrity for e in trunks}
    amounts: dict[Action, int] = {}
    requests: dict[str, list[tuple[Action, int]]] = defaultdict(list)
    delta: dict[str, int] = defaultdict(int)
    shed_total = 0
    for a in sorted(actions, key=lambda a: a.key):
        if a.kind not in ("reroute", "shed"):
            continue
        source = nodes[a.target]
        available = max(0, source.load - tuning.min_source_load)
        if source.offline:
            available = 0
        if a.kind == "shed":
            amount = min(available, tuning.shed_load)
            amounts[a] = amount
            delta[source.id] -= amount
            shed_total += amount
        else:
            dest = nodes[a.destination]
            amount = min(available, tuning.reroute_load, dest.capacity - dest.load)
            if dest.offline or edges.get(canonical_edge(source.id, dest.id), 0) < tuning.route_min_integrity:
                amount = 0
            amounts[a] = 0
            if amount:
                requests[dest.id].append((a, amount))
    for dest_id, group in sorted(requests.items()):
        total = sum(v for _, v in group)
        budget = min(total, nodes[dest_id].capacity - nodes[dest_id].load)
        allocations = [v * budget // total for _, v in group]
        residual = budget - sum(allocations)
        for i, (_, request) in enumerate(group):
            if residual and allocations[i] < request:
                allocations[i] += 1
                residual -= 1
        for (a, _), amount in zip(group, allocations):
            amounts[a] = amount
            delta[a.target] -= amount
            delta[a.destination] += amount
    return tuple(replace(r, load=r.load + delta[r.id]) for r in relays), amounts, shed_total


def propagate(relays: tuple[Relay, ...], trunks: tuple[Trunk, ...], tuning: Tuning,
              round_no: int) -> tuple[tuple[Relay, ...], int]:
    """Simultaneous strain growth followed by hysteresis/failure transitions.

    Failure transfers the entire assigned load into the unserved pool.
    The returned integer is the displaced amount; no workload is destroyed.
    """
    nodes = {r.id: r for r in relays}
    pressure = defaultdict(int)
    for e in trunks:
        a, b = nodes[e.a], nodes[e.b]
        coupling = effective_coupling(e, a, b, round_no)
        pressure[a.id] += (100 if b.offline else b.strain) * coupling // 100
        pressure[b.id] += (100 if a.offline else a.strain) * coupling // 100
    result = []
    displaced = 0
    for r in relays:
        if r.offline:
            result.append(r)
            continue
        growth = (tuning.base_start + round_no // tuning.base_ramp_every
                  + pressure[r.id] * tuning.pressure_gain // 100
                  + r.load // tuning.load_divisor
                  + (tuning.compromised_growth if r.compromised else 0)
                  + min(tuning.damage_cap, (100 - r.integrity) // tuning.damage_divisor))
        strain = clamp_int(r.strain + growth, 0, 100)
        if strain >= tuning.offline_at:
            displaced += r.load
            result.append(replace(r, strain=100, load=0, offline=True, compromised=False))
        else:
            compromised = strain > tuning.recovered_at if r.compromised else strain >= tuning.compromised_at
            result.append(replace(r, strain=strain, compromised=compromised))
    return tuple(result), displaced


def complete_repairs(relays: tuple[Relay, ...], tuning: Tuning, round_no: int,
                     unserved: int) -> tuple[tuple[Relay, ...], int]:
    """Mature repairs in relay-ID order, sharing only the actual unserved pool."""
    updated = []
    for r in relays:
        if r.repair_due is not None and r.repair_due == round_no:
            restored = min(unserved, r.capacity, tuning.repair_load)
            unserved -= restored
            r = replace(r, offline=False, compromised=False, strain=tuning.repair_strain,
                        integrity=tuning.repair_integrity, load=restored, repair_due=None)
        r = replace(r,
                    audit_until=r.audit_until if r.audit_until is not None and r.audit_until >= round_no else None,
                    quarantine_until=r.quarantine_until if r.quarantine_until is not None and r.quarantine_until >= round_no else None)
        updated.append(r)
    return tuple(updated), unserved
