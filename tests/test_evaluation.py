"""Real reference policy evaluation, replay provenance and profiling regressions."""
from __future__ import annotations

from collections import Counter
from contextlib import redirect_stdout
from dataclasses import replace
import hashlib
import io
import json
from pathlib import Path
import tempfile
import unittest

from core.actions import validate_batch
from core.observation import Observation, observe
from core.rules import new_game, ranking_key
from core.scenario import load_scenario
from core.state import Action, scenario_digest
from services.evaluation import (
    POLICIES, POLICY_VERSION, STRESS_POLICIES, evaluate, evaluate_repeated, idle, main,
    profile_primitives, profile_storage, qualification, summarize,
)
from services.replay import restore_replay
from utils.pp_errors import InvalidActionError


class EvaluationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.scenario = load_scenario("kappa-01")

    def test_reference_and_stress_policies_reproduce_verified_terminal_replays(self):
        results = []
        evidence = []
        for name, policy in POLICIES + STRESS_POLICIES:
            with self.subTest(policy=name):
                repeated = evaluate_repeated(self.scenario, policy, policy_id=name,
                                             policy_version=POLICY_VERSION, repeat=2)
                run = repeated.first
                evidence.append(repeated)
                self.assertEqual(len(repeated.fingerprints), 2)
                self.assertEqual(repeated.fingerprints[0], repeated.fingerprints[1])
                state = restore_replay(run.replay)
                result = run.result
                self.assertEqual(state.phase, "terminal")
                self.assertEqual(result.outcome, state.outcome)
                self.assertEqual(result.completed_rounds, state.last_completed)
                self.assertEqual(result.scenario_sha256, scenario_digest(self.scenario))
                self.assertEqual(result.replay_sha256, hashlib.sha256(run.replay).hexdigest())
                self.assertEqual(result.ranking, ranking_key(state))
                self.assertEqual(dict(result.action_counts),
                                 Counter(a.action.kind for h in state.history for a in h.actions))
                self.assertEqual(result.passes, sum(not h.actions for h in state.history))
                self.assertEqual(result.reserve_energy_credited,
                                 sum(h.start_effects.reserve_credited for h in state.history))
                from core.state import Resources
                self.assertEqual(self.scenario.resources.add(result.regenerated)
                                 .add(Resources(result.reserve_energy_credited, 0, 0))
                                 .subtract(result.gross_spent), result.final_resources)
                self.assertEqual(run.timings_ns, ())
                results.append(result)
        summary = summarize(tuple(results))
        self.assertEqual(summary["observed_victory"], any(r.outcome == "victory" for r in results))
        gate = qualification(tuple(evidence))
        self.assertEqual(gate["checks"]["complete_policy_portfolio"], True)
        self.assertEqual(gate["checks"]["repeated_replay_evidence"], True)
        self.assertEqual(gate["status"], "pass", gate)
        # A partial portfolio cannot qualify, even if its only policy wins.
        partial = qualification(tuple(evidence[:1]))
        self.assertEqual(partial["status"], "fail")
        self.assertFalse(partial["checks"]["complete_policy_portfolio"])
        truncated = replace(evidence[0], fingerprints=evidence[0].fingerprints[:1],
                            timings=evidence[0].timings[:1])
        self.assertFalse(qualification((truncated, *evidence[1:]))["checks"]["repeated_replay_evidence"])
        altered = replace(evidence[0], fingerprints=(evidence[0].fingerprints[0], ("0" * 64, "0" * 64)))
        self.assertFalse(qualification((altered, *evidence[1:]))["checks"]["repeated_replay_evidence"])
        tampered = replace(evidence[0], first=replace(evidence[0].first, replay=b"corrupt"))
        self.assertFalse(qualification((tampered, *evidence[1:]))["checks"]["repeated_replay_evidence"])
        self.assertFalse(qualification((tampered, *evidence[1:]))["checks"]["report_matches_verified_replay"])
        forged = replace(evidence[0], first=replace(evidence[0].first,
                         result=replace(evidence[0].first.result, outcome="victory")))
        self.assertFalse(qualification((forged, *evidence[1:]))["checks"]["report_matches_verified_replay"])
        self.assertEqual(summary["highest_ranked_policies"],
                         sorted(r.policy_id for r in results if r.ranking == max(x.ranking for x in results)))

    def test_advanced_scenario_requires_strategic_victory(self):
        scenario = load_scenario("kappa-02")
        self.assertEqual(scenario.qualification_profile, "advanced")
        evidence = tuple(evaluate_repeated(scenario, policy, policy_id=name,
                                           policy_version=POLICY_VERSION, repeat=2)
                         for name, policy in POLICIES + STRESS_POLICIES)
        results = {item.first.result.policy_id: item.first.result for item in evidence}
        naive = results["highest-strain"]
        self.assertNotEqual(naive.outcome, "victory")
        self.assertEqual(set(dict(naive.action_counts)), {"stabilize"})
        gate = qualification(evidence)
        self.assertTrue(gate["checks"]["naive_highest_strain_does_not_win"])
        self.assertTrue(gate["checks"]["investigative_reference_victory"], gate)
        self.assertEqual(gate["status"], "pass", gate)
        # Exercise the advanced gate against manipulated report metadata.
        stripped = tuple(replace(item, first=replace(item.first,
                         result=replace(item.first.result, action_status_counts=tuple(
                             x for x in item.first.result.action_status_counts
                             if x[0] not in ("audit", "reroute"))))) for item in evidence)
        rejected = qualification(stripped)
        self.assertFalse(rejected["checks"]["investigative_reference_victory"])
        self.assertFalse(rejected["checks"]["report_matches_verified_replay"])
        self.assertEqual(rejected["status"], "fail")

    def test_policy_receives_only_observation_and_invalid_action_fails(self):
        calls = []
        def invalid(obs):
            self.assertIs(type(obs), Observation)
            self.assertFalse(hasattr(obs, "scenario"))
            self.assertFalse(hasattr(obs.relays[0], "compromised"))
            calls.append(obs.round)
            return (Action("not-a-real-operation"),)
        with self.assertRaises(InvalidActionError):
            evaluate(self.scenario, invalid, policy_id="invalid", policy_version="test")
        self.assertEqual(calls, [1])

    def test_policies_cannot_distinguish_equal_public_observations(self):
        alternative = replace(self.scenario, relays=tuple(
            replace(r, strain=50, load=5, compromised=False) if r.id == "C4" else
            replace(r, strain=65, load=8, compromised=True) if r.id == "E2" else r
            for r in self.scenario.relays
        ), events=tuple(
            replace(e, amount=37) if e.id == "cascade-pulse" else e
            for e in self.scenario.events
        ))
        left, right = observe(new_game(self.scenario)), observe(new_game(alternative))
        self.assertEqual(left, right)
        self.assertNotEqual(scenario_digest(self.scenario), scenario_digest(alternative))
        for name, policy in POLICIES + STRESS_POLICIES:
            with self.subTest(policy=name):
                a, b = policy(left), policy(right)
                self.assertEqual(a, b)
                self.assertEqual(validate_batch(left, a), validate_batch(right, b))

    def test_profiling_is_separate_from_deterministic_identity(self):
        plain = evaluate(self.scenario, idle, policy_id="idle", policy_version=POLICY_VERSION)
        timed = evaluate(self.scenario, idle, policy_id="idle", policy_version=POLICY_VERSION, profile=True)
        self.assertEqual(plain.result, timed.result)
        self.assertEqual(plain.replay, timed.replay)
        stages = dict(timed.timings_ns)
        self.assertTrue({"initialize", "observe", "policy", "commit", "resolve",
                         "replay_build", "replay_restore"} <= set(stages))
        self.assertTrue(all(type(v) is int and v >= 0 for v in stages.values()))
        metrics = profile_primitives(self.scenario, repeat=2, memory=True)
        self.assertEqual(set(metrics), {"observation", "serialization", "legal_intents", "forecast"})
        for value in metrics.values():
            self.assertEqual(len(value["samples_ns"]), 2)
            self.assertGreaterEqual(value["peak_traced_python_bytes"], 0)
        self.assertGreater(metrics["forecast"]["hypothesis_count"], 0)

    def test_persistent_app_matches_headless_replay_after_restart(self):
        run = evaluate(self.scenario, idle, policy_id="idle", policy_version=POLICY_VERSION)
        metrics = profile_storage(self.scenario, idle, config_path=None, expected=run)
        self.assertTrue({"startup", "create", "view", "commit", "resolve", "restart",
                         "forecast", "audit", "export", "close"} <= set(metrics))

    def test_qualification_requires_complete_repeated_portfolio(self):
        for args in (["--qualify", "--policy", "idle"], ["--qualify", "--repeat", "1"]):
            with self.subTest(args=args), self.assertRaises(SystemExit) as exc:
                main(args)
            self.assertEqual(exc.exception.code, 2)

    def test_cli_writes_report_and_actual_private_replay(self):
        with tempfile.TemporaryDirectory() as root:
            out = Path(root) / "evaluation"
            stdout = io.StringIO()
            with redirect_stdout(stdout):
                status = main(["--policy", "idle", "--repeat", "2", "--output", str(out)])
            self.assertEqual(status, 0)
            report = json.loads((out / "report.json").read_text(encoding="utf-8"))
            self.assertEqual(report, json.loads(stdout.getvalue()))
            self.assertEqual(len(report["runs"]), 1)
            raw = (out / "idle.replay.json").read_bytes()
            result = report["runs"][0]["result"]
            self.assertEqual(result["replay_sha256"], hashlib.sha256(raw).hexdigest())
            self.assertEqual(restore_replay(raw).outcome, result["outcome"])
            self.assertNotIn("engine_timings_ns", report["runs"][0])
            self.assertEqual(report["runs"][0]["repeat_count"], 2)
            self.assertEqual(report["runs"][0]["repeat_evidence"], [
                {"state_sha256": result["state_sha256"], "replay_sha256": result["replay_sha256"]}
            ] * 2)


if __name__ == "__main__":
    unittest.main()
