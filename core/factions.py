"""Public-evidence-based deterministic faction interests.

No sincerity flags or hidden negotiation tables. Conditional agreements are
a later rules-version expansion; this version implements the initial support
mechanism, explicit action penalties and independent outcome-related drift.
"""
from __future__ import annotations

from dataclasses import replace

from utils.pp_helpers import clamp_int
from .state import Faction, Tuning, Action


def negotiation_gain(faction: Faction, tuning: Tuning, *, estimated_stability: int,
                     offline: int, delivered: int, demand: int, discrepancy: int,
                     verified_briefing: bool) -> int:
    preferred = {
        "helios": offline == 0 and estimated_stability >= tuning.victory_stability,
        "verdant": delivered >= demand,
        "meridian": discrepancy == 0 or verified_briefing,
    }[faction.id]
    rate = tuning.negotiate_high_pct if preferred else tuning.negotiate_low_pct
    return (100 - faction.trust) * rate // 100 + (
        tuning.briefing_bonus if faction.id == "meridian" and verified_briefing else 0
    )


def update_factions(factions: tuple[Faction, ...], tuning: Tuning,
                    actions: tuple[Action, ...], *, estimated_stability: int,
                    offline: int, delivered: int, demand: int, discrepancy: int,
                    audited: bool) -> tuple[Faction, ...]:
    """Apply action and resulting-public-condition deltas simultaneously.

    The inputs are from fresh post-propagation telemetry. An action's explicit
    penalty is charged once per accepted operation; service shortfall is a
    separate consequence. Negotiation uses pre-drift trust and public evidence.
    """
    shed_count = sum(a.kind == "shed" for a in actions)
    reserve_count = sum(a.kind == "reserve" for a in actions)
    reset_count = sum(a.kind == "hard_reset" for a in actions)
    negotiations = {a.target for a in actions if a.kind == "negotiate"}
    common = -shed_count * tuning.shed_trust - reserve_count * tuning.reserve_trust
    updated = []
    for faction in factions:
        delta = common
        if faction.id == "helios":
            delta -= reset_count * tuning.reset_helios_trust + offline * tuning.helios_offline_penalty
            if offline == 0 and estimated_stability >= tuning.victory_stability:
                delta += tuning.helios_stable_bonus
        elif faction.id == "verdant":
            delta -= min(tuning.verdant_shortfall_cap,
                         tuning.verdant_shortfall_rate * max(0, demand - delivered))
        elif faction.id == "meridian":
            if discrepancy > 0:
                delta -= tuning.meridian_discrepancy_penalty
            if audited:
                delta += tuning.meridian_verified_bonus
        if faction.id in negotiations:
            delta += negotiation_gain(faction, tuning, estimated_stability=estimated_stability,
                                      offline=offline, delivered=delivered, demand=demand,
                                      discrepancy=discrepancy, verified_briefing=audited)
        updated.append(replace(faction, trust=clamp_int(faction.trust + delta, 0, 100)))
    return tuple(updated)
