"""Trusted offline evaluation of observation-only deterministic reference policies.

Uses the actual engine and verified replay; no rule copies, hidden-state
oracle, random policy, learned model, or silent fallback. In-process Python
callables are trusted code, not a sandbox for third-party controllers.
"""
from __future__ import annotations

import argparse
from collections import Counter
from dataclasses import dataclass
import hashlib
import json
from pathlib import Path
import platform
from statistics import median
import tempfile
from time import perf_counter_ns

from controllers.base import Policy, decide
from core.actions import legal_intents, validate_batch
from core.observation import Observation, observe
from core.rules import begin_round, commit_batch, new_game, ranking_key, resolve_round, terminal_debrief
from core.scenario import load_scenario
from core.state import Action, GameState, Resources, Scenario, RULES_VERSION, SCHEMA_VERSION, scenario_digest, to_primitive
from services.forecast import forecast
from services.replay import build_replay, restore_replay
from utils.pp_errors import InvalidActionError, ReplayIntegrityError, ResourceConflictError, StateInvariantError
from utils.pp_helpers import canonical_json_bytes


# Public re-exports preserve callers of the historical evaluation API.
from controllers.npc import (
    POLICIES, POLICY_VERSION, STRESS_POLICIES, LOOKAHEAD_HORIZON,
    LOOKAHEAD_HYPOTHESES, LOOKAHEAD_NODES, LOOKAHEAD_SINGLE_LIMIT,
    idle, reactive, preventive, workload, diplomacy, combined, lookahead,
    highest_strain, investigative, reserve_only, negotiate_only, shed_only,
)

@dataclass(frozen=True)
class Evaluation:
    scenario_id: str
    scenario_sha256: str
    qualification_profile: str
    rules_version: str
    schema_version: int
    policy_id: str
    policy_version: str
    outcome: str
    completed_rounds: int
    objective_status: tuple[str, ...]
    ranking: tuple[int, ...]
    stability: int
    cumulative_service: int
    total_scheduled_demand: int
    completed_demand: int
    completed_delivered: int
    offline: int
    faction_trust: tuple[tuple[str, int], ...]
    gross_spent: Resources
    final_resources: Resources
    regenerated: Resources
    reserve_energy_credited: int
    peak_offline: int
    service_shortfall_rounds: int
    action_counts: tuple[tuple[str, int], ...]
    action_status_counts: tuple[tuple[str, str, int], ...]
    passes: int
    added: int
    withdrawn: int
    shed: int
    unserved: int
    state_sha256: str
    replay_sha256: str


@dataclass(frozen=True)
class Run:
    result: Evaluation
    replay: bytes
    # Deliberately separate from deterministic evaluation identity.
    timings_ns: tuple[tuple[str, int], ...]


def _terminal_report(state: GameState, replay: bytes, *, policy_id: str,
                     policy_version: str) -> Evaluation:
    """One report projection for evaluation and qualification revalidation."""
    if state.phase != "terminal":
        raise StateInvariantError("Evaluation report requires a terminal mission.")
    scenario = state.scenario
    debrief = terminal_debrief(state)
    counts = Counter(item.action.kind for h in state.history for item in h.actions)
    statuses = Counter((item.action.kind, item.status) for h in state.history for item in h.actions)
    regenerated = Resources(
        sum(h.income.energy for h in state.history),
        sum(h.income.bandwidth for h in state.history),
        sum(h.income.credits for h in state.history),
    )
    return Evaluation(
        scenario.id, scenario_digest(scenario), scenario.qualification_profile, RULES_VERSION, SCHEMA_VERSION,
        policy_id, policy_version, state.outcome, state.last_completed,
        debrief["objectives"], ranking_key(state), debrief["stability"], state.cumulative_service,
        sum(scenario.demand), sum(h.demand for h in state.history), sum(h.delivered for h in state.history),
        sum(r.offline for r in state.relays), tuple((f.id, f.trust) for f in state.factions),
        state.gross_spent, state.resources, regenerated,
        sum(h.start_effects.reserve_credited for h in state.history),
        max([sum(r.offline for r in scenario.relays), *(h.offline for h in state.history)]),
        sum(h.delivered < h.demand for h in state.history), tuple(sorted(counts.items())),
        tuple((kind, status, count) for (kind, status), count in sorted(statuses.items())),
        sum(not h.actions for h in state.history), state.added, state.withdrawn,
        state.shed, state.unserved, debrief["state_digest"], hashlib.sha256(replay).hexdigest(),
    )


def evaluate(scenario: Scenario, policy: Policy, *, policy_id: str,
             policy_version: str, profile: bool = False) -> Run:
    """Run a finite real mission; reject invalid policy output without fallback."""
    if (type(policy_id) is not str or not policy_id or type(policy_version) is not str
            or not policy_version or not callable(policy)):
        raise ValueError("An explicit policy identity, version and callable are required.")
    timing: Counter[str] = Counter()

    def measured(stage, fn, *args):
        if not profile:
            return fn(*args)
        start = perf_counter_ns()
        try:
            return fn(*args)
        finally:
            timing[stage] += perf_counter_ns() - start

    state = measured("initialize", new_game, scenario)
    while state.phase == "planning":
        observation = measured("observe", observe, state)
        actions = measured("policy", decide, policy, observation)
        locked = measured("commit", commit_batch, state, actions)
        state = measured("resolve", resolve_round, state, locked)
        if state.phase == "review":
            state = measured("advance", begin_round, state)
    if state.phase != "terminal":
        raise StateInvariantError("Evaluation ended outside the terminal phase.")
    replay = measured("replay_build", build_replay, state)
    if measured("replay_restore", restore_replay, replay) != state:
        raise StateInvariantError("Evaluation replay does not restore the terminal state.")
    report = _terminal_report(state, replay, policy_id=policy_id, policy_version=policy_version)
    return Run(report, replay, tuple(sorted(timing.items())))


def profile_storage(scenario: Scenario, policy: Policy, *, config_path: Path | None,
                    expected: Run) -> dict[str, int]:
    """Qualify actual local persistence against the same headless replay.

    Fresh private SQLite directory, actual app lifecycle, independent restart
    after the first commit, actual storage audit and export. Not HTTP latency.
    """
    from applications.tools.validation import new_id
    from app.runtime import ParallaxApplication

    timing: Counter[str] = Counter()

    def measured(stage, fn, *args, **kwargs):
        start = perf_counter_ns()
        try:
            return fn(*args, **kwargs)
        finally:
            timing[stage] += perf_counter_ns() - start

    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory) / "data"
        app = measured("startup", ParallaxApplication, data_dir=root, config_path=config_path)
        try:
            receipt = measured("create", app.create, new_id(), scenario.id)
            mid = receipt.match_id
            restarted = False
            while receipt.phase != "terminal":
                view = measured("view", app.view, mid)
                actions = measured("policy", policy, view.observation)
                batch = validate_batch(view.observation, actions)
                if not restarted:
                    projected = measured("forecast", app.project, mid, view.revision,
                                         view.observation_token, to_primitive(batch.actions),
                                         horizon=LOOKAHEAD_HORIZON,
                                         max_hypotheses=LOOKAHEAD_HYPOTHESES,
                                         node_budget=LOOKAHEAD_NODES)
                    if projected["revision"] != view.revision or projected["observation_token"] != view.observation_token:
                        raise StateInvariantError("Storage benchmark forecast lost its observation binding.")
                locked = measured("commit", app.mutate, mid, new_id(), "commit", view.revision,
                                  token=view.observation_token, actions=to_primitive(batch.actions))
                if not restarted:
                    measured("close", app.close)
                    app = measured("restart", ParallaxApplication, data_dir=root, config_path=config_path)
                    resumed = measured("view", app.view, mid)
                    if (not resumed.committed or resumed.revision != locked.revision
                            or resumed.committed_actions != batch.actions
                            or resumed.observation != view.observation):
                        raise StateInvariantError("Benchmark lost a committed batch during restart.")
                    restarted = True
                receipt = measured("resolve", app.mutate, mid, new_id(), "resolve", locked.revision)
                if receipt.phase == "review":
                    receipt = measured("advance", app.mutate, mid, new_id(), "advance", receipt.revision)
            raw = measured("export", app.export_replay, mid)
            if raw != expected.replay:
                raise StateInvariantError("Persistent and headless mission replays differ.")
            audit = measured("audit", app.check_storage)
            if audit != {"missions": 1, "receipts": 3 * expected.result.completed_rounds}:
                raise StateInvariantError("Unexpected persistent evaluation command inventory.")
        finally:
            measured("close", app.close)
    return dict(sorted(timing.items()))


def profile_primitives(scenario: Scenario, *, repeat: int, memory: bool = False) -> dict:
    """Independent initial-snapshot microbenchmarks, with memory measured separately."""
    import tracemalloc

    state = new_game(scenario)
    obs = observe(state)
    cases = (
        ("observation", lambda: observe(state)),
        ("serialization", lambda: canonical_json_bytes(to_primitive(obs))),
        ("legal_intents", lambda: legal_intents(obs)),
        ("forecast", lambda: forecast(obs, horizon=LOOKAHEAD_HORIZON,
                                     max_hypotheses=LOOKAHEAD_HYPOTHESES,
                                     node_budget=LOOKAHEAD_NODES)),
    )
    result = {}
    for name, operation in cases:
        # Warm up once, then measure independent calls. Do not mix allocation
        # tracing overhead with wall-clock timings.
        reference = operation()
        durations = []
        for _ in range(repeat):
            start = perf_counter_ns()
            value = operation()
            durations.append(perf_counter_ns() - start)
            if value != reference:
                raise StateInvariantError("Primitive benchmark output diverged.")
        entry = {"samples_ns": durations, "median_ns": median(durations)}
        if name == "forecast":
            entry["search_nodes"] = reference.search_nodes
            entry["hypothesis_count"] = reference.hypothesis_count
            entry["exhaustive_current_snapshot"] = reference.exhaustive_current_snapshot
        if memory:
            if tracemalloc.is_tracing():
                raise RuntimeError("Memory benchmark requires exclusive tracemalloc ownership.")
            tracemalloc.start()
            try:
                value = operation()
                _, peak = tracemalloc.get_traced_memory()
            finally:
                tracemalloc.stop()
            if value != reference:
                raise StateInvariantError("Memory benchmark output diverged.")
            entry["peak_traced_python_bytes"] = peak
        result[name] = entry
    return result


@dataclass(frozen=True)
class RepeatedRun:
    """Trusted evaluator evidence, not an externally authenticated artifact."""
    first: Run
    fingerprints: tuple[tuple[str, str], ...]
    timings: tuple[tuple[tuple[str, int], ...], ...]


def evaluate_repeated(scenario: Scenario, policy: Policy, *, policy_id: str,
                      policy_version: str, repeat: int, profile: bool = False) -> RepeatedRun:
    """Execute every repetition; compare full metrics and exact replay bytes."""
    if type(repeat) is not int or not 1 <= repeat <= 20:
        raise ValueError("Repetition count must be 1–20.")
    first = evaluate(scenario, policy, policy_id=policy_id, policy_version=policy_version, profile=profile)
    fingerprints = [(first.result.state_sha256, first.result.replay_sha256)]
    timings = [first.timings_ns]
    for _ in range(1, repeat):
        other = evaluate(scenario, policy, policy_id=policy_id, policy_version=policy_version, profile=profile)
        if other.result != first.result or other.replay != first.replay:
            raise StateInvariantError("Repeated reference-policy evaluation diverged.")
        fingerprints.append((other.result.state_sha256, other.result.replay_sha256))
        timings.append(other.timings_ns)
    return RepeatedRun(first, tuple(fingerprints), tuple(timings))


def summarize(runs: tuple[Evaluation, ...]) -> dict:
    """Descriptive same-scenario diagnostics, never statistical certification."""
    if not runs or len({(r.scenario_sha256, r.qualification_profile, r.rules_version, r.schema_version) for r in runs}) != 1:
        raise ValueError("Compare only nonempty runs of an identical frozen scenario.")
    ids = [r.policy_id for r in runs]
    if len(set(ids)) != len(ids):
        raise ValueError("Duplicate policy identity in evaluation summary.")
    best = max(r.ranking for r in runs)
    counts: Counter[str] = Counter()
    for r in runs:
        counts.update(dict(r.action_counts))
    return {
        "victorious_policies": sorted(r.policy_id for r in runs if r.outcome == "victory"),
        "collapsed_policies": sorted(r.policy_id for r in runs if r.outcome == "collapse"),
        "highest_ranked_policies": sorted(r.policy_id for r in runs if r.ranking == best),
        "accepted_action_counts": dict(sorted(counts.items())),
        "observed_victory": any(r.outcome == "victory" for r in runs),
        "scope": "Only evaluated policies on this exact scenario; no proof of impossibility or general balance.",
    }


def _report_matches_replay(item: RepeatedRun) -> bool:
    """Reconstruct evidence instead of trusting reported victory/action counts."""
    run = item.first
    try:
        if hashlib.sha256(run.replay).hexdigest() != run.result.replay_sha256:
            return False
        state = restore_replay(run.replay)
        expected = _terminal_report(state, run.replay, policy_id=run.result.policy_id,
                                    policy_version=run.result.policy_version)
        return expected == run.result
    except (ReplayIntegrityError, StateInvariantError):
        return False


def qualification(evidence: tuple[RepeatedRun, ...]) -> dict:
    """Conservative gate over actual in-process repetition evidence.

    Not an authenticated external certificate or proof of general balance.
    """
    runs = tuple(item.first.result for item in evidence)
    summary = summarize(runs)
    required = {name for name, _ in POLICIES + STRESS_POLICIES}
    complete = {r.policy_id for r in runs} == required
    reference = {name for name, _ in POLICIES if name not in ("idle", "highest-strain")}
    stress = {name for name, _ in STRESS_POLICIES}
    victorious = set(summary["victorious_policies"])
    profile = runs[0].qualification_profile
    investigation_victors = sorted(
        r.policy_id for r in runs
        if r.outcome == "victory" and r.policy_id in reference
        and any(kind in ("audit", "reroute") and status in ("applied", "partial")
                and count > 0 for kind, status, count in r.action_status_counts)
    )
    checks = {
        "recognized_qualification_profile": profile in ("tutorial", "advanced"),
        "current_rules_and_schema": all(r.rules_version == RULES_VERSION
                                         and r.schema_version == SCHEMA_VERSION for r in runs),
        "complete_policy_portfolio": complete,
        "reference_policy_version": all(r.policy_version == POLICY_VERSION for r in runs),
        "report_matches_verified_replay": all(_report_matches_replay(item) for item in evidence),
        "repeated_replay_evidence": all(
            2 <= len(item.fingerprints) <= 20 and len(item.timings) == len(item.fingerprints)
            and hashlib.sha256(item.first.replay).hexdigest() == item.first.result.replay_sha256
            and all(pair == (item.first.result.state_sha256, item.first.result.replay_sha256)
                    for pair in item.fingerprints)
            for item in evidence
        ),
        "observation_only_reference_victory": bool(victorious & reference),
        "idle_does_not_win": "idle" not in victorious,
        "no_single_mechanic_stress_victory": not bool(victorious & stress),
    }
    if profile == "advanced":
        checks["naive_highest_strain_does_not_win"] = "highest-strain" not in victorious
        checks["investigative_reference_victory"] = bool(investigation_victors)
    return {
        "qualification_profile": profile,
        "investigation_victors": investigation_victors,
        "status": "pass" if all(checks.values()) else "fail",
        "checks": checks,
        "winning_reference_policies": sorted(victorious & reference),
        "stress_victories_requiring_review": sorted(victorious & stress),
        "scope": "Portfolio-specific gate only; not optimality, human fairness or security certification.",
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--scenario", default="kappa-01")
    parser.add_argument("--config", type=Path)
    parser.add_argument("--policy", choices=("all", *(name for name, _ in POLICIES + STRESS_POLICIES)), default="all")
    parser.add_argument("--stress", action="store_true", help="Include three single-mechanic abuse diagnostics with all reference policies")
    parser.add_argument("--qualify", action="store_true", help="Require repeated full-portfolio evidence and a reference victory; exit 2 if gate fails")
    parser.add_argument("--repeat", type=int, default=2)
    parser.add_argument("--profile", action="store_true", help="Collect wall-clock stage durations")
    parser.add_argument("--storage", action="store_true", help="Also profile real SQLite application/restart")
    parser.add_argument("--memory", action="store_true", help="Trace Python allocations in separate primitive measurements (requires --profile)")
    parser.add_argument("--output", type=Path, help="New directory for private replays and report")
    args = parser.parse_args(argv)
    if not 1 <= args.repeat <= 20:
        parser.error("--repeat must be 1–20")
    if args.qualify and (args.policy != "all" or args.repeat < 2):
        parser.error("--qualify requires --policy all and at least two repeats")
    if args.qualify:
        args.stress = True
    if args.memory and not args.profile:
        parser.error("--memory requires --profile")
    if args.output is not None and args.output.exists():
        parser.error("--output must not already exist")
    scenario = load_scenario(args.scenario, args.config)
    entries = []
    results = []
    evidence = []
    replays = {}
    selected = POLICIES + STRESS_POLICIES if args.stress or args.policy != "all" else POLICIES
    for name, policy in selected:
        if args.policy not in ("all", name):
            continue
        repeated = evaluate_repeated(scenario, policy, policy_id=name, policy_version=POLICY_VERSION,
                                     repeat=args.repeat, profile=args.profile)
        first = repeated.first
        samples = [dict(sample) for sample in repeated.timings]
        row = {"result": to_primitive(first.result), "repeat_count": len(repeated.fingerprints),
               "repeat_evidence": [{"state_sha256": state, "replay_sha256": replay}
                                   for state, replay in repeated.fingerprints]}
        evidence.append(repeated)
        if args.profile:
            row["engine_timings_ns"] = {stage: {"samples": [s[stage] for s in samples],
                                               "median": median(s[stage] for s in samples)}
                                        for stage in samples[0]}
        if args.storage:
            row["storage_timings_ns"] = profile_storage(scenario, policy, config_path=args.config, expected=first)
        entries.append(row)
        results.append(first.result)
        replays[name] = first.replay
    report = {"evaluation_version": 2, "policy_version": POLICY_VERSION,
              "lookahead": {"horizon": LOOKAHEAD_HORIZON, "hypotheses": LOOKAHEAD_HYPOTHESES,
                            "nodes": LOOKAHEAD_NODES, "single_limit": LOOKAHEAD_SINGLE_LIMIT},
              "runs": entries, "summary": summarize(tuple(results))}
    if args.qualify:
        report["qualification"] = qualification(tuple(evidence))
    if args.profile or args.storage:
        report["measurement_environment"] = {
            "python": platform.python_version(), "system": platform.system(),
            "machine": platform.machine(), "relay_count": len(scenario.relays),
            "trunk_count": len(scenario.trunks), "rounds": scenario.rounds,
        }
    if args.profile:
        report["initial_snapshot_benchmarks"] = profile_primitives(
            scenario, repeat=args.repeat, memory=args.memory
        )
    output = json.dumps(report, ensure_ascii=False, indent=2, allow_nan=False)
    if args.output is not None:
        # Private terminal replays contain hidden scenario data. The caller
        # owns Windows ACLs and must not serve or publish this directory.
        args.output.mkdir(mode=0o700, parents=False, exist_ok=False)
        for name, raw in replays.items():
            (args.output / (name + ".replay.json")).write_bytes(raw)
        (args.output / "report.json").write_text(output + "\n", encoding="utf-8")
    print(output)
    return 2 if args.qualify and report["qualification"]["status"] != "pass" else 0


if __name__ == "__main__":
    raise SystemExit(main())
