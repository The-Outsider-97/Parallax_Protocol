"""Versioned core regression fixtures; exercises real resolver and shared SLAI loader.

Test scenarios are deliberately small perturbations of the validated shipped
scenario, not runtime fallback data. All test assertions use public or trusted
contracts as appropriate.
"""
from __future__ import annotations

import itertools
import unittest
from dataclasses import replace

from core.actions import apply_batch, operations, validate_batch
from core.network import complete_repairs, delivered_service
from core.economy import reserve_income
from core.observation import ghost_load_distortion, observation_digest
from core.rules import (
    begin_round, commit_batch, compare_missions, legal_intents, new_game,
    objectives, observe, ranking_key, resolve_round, step, RoundInput, resolve_dynamics,
)
from core.scenario import load_scenario, load_scenarios, parse_scenario, parse_tuning
from core.state import (
    Action, Event, Resources, ZERO, assert_invariants, classify_outcome, state_digest, to_primitive, true_stability,
)
from services.forecast import ForecastPoint, build_hypotheses, forecast, forecast_many
from services.match import MissionSession
from services.replay import build_debrief, build_replay, restore_replay
from utils.config_loader import load_global_config
from utils.pp_errors import (
    InvalidActionError, MatchStateError, ObservationAccessError,
    ReplayIntegrityError, ResourceConflictError, ScenarioValidationError,
    StateInvariantError,
)
from utils.pp_helpers import canonical_json_bytes, decode_json


def relay(state, rid):
    return next(r for r in state.relays if r.id == rid)


def changed(scenario, rid, **changes):
    return replace(scenario, relays=tuple(replace(r, **changes) if r.id == rid else r
                                         for r in scenario.relays))


def event(id, round_no, kind, target, destination, amount, phase="post_commit", reveal=None):
    return Event(id, round_no, round_no if reveal is None else reveal, phase, kind,
                 target, destination, amount, id)


class EngineFixture(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.scenario = load_scenario("kappa-01")

    def fresh(self, scenario=None):
        return new_game(self.scenario if scenario is None else scenario)


class ScenarioTests(EngineFixture):
    def test_real_configuration(self):
        self.assertIn(self.scenario, load_scenarios())
        s = self.fresh()
        o = observe(s)
        self.assertEqual((o.round, o.last_completed, o.rounds, o.phase), (1, 0, 12, "planning"))
        self.assertEqual((o.assigned_meter, o.delivered, o.discrepancy, o.slots), (33, 33, 2, 3))
        self.assertEqual(o.demand_schedule[-1], 26)
        self.assertEqual(s.resources, Resources(50, 18, 12))
        self.assertEqual(len(s.scenario.events), 3)
        self.assertEqual(o.events, ())
        self.assertIs(begin_round(s), s)

    def test_bad_tuning_and_scenario(self):
        raw = load_global_config()
        t = raw["tuning"]
        for delta in ({"damage_divisor": 0}, {"offline_at": 55},
                      {"quantize": 7}, {"repair_strain": 60}, {"base_start": True},
                      {"ghost_load_drop": 21}, {"unknown_key": 1}):
            with self.subTest(delta=delta), self.assertRaises(ScenarioValidationError):
                parse_tuning({**t, **delta})
        original = raw["scenarios"][0]
        for delta in (
            {"relays": original["relays"] + [original["relays"][0]]},
            {"trunks": original["trunks"] + [original["trunks"][0]]},
            {"demand": [20]},
            {"collapse_offline": 0},
            {"qualification_profile": "unknown"},
            {"events": [{**original["events"][0], "reveal_phase": "post_commit"}]},
            {"relays": [{**original["relays"][0], "load": True}] + original["relays"][1:]},
        ):
            with self.subTest(delta=delta), self.assertRaises(ScenarioValidationError):
                parse_scenario({**original, **delta}, self.scenario.tuning)

    def test_scenario_rejects_non_unicode_scalar_text(self):
        raw = load_global_config()["scenarios"][0]
        for patch in (
            {"title": "Invalid \ud800"},
            {"events": [{**raw["events"][0], "text": "Invalid \udfff"}, *raw["events"][1:]]},
        ):
            with self.subTest(patch=patch), self.assertRaises(ScenarioValidationError):
                parse_scenario({**raw, **patch}, self.scenario.tuning)
        valid = parse_scenario({**raw, "title": "Kappa \U0001f680"}, self.scenario.tuning)
        self.assertEqual(valid.title, "Kappa \U0001f680")

    def test_canonical_scenario_order(self):
        raw = load_global_config()["scenarios"][0]
        reordered = {**raw, **{k: list(reversed(raw[k])) for k in ("relays", "trunks", "factions", "events")}}
        self.assertEqual(parse_scenario(reordered, self.scenario.tuning), self.scenario)


class BatchTests(EngineFixture):
    def test_invalid_requests_are_atomic(self):
        s = self.fresh()
        token = state_digest(s)
        invalid = (
            [Action("unknown")],
            [Action("reserve", "A2")],
            [Action("reserve"), Action("reserve")],
            [Action("negotiate", "nonexistent")],
            [Action("reroute", "A2", "A2")],
            [Action("reroute", "A2", "D3")],
            [Action("repair", "C4")],
            [Action("shed", "A2"), Action("reroute", "A2", "B1")],
            [{"kind": "audit", "target": "A2", "extra": 1}],
            [{"kind": "audit", "target": []}],
        )
        for batch in invalid:
            with self.subTest(batch=batch), self.assertRaises(InvalidActionError):
                commit_batch(s, batch)
            self.assertEqual(state_digest(s), token)
        with self.assertRaises(ResourceConflictError):
            commit_batch(s, [Action("hard_reset", r) for r in ("A2", "B1", "C4")])
        with self.assertRaises(ResourceConflictError):
            commit_batch(s, [Action("stabilize", r) for r in ("A2", "B1", "C4", "D3")])
        self.assertEqual(state_digest(s), token)

    def test_legal_intents_match_single_action_validation(self):
        s = self.fresh()
        # Exercise independent resource, hardware, route, repair and phase gates.
        base = observe(s)
        damaged = replace(base, relays=tuple(replace(r, integrity=100) for r in base.relays))
        healthy = replace(damaged, trunks=tuple(replace(e, integrity=100) for e in damaged.trunks))
        offline = observe(self.fresh(changed(self.scenario, "C4", strain=100,
                                             load=0, compromised=False, offline=True)))
        for obs in (base, damaged, healthy, offline, replace(base, resources=ZERO),
                    observe(step(s, ())), observe(begin_round(step(s, ())))):
            candidates = [Action("reserve")]
            for kind, op in operations(obs.tuning).items():
                if op.target_type == "relay":
                    candidates.extend(Action(kind, relay.id) for relay in obs.relays)
                elif op.target_type == "faction":
                    candidates.extend(Action(kind, faction.id) for faction in obs.factions)
                elif op.target_type == "route":
                    candidates.extend(Action(kind, a.id, b.id)
                                      for a in obs.relays for b in obs.relays if a.id != b.id)
            expected = []
            for action in candidates:
                try:
                    validate_batch(obs, (action,))
                except (InvalidActionError, ResourceConflictError, MatchStateError):
                    continue
                expected.append(action)
            self.assertEqual(legal_intents(obs), tuple(sorted(expected, key=lambda a: a.key)))

    def test_permutation_and_stale_commitment(self):
        s = self.fresh()
        actions = (Action("audit", "C4"), Action("stabilize", "C4"), Action("reserve"))
        states = [step(s, batch) for batch in itertools.permutations(actions)]
        self.assertTrue(all(x == states[0] for x in states))
        self.assertEqual(len({state_digest(x) for x in states}), 1)
        batch = commit_batch(s, actions)
        with self.assertRaises(MatchStateError):
            resolve_round(s, replace(batch, cost=ZERO))
        with self.assertRaises(MatchStateError):
            resolve_round(states[0], batch)
        with self.assertRaises(MatchStateError):
            resolve_round(begin_round(states[0]), batch)

    def test_stale_same_round_token_precedes_budget_validation(self):
        original = self.fresh()
        batch = commit_batch(original, (Action("stabilize", "C4"),))
        alternate = self.fresh(replace(self.scenario, resources=ZERO))
        before = state_digest(alternate)
        self.assertEqual(original.round, alternate.round)
        self.assertNotEqual(batch.observation_token, observation_digest(observe(alternate)))
        with self.assertRaises(MatchStateError):
            resolve_round(alternate, batch)
        self.assertEqual(state_digest(alternate), before)

    def test_calibrated_stabilize_and_audit(self):
        s = self.fresh()
        t = s.scenario.tuning
        batch = commit_batch(s, [Action("stabilize", "C4"), Action("audit", "C4")])
        d = apply_batch(s.relays, s.trunks, batch.actions, t, s.round)
        c4 = next(r for r in d.relays if r.id == "C4")
        self.assertEqual((c4.strain, c4.integrity, c4.audit_until), (44, 70, 3))
        after = resolve_round(s, batch)
        view = next(r for r in observe(after).relays if r.id == "C4")
        self.assertTrue(view.verified)
        self.assertEqual((view.strain, view.load), (relay(after, "C4").strain, relay(after, "C4").load))
        self.assertEqual(observe(after).discrepancy, 0)
        for expected in (2, 3):
            s = begin_round(after)
            self.assertEqual(s.round, expected)
            self.assertTrue(next(r for r in observe(s).relays if r.id == "C4").verified)
            after = step(s, [Action("stabilize", "C4")])
        s = begin_round(after)
        self.assertIsNone(relay(s, "C4").audit_until)
        self.assertFalse(next(r for r in observe(s).relays if r.id == "C4").verified)

    def test_contained_reset_and_overhaul(self):
        s = self.fresh()
        t = s.scenario.tuning
        plain = apply_batch(s.relays, s.trunks, (Action("hard_reset", "C4"),), t, 1)
        combo = apply_batch(s.relays, s.trunks,
                            (Action("hard_reset", "C4"), Action("quarantine", "C4")), t, 1)
        a = {r.id: r for r in plain.relays}
        b = {r.id: r for r in combo.relays}
        self.assertEqual((a["B1"].strain, a["D3"].strain), (22, 24))
        self.assertEqual((b["B1"].strain, b["D3"].strain), (14, 18))
        self.assertEqual((b["C4"].strain, b["C4"].integrity, b["C4"].quarantine_until), (30, 52, 2))
        self.assertEqual(delivered_service(combo.relays, t, 1), 31)
        fixed = apply_batch(s.relays, s.trunks, (Action("overhaul", "B1"),), t, 1)
        b1 = next(r for r in fixed.relays if r.id == "B1")
        self.assertEqual((b1.integrity, b1.strain), (100, 20))
        self.assertEqual(next(e.integrity for e in fixed.trunks if e.key == ("A2", "B1")), 90)

    def test_verified_briefing(self):
        s = self.fresh()
        # A low-discrepancy scenario keeps the Meridian preference rate equal;
        # the additional gain is exactly the briefing bonus plus audit drift.
        calm = changed(self.scenario, "C4", strain=40, compromised=False)
        s = self.fresh(calm)
        one = step(s, [Action("negotiate", "meridian")])
        two = step(s, [Action("negotiate", "meridian"), Action("audit", "C4")])
        trust = lambda x: next(f.trust for f in x.factions if f.id == "meridian")
        self.assertEqual(trust(two) - trust(one), s.scenario.tuning.briefing_bonus + s.scenario.tuning.meridian_verified_bonus)


class NetworkTests(EngineFixture):
    def test_shared_destination_capacity(self):
        s = self.fresh(changed(self.scenario, "B1", load=10))
        actions = (Action("reroute", "A2", "B1"), Action("reroute", "C4", "B1"))
        result = step(s, actions)
        self.assertEqual(result, step(s, tuple(reversed(actions))))
        self.assertEqual([x.amount for x in result.history[-1].actions], [1, 1])
        self.assertEqual(relay(result, "B1").load, 12)
        self.assertEqual(sum(r.load for r in result.relays) + result.unserved, s.scenario.initial_workload)

    def test_hidden_full_destination_is_not_an_oracle(self):
        s = self.fresh(changed(self.scenario, "C4", load=12))
        action = Action("reroute", "B1", "C4")
        self.assertIn(action, legal_intents(observe(s)))
        after = step(s, [action])
        item = after.history[-1].actions[0]
        self.assertEqual((item.status, item.amount), ("no_effect", 0))
        self.assertEqual(after.gross_spent.bandwidth, 6)
        assert_invariants(after)

    def test_shed_and_failure_conserve_load(self):
        s = self.fresh(changed(self.scenario, "A2", strain=84, compromised=True))
        after = step(s, [Action("shed", "B1")])
        self.assertTrue(relay(after, "A2").offline)
        self.assertEqual((relay(after, "A2").load, after.unserved, after.shed), (0, 6, 4))
        self.assertEqual(sum(r.load for r in after.relays) + after.unserved + after.shed,
                         s.scenario.initial_workload)

    def test_recovery_and_reserve_at_planning_boundary(self):
        scenario = changed(self.scenario, "C4", strain=100, load=0, compromised=False, offline=True)
        scenario = replace(scenario, initial_unserved=7)
        s = self.fresh(scenario)
        after = step(s, [Action("repair", "C4"), Action("reserve")])
        self.assertEqual((relay(after, "C4").repair_due, after.reserve_due), (3, 2))
        s2 = begin_round(after)
        self.assertEqual(s2.start_effects.reserve_credited,
                         min(scenario.tuning.reserve_energy, scenario.tuning.caps.energy - after.resources.energy))
        self.assertTrue(relay(s2, "C4").offline)
        self.assertIs(begin_round(s2), s2)
        s3 = begin_round(step(s2, ()))
        self.assertEqual((relay(s3, "C4").offline, relay(s3, "C4").load, s3.unserved), (False, 2, 5))
        self.assertEqual(s3.start_effects.recovered, (("C4", 2),))
        self.assertIsNone(relay(s3, "C4").repair_due)

    def test_repair_must_finish_by_mission_deadline(self):
        scenario = changed(self.scenario, "C4", strain=100, load=0,
                           compromised=False, offline=True)
        scenario = replace(scenario, rounds=3, demand=(20, 20, 20),
                           events=(), initial_unserved=7)
        action = Action("repair", "C4")
        state = self.fresh(scenario)
        self.assertIn(action, legal_intents(observe(state)))
        state = begin_round(step(state, ()))
        self.assertNotIn(action, legal_intents(observe(state)))
        with self.assertRaisesRegex(InvalidActionError, "before the mission ends"):
            commit_batch(state, (action,))
        # Round-three completion is legal when committed on round one.
        state = self.fresh(scenario)
        state = begin_round(step(state, (action,)))
        state = begin_round(step(state, ()))
        self.assertFalse(relay(state, "C4").offline)
        self.assertIsNone(relay(state, "C4").repair_due)

    def test_event_disclosure_and_trunk_resolution(self):
        shock = event("shock", 1, "trunk", "B1", "C4", -90)
        s = self.fresh(replace(self.scenario, events=(shock,)))
        self.assertEqual(observe(s).events, ())
        action = Action("reroute", "B1", "C4")
        result = step(s, [action])
        self.assertEqual(result.history[-1].actions[0].amount, 0)
        self.assertEqual(next(e.integrity for e in result.trunks if e.key == ("B1", "C4")), 0)
        self.assertEqual(observe(result).events, (shock,))
        self.assertEqual(len(result.history[-1].events), 1)
        next_round = step(begin_round(result), ())
        self.assertEqual(next_round.history[-1].events, ())

    def test_workload_events_and_invariant_rejection(self):
        arrivals = (event("arrival", 1, "workload", None, None, 7),
                    event("withdraw", 1, "workload", None, None, -9))
        s = self.fresh(replace(self.scenario, events=arrivals))
        after = step(s, ())
        self.assertEqual((after.added, after.withdrawn, after.unserved), (7, 7, 0))
        assert_invariants(after)
        with self.assertRaises(StateInvariantError):
            assert_invariants(replace(after, unserved=1))
        with self.assertRaises(StateInvariantError):
            assert_invariants(replace(after, resources=ZERO))


class InformationTests(EngineFixture):
    def test_hidden_state_noninterference(self):
        left = self.fresh()
        alternate = changed(self.scenario, "C4", strain=50, load=5, compromised=False)
        alternate = changed(alternate, "E2", strain=65, load=8, compromised=True)
        alternate = replace(alternate, events=tuple(
            replace(e, text="Different private surprise", amount=37) if e.id == "cascade-pulse" else e
            for e in alternate.events))
        right = self.fresh(alternate)
        self.assertNotEqual(state_digest(left), state_digest(right))
        a, b = observe(left), observe(right)
        self.assertEqual(a, b)
        self.assertEqual(observation_digest(a), observation_digest(b))
        self.assertEqual(legal_intents(a), legal_intents(b))
        self.assertEqual(validate_batch(a, [Action("audit", "C4")]),
                         validate_batch(b, [Action("audit", "C4")]))
        self.assertEqual(forecast(a, horizon=2, max_hypotheses=8),
                         forecast(b, horizon=2, max_hypotheses=8))

    def test_distinct_compromise_counts_can_share_full_observation(self):
        # A2 has drop 3; B1 and C4 have drops 1 and 2. A reported
        # strain of 50 is compatible with healthy and compromised relays.
        t = self.scenario.tuning
        self.assertEqual(tuple(ghost_load_distortion(rid, t)
                               for rid in ("A2", "B1", "C4")), (3, 1, 2))
        def alternative(compromised):
            relays = tuple(replace(r, strain=66 if r.id in compromised else 50,
                                   compromised=r.id in compromised,
                                   load=4 + (ghost_load_distortion(r.id, t)
                                             if r.id in compromised else 0))
                           for r in self.scenario.relays)
            return self.fresh(replace(self.scenario, relays=relays))
        left = alternative({"A2"})
        right = alternative({"B1", "C4"})
        self.assertEqual(sum(r.compromised for r in left.relays), 1)
        self.assertEqual(sum(r.compromised for r in right.relays), 2)
        a, b = observe(left), observe(right)
        self.assertEqual(a.discrepancy, 3)
        self.assertEqual(a, b)
        self.assertNotEqual(state_digest(left), state_digest(right))
        self.assertEqual(observation_digest(a), observation_digest(b))
        self.assertEqual(legal_intents(a), legal_intents(b))
        self.assertEqual(forecast(a, horizon=1, max_hypotheses=32),
                         forecast(b, horizon=1, max_hypotheses=32))
        sample = build_hypotheses(a, max_hypotheses=64)
        self.assertTrue({1, 2}.issubset({sum(r.compromised for r in state)
                                        for state in sample.states}))

    def test_legacy_replay_version_rejected_explicitly(self):
        raw = decode_json(build_replay(self.fresh()))
        raw["rules_version"] = "pp-core-1"
        raw["schema_version"] = 1
        with self.assertRaisesRegex(ReplayIntegrityError, "made with pp-core-1"):
            restore_replay(canonical_json_bytes(raw))

    def test_public_alert_persists(self):
        s = self.fresh()
        for _ in range(2):
            s = begin_round(step(s, ()))
        self.assertEqual(s.round, 3)
        self.assertEqual([e.id for e in observe(s).events], ["solar-flare"])
        self.assertNotIn("cascade-pulse", [e.id for e in observe(s).events])
        s = begin_round(step(s, [Action("hard_reset", "C4")]))
        self.assertIn("solar-flare", [e.id for e in observe(s).events])

    def test_forecast_exact_when_snapshot_identifiable(self):
        scenario = replace(self.scenario, relays=tuple(replace(r, strain=20, compromised=False)
                                                       for r in self.scenario.relays), events=())
        s = self.fresh(scenario)
        s = replace(s, relays=tuple(replace(r, audit_until=1) for r in s.relays))
        obs = observe(s)
        hypotheses = build_hypotheses(obs, max_hypotheses=8)
        self.assertTrue(hypotheses.exhaustive)
        self.assertEqual(len(hypotheses.states), 1)
        plan = (Action("stabilize", "A2"),)
        expected = step(s, plan).history[-1]
        projection = forecast(obs, plan, horizon=1, max_hypotheses=8)
        self.assertEqual(projection.points[0].stability_range, (expected.stability, expected.stability))
        self.assertEqual(projection.points[0].delivered_range, (expected.delivered, expected.delivered))
        self.assertEqual(projection.points[0].offline_range, (expected.offline, expected.offline))

    def test_forecast_streaming_matches_materialized_kernel_results(self):
        obs = observe(self.fresh())
        actions = (Action("quarantine", "C4"), Action("reserve"))
        horizon, limit = 5, 16
        batch = validate_batch(obs, actions)
        hypotheses = build_hypotheses(obs, max_hypotheses=limit)
        projection = forecast(obs, actions, horizon=horizon, max_hypotheses=limit)
        self.assertGreater(len(hypotheses.states), 1)
        self.assertEqual(projection.hypothesis_count, len(hypotheses.states))
        self.assertEqual(projection.search_nodes, hypotheses.examined)
        self.assertEqual(projection.exhaustive_current_snapshot, hypotheses.exhaustive)
        frames = {}
        # Independent reference reduction over the same authoritative dynamics,
        # not a second implementation of physics or a hidden-state forecast.
        for initial in reversed(hypotheses.states):
            relays, trunks, factions = initial, obs.trunks, obs.factions
            resources, unserved, reserve_due = obs.resources, obs.unserved, None
            for round_no in range(obs.round, min(obs.rounds, obs.round + horizon - 1) + 1):
                if round_no != obs.round:
                    relays, unserved = complete_repairs(relays, obs.tuning, round_no, unserved)
                    if reserve_due == round_no:
                        resources = reserve_income(resources, obs.tuning)
                snapshot = RoundInput(round_no, obs.rounds, obs.collapse_offline,
                                      obs.demand_schedule[round_no - 1], obs.tuning,
                                      relays, trunks, factions, resources, unserved, obs.events)
                d = resolve_dynamics(snapshot, batch.actions if round_no == obs.round else (),
                                     batch.cost if round_no == obs.round else ZERO)
                frames.setdefault(round_no, []).append(d)
                if d.outcome != "active":
                    break
                relays, trunks, factions = d.relays, d.trunks, d.factions
                resources, unserved, reserve_due = d.resources, d.unserved, d.reserve_due
        def extent(values):
            return min(values), max(values)
        expected = []
        for round_no, group in sorted(frames.items()):
            reports = tuple(
                (r.id, *extent([d.readings[i].strain for d in group]),
                 *extent([d.readings[i].load for d in group]))
                for i, r in enumerate(group[0].readings)
            )
            expected.append(ForecastPoint(
                round_no, len(group), extent([d.stability for d in group]),
                extent([d.offline for d in group]), extent([d.delivered for d in group]),
                obs.demand_schedule[round_no - 1], sum(d.outcome != "active" for d in group),
                reports, sum(d.outcome == "collapse" for d in group),
                sum(d.outcome == "victory" for d in group),
                tuple((f.id, *extent([d.factions[i].trust for d in group]))
                      for i, f in enumerate(group[0].factions)),
            ))
        self.assertEqual(projection.points, tuple(expected))
        self.assertEqual(projection, forecast(obs, actions, horizon=horizon, max_hypotheses=limit))

    def test_forecast_final_round_distinguishes_collapse_and_victory(self):
        # Both outcomes are terminal on round 1. Counts must distinguish
        # them; a terminal count alone is not a useful lookahead objective.
        safe = replace(self.scenario, rounds=1, demand=(20,), events=(),
                       relays=tuple(replace(r, strain=0, compromised=False)
                                    for r in self.scenario.relays))
        critical = replace(safe, relays=tuple(replace(r, strain=84, compromised=True)
                                             for r in safe.relays))
        # Verify all readings by granting a current-round audit in these
        # trusted test snapshots, without exposing true data to the forecast.
        for scenario, expected in ((safe, (0, 1)), (critical, (1, 0))):
            state = self.fresh(scenario)
            state = replace(state, relays=tuple(replace(r, audit_until=1) for r in state.relays))
            projection = forecast(observe(state), (), horizon=1, max_hypotheses=16)
            point = projection.points[0]
            self.assertEqual(point.terminal_samples, point.samples)
            self.assertEqual((point.collapse_samples, point.victory_samples),
                             tuple(value * point.samples for value in expected))
            self.assertEqual(point.samples, projection.hypothesis_count)

    def test_shared_forecast_hypotheses_match_individual_calls(self):
        obs = observe(self.fresh())
        candidates = ((), (Action("stabilize", "A2"),), (Action("negotiate", "meridian"),))
        self.assertEqual(forecast_many(obs, candidates, horizon=2, max_hypotheses=8),
                         tuple(forecast(obs, a, horizon=2, max_hypotheses=8) for a in candidates))
        with self.assertRaises(InvalidActionError):
            forecast_many(obs, candidates * 11)

    def test_forecast_budget_no_fabricated_projection(self):
        obs = observe(self.fresh())
        with self.assertRaises(InvalidActionError):
            forecast(obs, horizon=1, max_hypotheses=1, node_budget=1)


class LifecycleTests(EngineFixture):
    def test_terminal_ranking_and_objectives(self):
        scenario = replace(self.scenario, rounds=1, demand=(33,), events=(),
                           relays=tuple(replace(r, strain=0, integrity=100, compromised=False)
                                        for r in self.scenario.relays))
        victory = step(self.fresh(scenario), ())
        incomplete = step(self.fresh(scenario), [Action("shed", "A2")])
        self.assertEqual((victory.outcome, incomplete.outcome), ("victory", "complete"))
        self.assertEqual(compare_missions(victory, incomplete), 1)
        self.assertEqual(compare_missions(victory, victory), 0)
        self.assertEqual(victory.last_completed, victory.round)
        self.assertEqual(objectives(victory)[2:], ("met", "met"))
        self.assertGreater(ranking_key(victory), ranking_key(incomplete))
        with self.assertRaises(MatchStateError):
            begin_round(victory)
        with self.assertRaises(MatchStateError):
            step(victory, ())
        self.assertEqual(len(build_debrief(victory)["frames"]), 1)

    def test_ranking_distinguishes_stability_within_rounded_mean(self):
        # Isolate the terminal ranking comparator using immutable terminal
        # records derived from a real scenario. No transition is simulated here.
        scenario = replace(self.scenario, rounds=1, demand=(33,), events=(),
                           relays=tuple(replace(r, strain=0, integrity=100, compromised=False)
                                        for r in self.scenario.relays))
        terminal = step(self.fresh(scenario), ())
        left = replace(terminal, relays=tuple(replace(r, strain=20, compromised=False)
                                              for r in terminal.relays))
        # One point of extra strain across six relays leaves the rounded mean
        # unchanged; higher hardware integrity must not trump exact stability.
        left = replace(left, relays=(replace(left.relays[0], integrity=99), *left.relays[1:]))
        right = replace(left, relays=(replace(left.relays[0], strain=21, integrity=100),
                                      *left.relays[1:]))
        self.assertEqual(true_stability(left.relays), true_stability(right.relays))
        self.assertEqual(ranking_key(left)[:3], ranking_key(right)[:3])
        self.assertEqual(ranking_key(left)[3] - ranking_key(right)[3], 1)
        self.assertEqual(compare_missions(left, right), 1)
        self.assertEqual(compare_missions(right, left), -1)
        self.assertEqual(compare_missions(left, left), 0)

    def test_early_collapse(self):
        scenario = replace(self.scenario, relays=tuple(replace(r, strain=84, compromised=True)
                                                       for r in self.scenario.relays))
        result = step(self.fresh(scenario), ())
        self.assertEqual((result.phase, result.outcome, result.last_completed), ("terminal", "collapse", 1))
        self.assertEqual(result.unserved, scenario.initial_workload)
        self.assertEqual(result.cumulative_service, 0)

    def test_independent_first_round_idle_oracle(self):
        # Hand-derived from the shipped profile, not from another engine
        # invocation. This pins rule arithmetic independently of replay.
        # Incoming pressure: 29,91,24,88,29,60. Growth: 3,4,9,4,4,3.
        state = step(self.fresh(), ())
        self.assertEqual((state.round, state.last_completed, state.phase, state.outcome),
                         (1, 1, "review", "active"))
        self.assertEqual(tuple((r.id, r.strain, r.load, r.integrity, r.offline, r.compromised)
                               for r in state.relays), (
            ("A2", 43, 6, 90, False, False),
            ("B1", 18, 5, 95, False, False),
            ("C4", 75, 7, 70, False, True),
            ("D3", 22, 4, 88, False, False),
            ("E2", 54, 6, 80, False, False),
            ("F6", 27, 5, 92, False, False),
        ))
        self.assertEqual(state.resources, Resources(68, 27, 16))
        self.assertEqual(tuple((f.id, f.trust) for f in state.factions),
                         (("helios", 64), ("meridian", 68), ("verdant", 48)))
        h = state.history[0]
        self.assertEqual((h.stability, h.delivered, h.demand, h.offline, h.discrepancy),
                         (60, 33, 20, 0, 2))
        self.assertEqual(tuple((r.id, r.strain, r.load, r.verified) for r in h.readings), (
            ("A2", 40, 6, False), ("B1", 20, 5, False),
            ("C4", 50, 5, False), ("D3", 20, 4, False),
            ("E2", 50, 6, False), ("F6", 30, 5, False),
        ))
        self.assertEqual(state.cumulative_service, 20)
        self.assertEqual(state.gross_spent, ZERO)
        self.assertEqual(restore_replay(build_replay(state)), state)

    def test_outcome_boundary_truth_table(self):
        t = self.scenario.tuning
        good = (t.hostile_trust + 1,) * 3
        hostile = (t.hostile_trust,) * 3
        cases = (
            (1, 2, 4, 0, 0, good, 20, 20, "collapse"),
            (1, 2, 4, 100, 4, good, 20, 20, "collapse"),
            (1, 2, 4, 100, 0, hostile, 20, 20, "collapse"),
            (1, 2, 4, 100, 0, good, 20, 20, "active"),
            (2, 2, 4, t.victory_stability, 0, good, 20, 20, "victory"),
            (2, 2, 4, t.victory_stability - 1, 0, good, 20, 20, "complete"),
            (2, 2, 4, 100, 0, good, 19, 20, "complete"),
            (2, 2, 4, 100, 1, good, 20, 20, "complete"),
            (2, 2, 4, 100, 0, (t.hostile_trust, *good[1:]), 20, 20, "complete"),
        )
        for *args, expected in cases:
            with self.subTest(args=args):
                self.assertEqual(classify_outcome(t, *args), expected)

    def test_invariants_reject_false_outcomes_and_resolved_telemetry(self):
        active = step(self.fresh(), ())
        with self.assertRaises(StateInvariantError):
            assert_invariants(replace(active, phase="terminal", outcome="collapse"))
        record = active.history[-1]
        for patch in (
            {"delivered": record.delivered + 1},
            {"discrepancy": record.discrepancy + 1},
            {"readings": (replace(record.readings[0], strain=record.readings[0].strain + 1),
                          *record.readings[1:])},
        ):
            with self.subTest(patch=patch), self.assertRaises(StateInvariantError):
                assert_invariants(replace(active, history=(replace(record, **patch),)))
        scenario = replace(self.scenario, rounds=1, demand=(20,), events=(),
                           relays=tuple(replace(r, strain=0, compromised=False)
                                        for r in self.scenario.relays))
        terminal = step(self.fresh(scenario), ())
        self.assertEqual(terminal.outcome, "victory")
        with self.assertRaises(StateInvariantError):
            assert_invariants(replace(terminal, outcome="complete"))

    def test_invariants_reject_history_ledger_and_event_corruption(self):
        arrivals = (event("arrival", 1, "workload", None, None, 7),
                    event("withdraw", 1, "workload", None, None, -3))
        state = step(self.fresh(replace(self.scenario, events=arrivals)),
                     [Action("shed", "A2")])
        assert_invariants(state)
        record = state.history[-1]
        bad_records = (
            replace(record, events=tuple(reversed(record.events))),
            replace(record, events=(replace(record.events[0], amount=6), record.events[1])),
            replace(record, readings=tuple(reversed(record.readings))),
            replace(record, faction_trust=tuple(reversed(record.faction_trust))),
            replace(record, stability=(record.stability + 1) % 101),
        )
        for bad in bad_records:
            with self.subTest(record=bad), self.assertRaises(StateInvariantError):
                assert_invariants(replace(state, history=(bad,)))
        # Preserve the global conservation equation while falsifying its ledger.
        with self.assertRaises(StateInvariantError):
            assert_invariants(replace(state, added=state.added + 1, unserved=state.unserved + 1))
        with self.assertRaises(StateInvariantError):
            assert_invariants(replace(state, shed=state.shed + 1, added=state.added + 1))
        with self.assertRaises(StateInvariantError):
            assert_invariants(replace(state, phase="terminal", outcome="victory"))
        self.assertEqual(restore_replay(build_replay(state)), state)

    def test_replay_roundtrip_and_tamper(self):
        s = self.fresh()
        after = step(s, [Action("audit", "C4"), Action("reserve")])
        for state in (s, after, begin_round(after)):
            self.assertEqual(restore_replay(build_replay(state)), state)
        raw = build_replay(after)
        doc = decode_json(raw)
        doc["rounds"][0]["digest"] = "0" * 64
        with self.assertRaises(ReplayIntegrityError):
            restore_replay(canonical_json_bytes(doc))
        doc = decode_json(raw)
        doc["rounds"][0]["actions"] = []
        with self.assertRaises(ReplayIntegrityError):
            restore_replay(canonical_json_bytes(doc))
        with self.assertRaises(ReplayIntegrityError):
            restore_replay(b'{"x":1,"x":2}')

    def test_session_commit_revision_and_authorization(self):
        session = MissionSession("mission-1", "operator", self.scenario)
        view = session.view("mission-1", "operator")
        with self.assertRaises(ObservationAccessError):
            session.view("mission-1", "intruder")
        with self.assertRaises(MatchStateError):
            session.commit("mission-1", "operator", 0, "stale", [])
        locked = session.commit("mission-1", "operator", view.revision, view.observation_token,
                                [Action("stabilize", "C4")])
        self.assertTrue(locked.committed)
        self.assertEqual(locked.legal_actions, ())
        with self.assertRaises(MatchStateError):
            session.trusted_checkpoint()
        with self.assertRaises(MatchStateError):
            session.resolve("mission-1", "operator", view.revision)
        review = session.resolve("mission-1", "operator", locked.revision)
        self.assertFalse(review.committed)
        self.assertEqual(review.observation.phase, "review")
        with self.assertRaises(MatchStateError):
            session.resolve("mission-1", "operator", locked.revision)
        next_view = session.advance("mission-1", "operator", review.revision)
        restored = MissionSession.restore("mission-2", "operator", session.trusted_checkpoint())
        self.assertEqual(restored.view("mission-2", "operator").observation, next_view.observation)


if __name__ == "__main__":
    unittest.main()
