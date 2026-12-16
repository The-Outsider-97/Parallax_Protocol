"""Real engine/controller search tests; no external agent simulation."""
from __future__ import annotations

from dataclasses import replace
import unittest

from controllers.base import decide
from controllers.search import candidate_pool, forecast_only, select, MAX_CANDIDATES, intent_matches
from controllers.slai import public_features
from core.actions import validate_batch
from core.observation import observe
from core.rules import new_game
from core.scenario import load_scenario
from core.state import Action, scenario_digest
from services.controller_evaluation import HOLDOUT_SEEDS, holdout_variant
from services.forecast import forecast, forecast_many
from utils.pp_errors import InvalidActionError


class ControllerEngineTests(unittest.TestCase):
    def test_candidate_pool_and_shared_forecast(self):
        obs = observe(new_game(load_scenario("kappa-02")))
        pool = candidate_pool(obs)
        self.assertIn((), pool)
        self.assertGreater(len(pool), 1)
        self.assertLessEqual(len(pool), MAX_CANDIDATES)
        self.assertEqual(len(pool), len(set(pool)))
        self.assertEqual(pool, candidate_pool(obs))
        for actions in pool:
            self.assertEqual(validate_batch(obs, actions).actions, actions)
        selected = pool[:4]
        many = forecast_many(obs, selected, horizon=2, max_hypotheses=8)
        self.assertEqual(many, tuple(forecast(obs, a, horizon=2, max_hypotheses=8) for a in selected))
        self.assertEqual(decide(forecast_only, obs), select(obs, pool).actions)
        with self.assertRaises(InvalidActionError):
            decide(lambda o: [Action("stabilize", "A2")], obs)

    def test_intent_metric_matches_operation_family(self):
        actions = (Action("stabilize", "A2"), Action("audit", "A2"))
        self.assertEqual(intent_matches(actions, "maintain"), 1)
        self.assertEqual(intent_matches(actions, "investigate"), 1)
        self.assertEqual(intent_matches(actions, "support"), 0)
        self.assertEqual(intent_matches(actions, "hold"), 0)
        self.assertEqual(intent_matches((), "hold"), 1)

    def test_hidden_events_do_not_change_public_features_or_search(self):
        scenario = load_scenario("kappa-01")
        alt = replace(scenario, events=tuple(replace(e, amount=e.amount + 1)
                      if e.id == "cascade-pulse" else e for e in scenario.events))
        a, b = observe(new_game(scenario)), observe(new_game(alt))
        self.assertEqual(a, b)
        pool = candidate_pool(a)
        self.assertEqual(pool, candidate_pool(b))
        self.assertEqual(public_features(a, pool), public_features(b, pool))
        self.assertEqual(select(a, pool), select(b, pool))

    def test_holdouts_are_distinct_frozen_and_reproducible(self):
        base = load_scenario("kappa-02")
        variants = [holdout_variant(base, seed) for seed in HOLDOUT_SEEDS]
        self.assertEqual(len({scenario_digest(s) for s in variants}), len(HOLDOUT_SEEDS))
        for seed, variant in zip(HOLDOUT_SEEDS, variants, strict=True):
            self.assertEqual(variant, holdout_variant(base, seed))
            self.assertEqual(variant.initial_workload, base.initial_workload)
            self.assertEqual(variant.demand, base.demand)
            self.assertEqual(variant.trunks, base.trunks)
            self.assertEqual(variant.qualification_profile, "advanced")
            self.assertEqual(new_game(variant).phase, "planning")
            self.assertNotEqual(variant.relays, base.relays)


if __name__ == "__main__":
    unittest.main()
