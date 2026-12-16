"""Real SQLite, authoritative engine and loopback HTTP regression coverage.

No fake controller, mocked game state, replacement config loader or dummy HTTP
server. Temporary directories isolate actual database files.
"""
from __future__ import annotations

import http.client
import json
import sqlite3
import tempfile
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from pathlib import Path

from applications.tools.errors import AppError
from applications.tools.validation import new_id
from app.runtime import MISSION_DB_NAME, ParallaxApplication
from core.state import RULES_VERSION
from app.server import IDENTITY, ParallaxServer
from services.replay import restore_replay
from utils.pp_errors import (
    ApplicationClosedError, CheckpointIntegrityError, IdempotencyConflictError,
    MatchStateError, MissionCapacityError, MissionNotFoundError, StateInvariantError,
)
from utils.pp_helpers import allocate_proportionally, decode_canonical_object, is_sha256_digest


class HelperTests(unittest.TestCase):
    def test_proportional_allocation_exhaustive_small_domain(self):
        for a in range(5):
            for b in range(5):
                for c in range(5):
                    for cap in range(15):
                        requests = (a, b, c)
                        actual = allocate_proportionally(requests, cap)
                        self.assertEqual(sum(actual), min(sum(requests), cap))
                        self.assertTrue(all(0 <= v <= r for v, r in zip(actual, requests)))
        self.assertEqual(allocate_proportionally((3, 3), 1), (1, 0))
        self.assertEqual(allocate_proportionally((3, 3), 2), (1, 1))
        self.assertEqual(allocate_proportionally((), 9), ())
        with self.assertRaises(StateInvariantError):
            allocate_proportionally((True,), 1)

    def test_canonical_request_domains(self):
        self.assertEqual(decode_canonical_object(b'{"a":1}', max_bytes=100), {"a": 1})
        for raw in (b'{"a":1,"a":2}', b'{"a":0.5}', b'{"a":NaN}', b'[]',
                    b'{"a":9007199254740992}', b'{"a":"\\ud800"}'):
            with self.subTest(raw=raw), self.assertRaises(ValueError):
                decode_canonical_object(raw, max_bytes=100)
        self.assertFalse(is_sha256_digest("A" * 64))
        self.assertTrue(is_sha256_digest("0" * 64))


class ApplicationFixture(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = Path(self.tmp.name)
        self.app = ParallaxApplication(data_dir=self.path, max_matches=8)
        self.addCleanup(lambda: self.app.close())

    def restart(self):
        self.app.close()
        self.app = ParallaxApplication(data_dir=self.path, max_matches=8)

    def create(self):
        return self.app.create(new_id(), "kappa-01")

    def commit(self, mid, actions, *, request_id=None):
        view = self.app.view(mid)
        return self.app.mutate(mid, request_id or new_id(), "commit", view.revision,
                               token=view.observation_token, actions=actions)


class PersistenceTests(ApplicationFixture):
    def test_legacy_database_remains_untouched(self):
        self.app.close()
        legacy = self.path / MISSION_DB_NAME
        with closing(sqlite3.connect(legacy)) as db, db:
            db.execute("CREATE TABLE legacy_marker (value TEXT NOT NULL)")
            db.execute("INSERT INTO legacy_marker VALUES ('pp-core-1')")
        before = legacy.read_bytes()
        self.restart()
        self.assertTrue(self.app.health()["legacy_saves_present"])
        self.assertEqual(self.app.check_storage()["missions"], 0)
        self.create()
        self.assertEqual(self.app.check_storage()["missions"], 1)
        self.app.close()
        self.assertEqual(legacy.read_bytes(), before)
        self.assertTrue((self.path / RULES_VERSION / MISSION_DB_NAME).is_file())

    def test_recover_committed_empty_batch_and_idempotent_resolve(self):
        created = self.create()
        mid = created.match_id
        key = new_id()
        view = self.app.view(mid)
        locked = self.commit(mid, [], request_id=key)
        self.assertTrue(locked.committed)
        self.restart()
        restored = self.app.view(mid)
        self.assertTrue(restored.committed)
        self.assertEqual(restored.committed_actions, ())
        self.assertEqual(restored.legal_actions, ())
        self.assertEqual(restored.revision, locked.revision)
        self.assertEqual(self.app.mutate(mid, key, "commit", view.revision,
                         token=view.observation_token, actions=[]), locked)
        resolve_key = new_id()
        resolved = self.app.mutate(mid, resolve_key, "resolve", locked.revision)
        self.restart()
        self.assertEqual(self.app.mutate(mid, resolve_key, "resolve", locked.revision), resolved)
        self.assertEqual(len(self.app.view(mid).observation.history), 1)
        self.assertEqual(self.app.check_storage(), {"missions": 1, "receipts": 3})

    def test_recover_nonempty_commitment(self):
        mid = self.create().match_id
        committed = self.commit(mid, [{"kind": "audit", "target": "C4"},
                                      {"kind": "stabilize", "target": "C4"}])
        before = self.app.view(mid)
        self.assertEqual({a.kind for a in before.committed_actions}, {"audit", "stabilize"})
        self.restart()
        self.assertEqual(self.app.view(mid), before)
        self.app.mutate(mid, new_id(), "resolve", committed.revision)
        self.assertIsNone(self.app.view(mid).committed_actions)
        result = self.app.view(mid).observation.history[-1]
        self.assertEqual({a.action.kind for a in result.actions}, {"audit", "stabilize"})
        self.assertEqual(result.cost.energy, 12)
        self.assertEqual(result.cost.bandwidth, 5)

    def test_concurrent_duplicate_and_conflicting_key(self):
        key = new_id()
        with ThreadPoolExecutor(max_workers=4) as executor:
            receipts = list(executor.map(lambda _: self.app.create(key, "kappa-01"), range(8)))
        self.assertTrue(all(r == receipts[0] for r in receipts))
        self.assertEqual(self.app.matches(offset=0, limit=25)["total"], 1)
        with self.assertRaises(IdempotencyConflictError):
            self.app.create(key, "different")
        mid = receipts[0].match_id
        view = self.app.view(mid)
        with ThreadPoolExecutor(max_workers=2) as executor:
            results = list(executor.map(lambda key: self._try_commit(mid, key, view), (new_id(), new_id())))
        self.assertEqual(sum(result is not None for result in results), 1)

    def _try_commit(self, mid, key, view):
        try:
            return self.app.mutate(mid, key, "commit", view.revision,
                                   token=view.observation_token, actions=[])
        except MatchStateError:
            return None

    def test_two_independent_database_connections_share_revision_and_receipts(self):
        other = ParallaxApplication(data_dir=self.path, max_matches=8)
        self.addCleanup(other.close)
        key = new_id()
        created = self.app.create(key, "kappa-01")
        self.assertEqual(other.create(key, "kappa-01"), created)
        mid = created.match_id
        a, b = self.app.view(mid), other.view(mid)
        self.assertEqual(a, b)
        committed = self.app.mutate(mid, new_id(), "commit", a.revision,
                                    token=a.observation_token, actions=[])
        with self.assertRaises(MatchStateError):
            other.mutate(mid, new_id(), "commit", b.revision,
                         token=b.observation_token, actions=[])
        self.assertEqual(other.view(mid).revision, committed.revision)

    def test_capacity_limit_and_validation_failure_do_not_record_success(self):
        other_dir = self.path / "capacity"
        with ParallaxApplication(data_dir=other_dir, max_matches=1) as app:
            created = app.create(new_id(), "kappa-01")
            with self.assertRaises(MissionCapacityError):
                app.create(new_id(), "kappa-01")
            view = app.view(created.match_id)
            key = new_id()
            with self.assertRaises(MatchStateError):
                app.mutate(created.match_id, key, "commit", 1,
                           token=view.observation_token, actions=[])
            self.assertEqual(app.check_storage(), {"missions": 1, "receipts": 1})
            self.assertTrue(app.mutate(created.match_id, key, "commit", view.revision,
                            token=view.observation_token, actions=[]).committed)

    def test_receipt_write_failure_rolls_back_real_database(self):
        mid = self.create().match_id
        view = self.app.view(mid)
        with closing(sqlite3.connect(self.path / RULES_VERSION / MISSION_DB_NAME)) as db, db:
            db.execute("""CREATE TRIGGER reject_receipt BEFORE INSERT ON command_receipts
                        BEGIN SELECT RAISE(ABORT, 'test transaction failure'); END""")
        key = new_id()
        with self.assertRaises(AppError):
            self.app.mutate(mid, key, "commit", view.revision, token=view.observation_token, actions=[])
        self.assertEqual(self.app.view(mid), view)
        with closing(sqlite3.connect(self.path / RULES_VERSION / MISSION_DB_NAME)) as db, db:
            db.execute("DROP TRIGGER reject_receipt")
        self.assertTrue(self.app.mutate(mid, key, "commit", view.revision,
                        token=view.observation_token, actions=[]).committed)

    def test_delete_is_guarded_and_create_retry_does_not_resurrect(self):
        key = new_id()
        created = self.app.create(key, "kappa-01")
        mid = created.match_id
        committed = self.commit(mid, [])
        with self.assertRaises(MatchStateError):
            self.app.mutate(mid, new_id(), "delete", committed.revision)
        resolved = self.app.mutate(mid, new_id(), "resolve", committed.revision)
        delete_key = new_id()
        deleted = self.app.mutate(mid, delete_key, "delete", resolved.revision)
        self.assertTrue(deleted.deleted)
        self.restart()
        self.assertEqual(self.app.mutate(mid, delete_key, "delete", resolved.revision), deleted)
        self.assertEqual(self.app.create(key, "kappa-01"), created)
        with self.assertRaises(MissionNotFoundError):
            self.app.view(mid)

    def test_corrupt_checkpoint_is_rejected(self):
        mid = self.create().match_id
        with closing(sqlite3.connect(self.path / RULES_VERSION / MISSION_DB_NAME)) as db, db:
            db.execute("UPDATE missions SET digest = ? WHERE id = ?", ("0" * 64, mid))
        with self.assertRaises(CheckpointIntegrityError):
            self.app.view(mid)
        with self.assertRaises(CheckpointIntegrityError):
            self.app.check_storage()

    def test_corrupt_receipt_is_rejected(self):
        key = new_id()
        self.app.create(key, "kappa-01")
        with closing(sqlite3.connect(self.path / RULES_VERSION / MISSION_DB_NAME)) as db, db:
            db.execute("UPDATE command_receipts SET digest = ? WHERE request_id = ?", ("0" * 64, key))
        with self.assertRaises(CheckpointIntegrityError):
            self.app.create(key, "kappa-01")
        with self.assertRaises(CheckpointIntegrityError):
            self.app.check_storage()

    def test_rehashed_but_impossible_receipt_is_rejected(self):
        from utils.pp_helpers import canonical_json_bytes, canonical_sha256
        key = new_id()
        self.app.create(key, "kappa-01")
        with closing(sqlite3.connect(self.path / RULES_VERSION / MISSION_DB_NAME)) as db, db:
            fingerprint, raw = db.execute(
                "SELECT fingerprint, receipt FROM command_receipts WHERE request_id = ?", (key,)
            ).fetchone()
            original = json.loads(raw)
        for patch in ({"revision": 1}, {"committed": True}, {"operation": "resolve"},
                      {"phase": "terminal", "outcome": "victory"}):
            with self.subTest(patch=patch):
                document = {**original, **patch}
                digest = canonical_sha256({"fingerprint": fingerprint, "receipt": document})
                with closing(sqlite3.connect(self.path / RULES_VERSION / MISSION_DB_NAME)) as db, db:
                    db.execute("UPDATE command_receipts SET receipt = ?, digest = ? WHERE request_id = ?",
                               (canonical_json_bytes(document), digest, key))
                with self.assertRaises(CheckpointIntegrityError):
                    self.app.create(key, "kappa-01")
                with self.assertRaises(CheckpointIntegrityError):
                    self.app.check_storage()

    def test_terminal_only_export_and_paginated_debrief(self):
        mid = self.create().match_id
        with self.assertRaises(MatchStateError):
            self.app.export_replay(mid)
        with self.assertRaises(MatchStateError):
            self.app.debrief(mid, start_round=1, limit=1)
        for _ in range(12):
            locked = self.commit(mid, [])
            resolved = self.app.mutate(mid, new_id(), "resolve", locked.revision)
            if resolved.phase == "terminal":
                break
            self.app.mutate(mid, new_id(), "advance", resolved.revision)
        self.assertEqual(self.app.view(mid).observation.phase, "terminal")
        state = restore_replay(self.app.export_replay(mid))
        result = self.app.debrief(mid, start_round=1, limit=1)
        self.assertEqual(result["total_frames"], state.last_completed)
        self.assertEqual(len(result["frames"]), 1)
        self.assertIn("true_planning_relays", result["frames"][0])
        if result["next_round"] is not None:
            self.assertEqual(self.app.debrief(mid, start_round=2, limit=1)["frames"][0]["round"], 2)

    def test_closed_application(self):
        self.app.close()
        with self.assertRaises(ApplicationClosedError):
            self.app.health()
        self.app.close()


class HTTPTests(ApplicationFixture):
    def setUp(self):
        super().setUp()
        self.token = "a" * 43
        self.server = ParallaxServer(self.app, token=self.token)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.addCleanup(self.stop_server)
        self.cookie = None

    def stop_server(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=3)

    def request(self, method, path, *, body=None, raw=None, headers=None, auth=True, marker=True):
        all_headers = dict(headers or {})
        if auth and self.cookie:
            all_headers.setdefault("Cookie", self.cookie)
        if marker and method in ("POST", "DELETE"):
            all_headers.setdefault(IDENTITY.marker, "1")
        if body is not None:
            raw = json.dumps(body).encode("utf-8")
        if raw is not None:
            all_headers.setdefault("Content-Type", "application/json")
        connection = http.client.HTTPConnection("127.0.0.1", self.server.port, timeout=5)
        try:
            connection.request(method, path, body=raw, headers=all_headers)
            response = connection.getresponse()
            return response.status, dict(response.getheaders()), response.read()
        finally:
            connection.close()

    def login(self):
        status, headers, _ = self.request("GET", "/?token=" + self.token)
        self.assertEqual(status, 302)
        self.assertEqual(headers["Location"], "/")
        self.cookie = headers["Set-Cookie"].split(";", 1)[0]
        self.assertIn("HttpOnly", headers["Set-Cookie"])
        self.assertIn("SameSite=Strict", headers["Set-Cookie"])

    def test_authentication_and_transport(self):
        self.assertEqual(self.request("GET", "/api/v1/health")[0], 401)
        self.login()
        status, headers, raw = self.request("GET", "/api/v1/health")
        self.assertEqual(status, 200)
        health = json.loads(raw)["data"]
        self.assertEqual(health["status"], "ready")
        self.assertEqual(health["rules_version"], RULES_VERSION)
        self.assertFalse(health["legacy_saves_present"])
        self.assertEqual(health["scenario_count"], 2)
        status, _, raw = self.request("GET", "/api/v1/scenarios")
        self.assertEqual(status, 200)
        self.assertEqual({s["id"]: s["qualification_profile"] for s in json.loads(raw)["data"]},
                         {"kappa-01": "tutorial", "kappa-02": "advanced"})
        self.assertEqual(headers["Cache-Control"], "no-store")
        self.assertIn("Content-Security-Policy", headers)
        self.assertEqual(self.request("GET", "/api/v1/health", headers={"Host": "example.com"})[0], 401)
        body = {"request_id": new_id(), "scenario_id": "kappa-01"}
        self.assertEqual(self.request("POST", "/api/v1/matches", body=body, marker=False)[0], 401)
        self.assertEqual(self.request("POST", "/api/v1/matches", body=body,
                         headers={"Origin": "https://example.com"})[0], 401)
        self.assertEqual(self.request("GET", "/configs/parallax_config.yaml")[0], 404)
        self.assertEqual(self.request("GET", "/api-console.js")[0], 200)

    def test_authoritative_client_assets_and_public_cost_catalogue(self):
        from core.actions import operations
        from core.state import to_primitive
        self.login()
        status, headers, raw = self.request("GET", "/")
        self.assertEqual(status, 200)
        self.assertIn(b"Solo Operations", raw)
        self.assertIn(b'id="network"', raw)
        self.assertIn(b'id="commit"', raw)
        self.assertIn(b'id="retry"', raw)
        self.assertIn("script-src 'self'", headers["Content-Security-Policy"])
        for asset, mime in (("/api-console.js", "text/javascript"), ("/api-console.css", "text/css")):
            status, headers, raw = self.request("GET", asset)
            self.assertEqual(status, 200)
            self.assertTrue(headers["Content-Type"].startswith(mime))
            self.assertTrue(raw)
        created = json.loads(self.request("POST", "/api/v1/matches", body={
            "request_id": new_id(), "scenario_id": "kappa-01"
        })[2])["data"]
        mid = created["match_id"]
        raw = self.request("GET", "/api/v1/matches/" + mid)[2]
        data = json.loads(raw)["data"]
        expected = {kind: to_primitive(op.cost)
                    for kind, op in operations(self.app.view(mid).observation.tuning).items()}
        self.assertEqual(data["operation_costs"], expected)
        self.assertNotIn("compromised", data["observation"]["relays"][0])
        self.assertNotIn("state_digest", data["observation"])

    def test_competitive_http_assets_authentication_and_sealed_replays(self):
        self.assertEqual(self.request("GET", "/api/v1/competitions")[0], 401)
        self.login()
        for asset in ("/competitive.html", "/client/main.js", "/client/app.js", "/client/style.css"):
            status, _, raw = self.request("GET", asset)
            self.assertEqual(status, 200)
            self.assertTrue(raw)
        body = {"request_id": new_id(), "scenario_id": "kappa-01", "mode": "PvN"}
        self.assertEqual(self.request("POST", "/api/v1/competitions", body=body, marker=False)[0], 401)
        status, _, raw = self.request("POST", "/api/v1/competitions", body=body)
        self.assertEqual(status, 201)
        mid = json.loads(raw)["data"]["match_id"]
        url = "/api/v1/competitions/" + mid
        view = json.loads(self.request("GET", url)[2])["data"]
        self.assertIsNone(view["result"])
        self.assertNotIn("right", view)
        self.assertEqual(self.request("GET", url+"/replay/right")[0], 403)
        token = view["human"]["observation_token"]
        self.assertEqual(self.request("POST", url+"/forecast", body={
            "revision": 0, "observation_token": token, "actions": [], "horizon": 1,
            "max_hypotheses": 8
        })[0], 200)
        step = {"request_id": new_id(), "revision": 0, "observation_token": token, "actions": []}
        first = self.request("POST", url+"/step", body=step)
        self.assertEqual(first[0], 200)
        self.assertEqual(self.request("POST", url+"/step", body=step)[2], first[2])
        self.assertEqual(self.request("POST", url+"/step", body={**step, "request_id": new_id()})[0], 409)
        self.assertEqual(self.request("POST", url+"/cancel", body={"request_id": new_id(), "revision": 1})[0], 200)
        self.assertEqual(self.request("GET", url+"/replay/left")[0], 403)

    def test_full_api_lifecycle_and_observation_boundary(self):
        self.login()
        body = {"request_id": new_id(), "scenario_id": "kappa-01"}
        status, _, raw = self.request("POST", "/api/v1/matches", body=body)
        self.assertEqual(status, 201)
        created = json.loads(raw)["data"]
        mid = created["match_id"]
        url = "/api/v1/matches/" + mid
        _, _, raw = self.request("GET", url)
        view = json.loads(raw)["data"]
        self.assertIsNone(view["committed_actions"])
        self.assertNotIn("committed_actions", view["observation"])
        self.assertNotIn("compromised", view["observation"]["relays"][0])
        self.assertEqual(view["observation"]["events"], [])
        self.assertNotIn("state_digest", view["observation"])
        self.assertEqual(self.request("GET", url + "/replay")[0], 409)
        projection = {"revision": view["revision"], "observation_token": view["observation_token"],
                      "actions": [], "horizon": 1, "max_hypotheses": 2}
        status, _, raw = self.request("POST", url + "/forecast", body=projection)
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(raw)["data"]["revision"], view["revision"])
        command = {**projection, "request_id": new_id()}
        command.pop("horizon")
        command.pop("max_hypotheses")
        status, _, raw = self.request("POST", url + "/commit", body=command)
        self.assertEqual(status, 200)
        lock = json.loads(raw)["data"]
        self.assertTrue(lock["committed"])
        locked_view = json.loads(self.request("GET", url)[2])["data"]
        self.assertEqual(locked_view["committed_actions"], [])
        self.assertEqual(locked_view["legal_actions"], [])
        self.assertEqual(self.request("POST", url + "/forecast", body=projection)[0], 409)
        resolve = {"request_id": new_id(), "revision": lock["revision"]}
        status, _, raw = self.request("POST", url + "/resolve", body=resolve)
        self.assertEqual(status, 200)
        review = json.loads(raw)["data"]
        self.assertEqual(self.request("POST", url + "/resolve", body=resolve)[2], raw)
        self.assertEqual(self.request("POST", url + "/advance",
                         body={"request_id": new_id(), "revision": review["revision"]})[0], 200)

    def test_terminal_http_lifecycle_replay_and_debrief(self):
        self.login()

        def command(method, path, body=None, expected=200):
            status, _, raw = self.request(method, path, body=body)
            self.assertEqual(status, expected, raw)
            return json.loads(raw)["data"]

        created = command("POST", "/api/v1/matches",
                          {"request_id": new_id(), "scenario_id": "kappa-01"}, 201)
        url = "/api/v1/matches/" + created["match_id"]
        rounds = command("GET", url)["observation"]["rounds"]
        for _ in range(rounds):
            view = command("GET", url)
            self.assertEqual(view["observation"]["phase"], "planning")
            self.assertEqual(self.request("GET", url + "/debrief")[0], 409)
            self.assertEqual(self.request("GET", url + "/replay")[0], 409)
            payload = {"request_id": new_id(), "revision": view["revision"],
                       "observation_token": view["observation_token"], "actions": []}
            locked = command("POST", url + "/commit", payload)
            self.assertEqual(command("POST", url + "/commit", payload), locked)
            self.assertTrue(locked["committed"])
            resolved = command("POST", url + "/resolve",
                               {"request_id": new_id(), "revision": locked["revision"]})
            self.assertEqual(resolved["revision"], locked["revision"] + 1)
            if resolved["phase"] == "terminal":
                break
            self.assertEqual(resolved["phase"], "review")
            command("POST", url + "/advance",
                    {"request_id": new_id(), "revision": resolved["revision"]})
        terminal = command("GET", url)
        self.assertEqual(terminal["observation"]["phase"], "terminal")
        self.assertEqual(self.request("POST", url + "/advance", body={
            "request_id": new_id(), "revision": terminal["revision"]})[0], 409)
        status, _, raw = self.request("GET", url + "/replay")
        self.assertEqual(status, 200)
        replay = restore_replay(raw)
        self.assertEqual(replay.outcome, terminal["observation"]["outcome"])
        self.assertEqual(replay.last_completed, terminal["observation"]["last_completed"])
        frames = []
        start = 1
        while start is not None:
            page = command("GET", url + f"/debrief?start_round={start}&limit=1")
            self.assertEqual(page["total_frames"], replay.last_completed)
            self.assertEqual(len(page["frames"]), 1)
            frames.extend(page["frames"])
            next_round = page["next_round"]
            self.assertTrue(next_round is None or next_round > start)
            start = next_round
        self.assertEqual([frame["round"] for frame in frames],
                         list(range(1, replay.last_completed + 1)))
        self.assertEqual(self.app.check_storage()["missions"], 1)

    def test_reject_ambiguous_and_oversize_requests(self):
        self.login()
        path = "/api/v1/matches"
        for raw in (b'{"scenario_id":"kappa-01","scenario_id":"other"}', b'{"x":0.5}', b'[]', b'{}'):
            self.assertEqual(self.request("POST", path, raw=raw)[0], 400)
        self.assertEqual(self.request("POST", path, raw=b"x" * (64 * 1024 + 1))[0], 413)
        self.assertEqual(self.request("POST", path, raw=b"{}", headers={"Content-Type": "text/plain"})[0], 400)
        self.assertEqual(self.request("GET", path + "?limit=1&limit=2")[0], 400)
        self.assertEqual(self.request("GET", path + "?limit=0")[0], 400)


if __name__ == "__main__":
    unittest.main()
