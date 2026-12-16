"""Headless comparative controller benchmark; no competitive UI or training.

Runs the authoritative engine and verifies replay for each arm. External worker
failures remain failures and never receive synthetic outcomes or NPC scores.
"""
from __future__ import annotations

import argparse
from dataclasses import replace
from hashlib import sha256
import json
from pathlib import Path
import platform
from statistics import median

from controllers.npc import (
    POLICY_VERSION as NPC_VERSION, highest_strain, reactive, combined, investigative, lookahead,
)
from controllers.protocol import SLAI_REVISION
from controllers.search import SEARCH_VERSION, forecast_only
from controllers.slai import POLICY_VERSION as SLAI_VERSION, SLAIController
from core.rules import new_game
from core.scenario import load_scenario
from core.state import RULES_VERSION, SCHEMA_VERSION, Scenario, scenario_digest, to_primitive
from services.evaluation import evaluate
from utils.pp_errors import PPError, StateInvariantError
from utils.pp_helpers import canonical_sha256

BASELINES = {
    "highest-strain": (highest_strain, NPC_VERSION),
    "reactive": (reactive, NPC_VERSION),
    "combined": (combined, NPC_VERSION),
    "investigative": (investigative, NPC_VERSION),
    "lookahead": (lookahead, NPC_VERSION),
    "forecast-only": (forecast_only, SEARCH_VERSION),
}
SLAI_ARMS = {"slai-reasoning": "reasoning", "slai-full": "full"}
ARMS = tuple(BASELINES) + tuple(SLAI_ARMS)
HOLDOUT_VERSION = "pp-holdout-1"
HOLDOUT_SEEDS = (1103, 1709, 2903)


def holdout_variant(scenario: Scenario, seed: int) -> Scenario:
    """Predeclared deterministic perturbations, not fitted to policy outcomes.

    Preserve topology, load, deadlines, resources and hysteresis classes.
    Vary initial strain/integrity/trust and event severity. The host alone
    owns seeds and complete scenario definitions; workers get public facts.
    """
    if scenario.qualification_profile != "advanced":
        raise ValueError("Holdout variants require an advanced base scenario.")
    if type(seed) is not int or not 1 <= seed <= 2**31 - 1:
        raise ValueError("Invalid holdout seed.")
    if len(scenario.id) + len(str(seed)) + 2 > 64:
        raise ValueError("Holdout scenario identifier exceeds limit.")
    def delta(key: str, radius: int) -> int:
        raw = sha256(f"{HOLDOUT_VERSION}/{seed}/{key}".encode("utf-8")).digest()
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
        events.append(e)
    variant = replace(scenario, id=f"{scenario.id}-h{seed}", title=f"{scenario.title} / holdout {seed}",
                      relays=relays, factions=factions, events=tuple(events))
    new_game(variant)  # real authoritative initial-state invariants
    return variant


def run_arm(scenario, arm: str, *, python: Path | None, checkout: Path | None,
            startup_timeout: float, decision_timeout: float, output: Path | None,
            repetition: int) -> dict:
    evidence = []
    worker = None
    try:
        if arm in BASELINES:
            policy, version = BASELINES[arm]
            run = evaluate(scenario, policy, policy_id=arm, policy_version=version, profile=True)
        else:
            if python is None or checkout is None:
                raise ValueError("SLAI interpreter and checkout are required.")
            worker = SLAIController(python=python, checkout=checkout, mode=SLAI_ARMS[arm],
                                    startup_timeout=startup_timeout, decision_timeout=decision_timeout)
            with worker:
                def policy(obs):
                    actions = worker(obs)
                    if worker.last_decision is None:
                        raise StateInvariantError("SLAI decision has no evidence.")
                    evidence.append(worker.last_decision)
                    return actions
                run = evaluate(scenario, policy, policy_id=arm, policy_version=SLAI_VERSION, profile=True)
            expected = ("reasoning", "planning") if arm == "slai-full" else ("reasoning",)
            if (len(evidence) != run.result.completed_rounds
                    or any(d.agents != expected or tuple(c.agent for c in d.calls) != expected
                           for d in evidence)):
                raise StateInvariantError("SLAI agent execution evidence is incomplete.")
        row = {"status": "completed", "repetition": repetition,
               "result": to_primitive(run.result), "timings_ns": dict(run.timings_ns)}
        if worker is not None:
            row["agent_evidence"] = {
                "startup_ms": worker.startup_ms,
                "decisions": worker.decisions,
                "failures": worker.failures,
                "timeouts": worker.timeouts,
                "worker_ms_median": median(d.worker_ms for d in evidence),
                "worker_ms_max": max(d.worker_ms for d in evidence),
                "search_ms_median": median(d.search_ms for d in evidence),
                "search_ms_max": max(d.search_ms for d in evidence),
                "slai_revision": worker.revision,
                "agent_calls": {key: sum(c.agent == key for d in evidence for c in d.calls)
                                for key in expected},
                "agent_elapsed_us": {
                    key: {"median": median(c.elapsed_us for d in evidence for c in d.calls if c.agent == key),
                          "max": max(c.elapsed_us for d in evidence for c in d.calls if c.agent == key)}
                    for key in expected
                },
                "intent_matches": sum(d.intent_matched for d in evidence),
                "decision_identity": canonical_sha256([
                    {"observation_token": d.observation_token, "intent": d.intent,
                     "targets": list(d.targets), "conclusions": list(d.conclusions),
                     "actions": to_primitive(d.actions)} for d in evidence]),
                "decisions_evidence": [to_primitive(d) for d in evidence],
            }
        if output is not None:
            (output / f"{scenario.id}.{arm}.{repetition}.replay.json").write_bytes(run.replay)
        return row
    except (PPError, OSError, ValueError, RuntimeError) as exc:
        # A partial trace is diagnostic evidence, not a completed game.
        return {"status": "failed", "repetition": repetition, "error_type": type(exc).__name__,
                "error_code": getattr(exc, "code", "controller_benchmark_failure"),
                "decisions_completed": len(evidence),
                "timeouts": worker.timeouts if worker is not None else 0}
    finally:
        if worker is not None:
            worker.close()
            if output is not None:
                tail = worker.diagnostic_tail()
                if tail:
                    (output / f"{scenario.id}.{arm}.{repetition}.worker.log").write_text(
                        tail, encoding="utf-8")


def compare(rows: dict[str, list[dict]], repeat: int) -> dict:
    """Paired ranking comparisons, no invented probabilities or pooled seeds."""
    completed = {arm: all(row["status"] == "completed" for row in runs) and len(runs) == repeat
                 for arm, runs in rows.items()}
    repeatable = {
        arm: (len({(r["result"]["state_sha256"], r["result"]["replay_sha256"])
                    for r in runs}) == 1 if completed[arm] and repeat >= 2 else None)
        for arm, runs in rows.items()
    }
    trace_repeatable = {
        arm: (len({r["agent_evidence"]["decision_identity"] for r in runs}) == 1
              if completed[arm] and repeat >= 2 else None)
        for arm, runs in rows.items() if arm in SLAI_ARMS
    }
    comparisons = {}
    for agent in SLAI_ARMS:
        if agent not in rows:
            continue
        against = tuple(BASELINES) + (("slai-reasoning",) if agent == "slai-full" else ())
        for baseline in against:
            if baseline not in rows:
                continue
            if not (completed[agent] and completed[baseline]):
                comparisons[f"{agent}_vs_{baseline}"] = {"status": "incomplete"}
                continue
            pairs = zip(rows[agent], rows[baseline], strict=True)
            wins = ties = losses = 0
            for left, right in pairs:
                a, b = tuple(left["result"]["ranking"]), tuple(right["result"]["ranking"])
                if a > b:
                    wins += 1
                elif a == b:
                    ties += 1
                else:
                    losses += 1
            comparisons[f"{agent}_vs_{baseline}"] = {"status": "completed", "wins": wins,
                                                        "ties": ties, "losses": losses}
    return {"completed": completed, "repeatable": repeatable,
            "agent_trace_repeatable": trace_repeatable, "paired_rankings": comparisons,
            "scope": "Repeated deterministic scenarios are not independent statistical samples."}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--scenario", action="append", help="Repeat to compare multiple frozen scenarios")
    parser.add_argument("--config", type=Path, help="Independent scenario catalog for holdout experiments")
    parser.add_argument("--arm", action="append", choices=ARMS)
    parser.add_argument("--repeat", type=int, default=2)
    parser.add_argument("--slai-python", type=Path)
    parser.add_argument("--slai-checkout", type=Path)
    parser.add_argument("--startup-timeout", type=float, default=120)
    parser.add_argument("--decision-timeout", type=float, default=30)
    parser.add_argument("--output", type=Path, help="New private directory for actual replays and diagnostics")
    parser.add_argument("--qualify", action="store_true",
                        help="Require all arms, repeated verified replays and three held-out advanced trials")
    parser.add_argument("--holdout-seed", action="append", type=int,
                        help="Generate variants of each selected advanced scenario (defaults frozen for --qualify)")
    parser.add_argument("--require-improvement", action="store_true",
                        help="Require full SLAI to outrank naive and forecast-only on every selected advanced scenario")
    args = parser.parse_args(argv)
    arms = tuple(dict.fromkeys(args.arm or ARMS))
    scenarios = tuple(dict.fromkeys(args.scenario or ("kappa-01", "kappa-02")))
    if not 1 <= args.repeat <= 20 or not 1 <= len(scenarios) <= 100:
        parser.error("Use 1–20 repetitions and 1–100 scenarios.")
    if any(arm in SLAI_ARMS for arm in arms) and not (args.slai_python and args.slai_checkout):
        parser.error("SLAI arms require --slai-python and --slai-checkout.")
    if any(not 0 < value <= 600 for value in (args.startup_timeout, args.decision_timeout)):
        parser.error("Timeouts must be in (0, 600] seconds.")
    if args.qualify and (set(arms) != set(ARMS) or args.repeat < 2):
        parser.error("--qualify requires every arm and at least two repetitions.")
    if args.require_improvement and not {"slai-full", "highest-strain", "forecast-only"} <= set(arms):
        parser.error("Improvement gate requires slai-full, highest-strain and forecast-only.")
    catalog = [load_scenario(s, args.config) for s in scenarios]
    seeds = tuple(dict.fromkeys(args.holdout_seed or (HOLDOUT_SEEDS if args.qualify else ())))
    if len(seeds) > 20 or any(not 1 <= seed <= 2**31 - 1 for seed in seeds):
        parser.error("Use at most 20 positive 31-bit holdout seeds.")
    variants = [holdout_variant(s, seed) for s in catalog
                if s.qualification_profile == "advanced" for seed in seeds]
    holdout_ids = {s.id for s in variants}
    if len(holdout_ids) != len(variants) or holdout_ids.intersection(s.id for s in catalog):
        parser.error("Holdout identifiers collide.")
    if args.qualify and len(variants) < 3:
        parser.error("--qualify requires at least three generated advanced trials.")
    catalog.extend(variants)
    if len(catalog) > 100:
        parser.error("The full catalog including holdouts may contain at most 100 scenarios.")
    if args.require_improvement and not any(s.qualification_profile == "advanced" for s in catalog):
        parser.error("Improvement gate requires at least one advanced scenario.")
    if args.output is not None:
        args.output.mkdir(mode=0o700, parents=False, exist_ok=False)
    results = []
    for scenario in catalog:
        rows = {arm: [run_arm(scenario, arm, python=args.slai_python, checkout=args.slai_checkout,
                              startup_timeout=args.startup_timeout, decision_timeout=args.decision_timeout,
                              output=args.output, repetition=i)
                      for i in range(1, args.repeat + 1)] for arm in arms}
        comparison = compare(rows, args.repeat)
        results.append({"scenario": scenario.id, "scenario_sha256": scenario_digest(scenario),
                        "qualification_profile": scenario.qualification_profile,
                        "heldout": scenario.id in holdout_ids,
                        "arms": rows, "comparison": comparison})
    complete = all(all(s["comparison"]["completed"].values()) for s in results)
    repeatable = all(value is True for s in results for value in s["comparison"]["repeatable"].values())
    advanced = [s for s in results if s["qualification_profile"] == "advanced"]
    improved = bool(advanced) and all(
        all(s["comparison"]["paired_rankings"].get("slai-full_vs_" + arm, {}).get("wins") == args.repeat
            for arm in ("highest-strain", "forecast-only"))
        for s in advanced
    )
    heldout = [s for s in results if s["heldout"]]
    trace_repeatable = all(value is True for s in results
                           for value in s["comparison"]["agent_trace_repeatable"].values())
    naive_improvement = len(heldout) >= 3 and all(
        s["comparison"]["paired_rankings"].get("slai-full_vs_highest-strain", {}).get("wins") == args.repeat
        for s in heldout)
    heldout_victory = any(row.get("result", {}).get("outcome") == "victory"
                         for s in heldout for row in s["arms"].get("slai-full", ()))
    actual_revisions = sorted({row["agent_evidence"]["slai_revision"]
                               for s in results for runs in s["arms"].values() for row in runs
                               if "agent_evidence" in row})
    checks = {"all_arms": set(arms) == set(ARMS),
              "all_completed": complete, "all_repeated_identically": repeatable,
              "agent_trace_repeatable": trace_repeatable, "single_executed_slai_revision": len(actual_revisions) == 1,
              "three_distinct_holdout_digests": len({s["scenario_sha256"] for s in heldout}) >= 3,
              "heldout_naive_improvement": naive_improvement, "heldout_slai_victory": heldout_victory}
    qualified = all(checks.values())
    report = {"benchmark_version": 3, "rules_version": RULES_VERSION, "schema_version": SCHEMA_VERSION,
              "reviewed_latest_slai_revision": SLAI_REVISION,
              "executed_slai_revisions": actual_revisions,
              "python": platform.python_version(), "system": platform.system(),
              "repeat": args.repeat, "all_completed": complete, "all_repeated_identically": repeatable,
              "advanced_strict_improvement_observed": improved,
              "holdout_version": HOLDOUT_VERSION, "holdout_seeds": list(seeds),
              "qualification": {"status": "pass" if qualified else "fail", "checks": checks},
              "scenarios": results,
              "scope": "Exact frozen scenarios only; no training or generalization claim."}
    raw = json.dumps(report, ensure_ascii=False, indent=2, allow_nan=False)
    if args.output is not None:
        (args.output / "report.json").write_text(raw + "\n", encoding="utf-8")
    print(raw)
    return 0 if (complete and (not args.qualify or qualified)
                 and (not args.require_improvement or (repeatable and improved))) else 2


if __name__ == "__main__":
    raise SystemExit(main())
