"""Forecast quality regressions using real observations and transitions."""
from __future__ import annotations

import unittest

from core.network import delivered_service
from core.observation import observe, readings
from core.rules import begin_round, commit_batch, new_game, resolve_round
from core.scenario import load_scenario
from services.evaluation import POLICIES
from services.forecast import build_hypotheses, forecast


class ForecastQualityTests(unittest.TestCase):
    def test_truncated_opening_sample_is_diverse_and_consistent(self):
        obs = observe(new_game(load_scenario("kappa-01")))
        sample = build_hypotheses(obs, max_hypotheses=32, node_budget=100000)
        self.assertFalse(sample.exhaustive)
        self.assertGreater(len(sample.states), 1)
        self.assertLessEqual(len(sample.states), 32)
        self.assertLessEqual(sample.examined, 100000)
        self.assertEqual(len(set(sample.states)), len(sample.states))
        self.assertEqual(sample, build_hypotheses(obs, max_hypotheses=32, node_budget=100000))
        self.assertEqual({r.compromised for state in sample.states for r in state if r.id == "C4"},
                         {False, True})
        expected = tuple((v.id, v.strain, v.load, v.verified) for v in obs.relays)
        for state in sample.states:
            self.assertEqual(sum(r.load for r in state), obs.assigned_meter)
            self.assertEqual(delivered_service(state, obs.tuning, obs.round), obs.delivered)
            self.assertEqual(tuple((r.id, r.strain, r.load, r.verified)
                                   for r in readings(state, obs.tuning, obs.round)), expected)

    def test_reference_turns_have_empirical_one_round_coverage(self):
        # Fixed tutorial regression, not a calibrated probability or guarantee.
        # The true next state is used only AFTER making an observation-only forecast.
        scenario = load_scenario("kappa-01")
        count = stability_hits = offline_hits = 0
        misses = []
        for name, policy in POLICIES:
            # Preserve the six-policy population from the independent review.
            if name not in {"idle", "reactive", "preventive", "workload", "diplomacy", "combined"}:
                continue
            state = new_game(scenario)
            while state.phase == "planning":
                obs = observe(state)
                batch = commit_batch(state, policy(obs))
                point = forecast(obs, batch.actions, horizon=1, max_hypotheses=32,
                                 node_budget=100000).points[0]
                state = resolve_round(state, batch)
                actual = state.history[-1]
                count += 1
                stability_ok = point.stability_range[0] <= actual.stability <= point.stability_range[1]
                offline_ok = point.offline_range[0] <= actual.offline <= point.offline_range[1]
                stability_hits += int(stability_ok)
                offline_hits += int(offline_ok)
                if not stability_ok or not offline_ok:
                    misses.append((name, actual.round, actual.stability, point.stability_range,
                                   actual.offline, point.offline_range))
                if state.phase == "review":
                    state = begin_round(state)
        self.assertGreaterEqual(count, 60)
        self.assertGreaterEqual(stability_hits * 100, count * 90, msg=str(misses))
        self.assertGreaterEqual(offline_hits * 100, count * 90, msg=str(misses))


if __name__ == "__main__":
    unittest.main()
