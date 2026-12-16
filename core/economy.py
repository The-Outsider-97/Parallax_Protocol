"""Resource arithmetic, action-slot allocation and capped faction income."""
from __future__ import annotations

from .state import Faction, Resources, Scenario, Tuning, ZERO


def action_slots(scenario: Scenario, factions: tuple[Faction, ...]) -> int:
    # Exact average threshold (no rounded-up trust bonus).
    t = scenario.tuning
    bonus = (sum(f.trust for f in factions) >= t.slot_trust_threshold * len(factions)
             and all(f.trust > t.hostile_trust for f in factions))
    return min(scenario.max_slots, scenario.base_slots + int(bonus))


def leverage_income(factions: tuple[Faction, ...]) -> Resources:
    total = ZERO
    for f in factions:
        if f.trust >= f.leverage_threshold:
            total = total.add(f.leverage)
    return total


def regenerate(resources: Resources, tuning: Tuning,
               factions: tuple[Faction, ...]) -> tuple[Resources, Resources]:
    """Return capped balances and actual credited income (not nominal overflow)."""
    updated = resources.add(tuning.income).add(leverage_income(factions)).capped(tuning.caps)
    return updated, updated.subtract(resources)


def reserve_income(resources: Resources, tuning: Tuning) -> Resources:
    return resources.add(Resources(tuning.reserve_energy, 0, 0)).capped(tuning.caps)
