"""Explicit real-agent acceptance gate, never a simulated SLAI success.

Run with an actual clean reviewed checkout and its installed Python runtime:
python -m tests.controller_slai --slai-checkout PATH --slai-python PATH
"""
from __future__ import annotations

import argparse
import os
import signal
from dataclasses import replace
from pathlib import Path
import unittest

from controllers.base import decide
from controllers.search import candidate_pool, forecast_only
from controllers.slai import SLAIController, public_features
from core.observation import observe
from core.rules import new_game
from core.scenario import load_scenario
from core.state import state_digest
from services.controller_evaluation import main as benchmark_main, run_arm
from utils.pp_errors import ControllerExecutionError, ControllerTimeoutError


class RealAgentAcceptance(unittest.TestCase):
    python: Path
    checkout: Path

    def controller(self, mode="full"):
        return SLAIController(python=self.python, checkout=self.checkout, mode=mode)

    def test_complete_real_missions_in_both_modes(self):
        for name in ("kappa-01", "kappa-02"):
            scenario = load_scenario(name)
            for arm, count in (("slai-reasoning", 1), ("slai-full", 2)):
                with self.subTest(scenario=name, arm=arm):
                    row = run_arm(scenario, arm, python=self.python, checkout=self.checkout,
                                  startup_timeout=120, decision_timeout=30, output=None, repetition=1)
                    self.assertEqual(row["status"], "completed", row)
                    evidence = row["agent_evidence"]
                    self.assertEqual(evidence["decisions"], row["result"]["completed_rounds"])
                    self.assertGreater(evidence["decisions"], 0)
                    self.assertEqual(evidence["failures"], 0)
                    self.assertEqual(evidence["timeouts"], 0)
                    self.assertEqual(len(evidence["agent_calls"]), count)
                    self.assertTrue(all(v == evidence["decisions"] for v in evidence["agent_calls"].values()))
                    self.assertIn(row["result"]["outcome"], ("victory", "complete", "collapse"))

    def test_abrupt_real_worker_death_never_falls_back(self):
        state = new_game(load_scenario("kappa-01"))
        obs = observe(state)
        before = state_digest(state)
        with self.controller() as worker:
            decide(worker, obs)
            process = worker._transport.process  # inspect the actual child, not a mock
            process.kill()
            process.wait(timeout=5)
            with self.assertRaises(ControllerExecutionError):
                decide(worker, obs)
            self.assertEqual(worker.decisions, 1)
            self.assertEqual(worker.failures, 1)
            self.assertIsNone(worker.last_decision)
            self.assertEqual(state_digest(state), before)
            with self.assertRaises(ControllerExecutionError):
                worker.start()

    @unittest.skipUnless(os.name == "posix", "Real SIGSTOP fault injection requires POSIX")
    def test_stalled_real_worker_never_falls_back(self):
        state = new_game(load_scenario("kappa-01"))
        obs = observe(state)
        before = state_digest(state)
        with SLAIController(python=self.python, checkout=self.checkout, mode="full",
                            decision_timeout=5) as worker:
            decide(worker, obs)
            os.kill(worker._transport.process.pid, signal.SIGSTOP)
            with self.assertRaises(ControllerTimeoutError):
                decide(worker, obs)
            self.assertEqual(worker.decisions, 1)
            self.assertEqual(worker.failures, 1)
            self.assertEqual(worker.timeouts, 1)
            self.assertIsNone(worker.last_decision)
            self.assertEqual(state_digest(state), before)
            with self.assertRaises(ControllerExecutionError):
                worker.start()

    def test_equal_observations_and_unrevealed_events(self):
        scenario = load_scenario("kappa-01")
        modified = replace(scenario, events=tuple(
            replace(e, amount=e.amount + 1) if e.id == "cascade-pulse" else e
            for e in scenario.events))
        left, right = new_game(scenario), new_game(modified)
        self.assertNotEqual(state_digest(left), state_digest(right))
        a, b = observe(left), observe(right)
        self.assertEqual(a, b)
        self.assertEqual(candidate_pool(a), candidate_pool(b))
        self.assertEqual(public_features(a, candidate_pool(a)), public_features(b, candidate_pool(b)))
        self.assertEqual(forecast_only(a), forecast_only(b))
        for mode in ("reasoning", "full"):
            with self.subTest(mode=mode):
                with self.controller(mode) as worker:
                    first = decide(worker, a)
                    trace = worker.last_decision
                with self.controller(mode) as worker:
                    second = decide(worker, b)
                    other = worker.last_decision
                self.assertEqual(first, second)
                self.assertEqual((trace.intent, trace.targets, trace.conclusions),
                                 (other.intent, other.targets, other.conclusions))


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--slai-checkout", type=Path, required=True)
    parser.add_argument("--slai-python", type=Path, required=True)
    parser.add_argument("--qualify", action="store_true", help="Run the full repeated held-out benchmark after acceptance passes")
    parser.add_argument("--output", type=Path, help="New private benchmark report/replay directory (requires --qualify)")
    args = parser.parse_args(argv)
    if args.output is not None and not args.qualify:
        parser.error("--output requires --qualify")
    RealAgentAcceptance.checkout = args.slai_checkout
    RealAgentAcceptance.python = args.slai_python
    suite = unittest.defaultTestLoader.loadTestsFromTestCase(RealAgentAcceptance)
    if not unittest.TextTestRunner(verbosity=2).run(suite).wasSuccessful():
        return 2
    if not args.qualify:
        return 0
    command = ["--qualify", "--slai-checkout", str(args.slai_checkout),
               "--slai-python", str(args.slai_python)]
    if args.output is not None:
        command.extend(("--output", str(args.output)))
    return benchmark_main(command)


if __name__ == "__main__":
    raise SystemExit(main())
