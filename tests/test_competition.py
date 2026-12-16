"""Actual rules, durable pair storage and disclosure regressions; no fake agents."""
from pathlib import Path
import sqlite3
import tempfile
import unittest

from applications.tools.validation import new_id
from app.runtime import ParallaxApplication
from controllers.npc import investigative, idle
from core.observation import observe
from core.rules import compare_missions, new_game
from core.scenario import load_scenario
from core.state import RULES_VERSION, scenario_digest, to_primitive
from services.competition import ControllerRuntime, advance_pair, create_competition, public_view
from services.scenario_variants import competitive_variant, holdout_variant
from services.replay import restore_replay
from utils.pp_errors import (
    CheckpointIntegrityError, ControllerDependencyError, IdempotencyConflictError,
    MatchStateError, ObservationAccessError,
)


class CompetitionTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.app = ParallaxApplication(data_dir=self.root, max_matches=8)
        self.addCleanup(lambda: self.app.close())

    def restart(self):
        self.app.close()
        self.app = ParallaxApplication(data_dir=self.root, max_matches=8)

    def test_seed_variants_are_reproducible_and_public_seed_is_sealed(self):
        base = load_scenario("kappa-02")
        seeds = [f"{i:032x}" for i in range(1, 5)]
        variants = [competitive_variant(base, s) for s in seeds]
        self.assertEqual(len({scenario_digest(s) for s in variants}), len(seeds))
        for seed, variant in zip(seeds, variants, strict=True):
            self.assertEqual(variant, competitive_variant(base, seed))
            self.assertEqual((variant.id, variant.title, variant.demand, variant.trunks, variant.initial_workload),
                             (base.id, base.title, base.demand, base.trunks, base.initial_workload))
            self.assertEqual(new_game(variant).phase, "planning")
        self.assertGreater(len({tuple(e.round for e in s.events) for s in variants}), 1)
        self.assertEqual(holdout_variant(base, 1103), holdout_variant(base, 1103))
        pair = create_competition(new_id(), "PvN", base, ControllerRuntime())
        self.assertEqual(pair.left, pair.right)
        self.assertEqual(len(pair.seed), 32)
        view = public_view(pair)
        self.assertNotIn(pair.seed, str(view))
        self.assertNotIn("state_digest", str(view))
        self.assertIsNone(view["result"])
        self.assertEqual(set(view), {"match_id", "mode", "scenario_id", "revision", "status",
                                     "controllers", "human", "result"})

    def test_full_real_pvn_tie_restart_idempotency_and_replay(self):
        request = new_id()
        receipt = self.app.competition_create(request, "PvN", "kappa-02")
        self.assertEqual(self.app.competition_create(request, "PvN", "kappa-02"), receipt)
        mid = receipt["match_id"]
        with self.assertRaises(IdempotencyConflictError):
            self.app.competition_create(request, "PvN", "kappa-01")
        with self.assertRaises(ObservationAccessError):
            self.app.competition_replay(mid, "right")
        initial = self.app.competition_view(mid)
        forecast = self.app.competition_project(mid, 0, initial["human"]["observation_token"], [],
                                                horizon=1, max_hypotheses=8, node_budget=100000)
        self.assertEqual(forecast["revision"], 0)
        self.assertNotIn("seed", str(forecast))
        # Same real deterministic policy on both sides: exact tie by construction.
        for i in range(200):
            view = self.app.competition_view(mid)
            if view["status"] == "terminal":
                break
            self.assertIsNone(view["result"])
            pair = self.app._competitions.pair(mid)
            self.assertEqual(pair.left, pair.right)
            actions = to_primitive(investigative(observe(pair.left)))
            rid, token = new_id(), view["human"]["observation_token"]
            applied = self.app.competition_step(mid, rid, view["revision"], token, actions)
            self.assertEqual(self.app.competition_step(mid, rid, view["revision"], token, actions), applied)
            self.assertEqual(applied["revision"], i + 1)
            if i == 0:
                before = self.app.competition_view(mid)
                self.restart()
                self.assertEqual(self.app.competition_view(mid), before)
                self.assertEqual(self.app.competition_step(mid, rid, 0, token, actions), applied)
        result = self.app.competition_view(mid)
        self.assertEqual(result["status"], "terminal")
        self.assertEqual(result["result"]["winner"], "tie")
        a = self.app.competition_replay(mid, "left")
        b = self.app.competition_replay(mid, "right")
        self.assertEqual(a, b)
        self.assertEqual(compare_missions(restore_replay(a), restore_replay(b)), 0)
        self.assertEqual(self.app.competition_audit()["competitions"], 1)

    def test_reject_stale_invalid_and_canceled_commands_atomically(self):
        mid = self.app.competition_create(new_id(), "PvN", "kappa-01")["match_id"]
        original = self.app.competition_view(mid)
        token = original["human"]["observation_token"]
        for revision, candidate_token in ((1, token), (0, "0" * 64)):
            with self.assertRaises(MatchStateError):
                self.app.competition_step(mid, new_id(), revision, candidate_token, [])
        self.assertEqual(self.app.competition_view(mid), original)
        self.assertEqual(self.app.competition_audit()["competition_receipts"], 1)
        with self.assertRaises(ControllerDependencyError):
            self.app.competition_create(new_id(), "PvS", "kappa-01")
        self.assertEqual(self.app.competition_audit()["competitions"], 1)
        canceled = self.app.competition_cancel(mid, new_id(), 0)
        self.assertEqual(canceled["status"], "canceled")
        self.assertIsNone(self.app.competition_view(mid)["result"])
        self.assertIsNone(self.app.competition_view(mid)["human"])
        with self.assertRaises(ObservationAccessError):
            self.app.competition_replay(mid, "left")
        with self.assertRaises(MatchStateError):
            self.app.competition_step(mid, new_id(), 1, None, None)
        self.restart()
        self.assertEqual(self.app.competition_view(mid)["status"], "canceled")

    def test_opponent_actions_never_appear_in_active_view(self):
        scenario = load_scenario("kappa-01")
        pair = create_competition(new_id(), "PvN", scenario, ControllerRuntime())
        seen = 0
        while pair.status == "active":
            view = public_view(pair)
            self.assertIsNone(view["result"])
            self.assertNotIn("agent_evidence", view)
            self.assertNotIn("right", view)
            human = view["human"]
            playing = pair.left.phase == "planning"
            self.assertEqual(human["observation"], to_primitive(observe(pair.left)))
            pair = advance_pair(pair, pair.revision, human["observation_token"] if playing else None,
                                to_primitive(idle(observe(pair.left))) if playing else None, ControllerRuntime())
            seen += 1
            self.assertLessEqual(seen, scenario.rounds)
        self.assertIsNotNone(public_view(pair)["result"])
        self.assertEqual(public_view(pair)["result"]["winner"],
                         {1:"left", -1:"right", 0:"tie"}[compare_missions(pair.left, pair.right)])

    def test_corrupted_pair_is_not_restored(self):
        mid = self.app.competition_create(new_id(), "PvN", "kappa-01")["match_id"]
        self.app.close()
        path = self.root / RULES_VERSION / "competitions.sqlite3"
        with sqlite3.connect(path) as db:
            db.execute("UPDATE competitions SET digest=? WHERE id=?", ("0"*64, mid))
        self.restart()
        with self.assertRaises(CheckpointIntegrityError):
            self.app.competition_view(mid)
        with self.assertRaises(CheckpointIntegrityError):
            self.app.competition_audit()


if __name__ == "__main__":
    unittest.main()
