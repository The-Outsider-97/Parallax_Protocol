"""Versioned reproducible scenario perturbations shared by evaluation and matches."""
from dataclasses import replace
from hashlib import sha256
import re

from core.rules import new_game
from core.state import Scenario

HOLDOUT_VERSION = "pp-holdout-1"
COMPETITIVE_VERSION = "pp-competitive-seed-1"


def _variant(scenario: Scenario, seed: int | str, namespace: str, variant_id: str,
             title: str, *, vary_schedule: bool) -> Scenario:
    def delta(key: str, radius: int) -> int:
        raw = sha256(f"{namespace}/{seed}/{key}".encode("utf-8")).digest()
        return int.from_bytes(raw[:8], "big") % (2 * radius + 1) - radius
    def bounded(value, lo, hi):
        return max(lo, min(hi, value))
    t = scenario.tuning
    relays = tuple(
        r if r.offline else replace(
            r, strain=bounded(r.strain + delta(r.id + "/strain", 6),
                              t.recovered_at + 1 if r.compromised else 0,
                              t.offline_at - 1 if r.compromised else t.compromised_at - 1),
            integrity=bounded(r.integrity + delta(r.id + "/integrity", 5), 0, 100))
        for r in scenario.relays
    )
    factions = tuple(replace(
        f, trust=bounded(f.trust + delta(f.id + "/trust", 4),
                         0 if f.trust <= t.hostile_trust else t.hostile_trust + 1,
                         t.hostile_trust if f.trust <= t.hostile_trust else 100))
        for f in scenario.factions)
    events = []
    for e in scenario.events:
        if e.kind in ("strain", "trunk"):
            magnitude = bounded(abs(e.amount) + delta(e.id + "/amount", 5), 1, 100)
            amount = magnitude if e.amount > 0 else -magnitude
            target = e.target if e.destination is None else f"{e.target}–{e.destination}"
            text = f"{e.id}: {target} {e.kind} change {amount:+d}."
            e = replace(e, amount=amount, text=text)
        if vary_schedule:
            gap = e.round - e.reveal_round
            due = bounded(e.round + delta(e.id + "/round", 2), 1, scenario.rounds)
            reveal = due if e.reveal_phase == "post_commit" else max(1, due - gap)
            e = replace(e, round=due, reveal_round=reveal)
        events.append(e)
    variant = replace(scenario, id=variant_id, title=title,
                      relays=relays, factions=factions, events=tuple(sorted(events, key=lambda e: (e.round, e.id))))
    new_game(variant)  # real authoritative initial-state invariants
    return variant



def holdout_variant(scenario: Scenario, seed: int) -> Scenario:
    """Preserve the previously declared benchmark seed domain and identities."""
    if scenario.qualification_profile != "advanced":
        raise ValueError("Holdout variants require an advanced base scenario.")
    if type(seed) is not int or not 1 <= seed <= 2**31 - 1:
        raise ValueError("Invalid holdout seed.")
    if len(scenario.id) + len(str(seed)) + 2 > 64:
        raise ValueError("Holdout scenario identifier exceeds limit.")
    return _variant(scenario, seed, HOLDOUT_VERSION, f"{scenario.id}-h{seed}",
                    f"{scenario.title} / holdout {seed}", vary_schedule=False)


def competitive_variant(scenario: Scenario, seed: str) -> Scenario:
    """Private 128-bit seed; public ID/title do not disclose the seed.

    Practice tutorial remains fixed. Advanced play varies initial readings,
    faction trust, event severity and event/disclosure rounds. This generator
    preserves the same topology, demand and workload for both participants.
    It is not a claim that every generated scenario is solvable.
    """
    if scenario.qualification_profile != "advanced" or type(seed) is not str or not re.fullmatch(r"[a-f0-9]{32}", seed):
        raise ValueError("Invalid advanced competitive seed.")
    return _variant(scenario, seed, COMPETITIVE_VERSION, scenario.id, scenario.title, vary_schedule=True)
