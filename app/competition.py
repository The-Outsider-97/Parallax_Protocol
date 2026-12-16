"""Durable Parallel Operations storage over the shared SLAI Database.

Both replays and their command receipt are committed atomically. Expensive
agent work happens outside the database transaction; optimistic revision and
receipt checks prevent duplicate publication even across host processes.
"""
from __future__ import annotations

from hashlib import sha256
from pathlib import Path
from threading import BoundedSemaphore
from typing import Callable

from applications.tools.database import Database, Migration
from applications.tools.errors import BadRequest
from controllers.slai import AgentCall
from applications.tools.validation import new_id
from core.state import Scenario, to_primitive
from services.competition import (
    VERSION, AgentAudit, Competition, ControllerRuntime, advance_pair, assert_pair,
    cancel_pair, create_competition, public_view, summary, terminal_replay,
)
from services.replay import build_replay, restore_replay, MAX_REPLAY_BYTES
from utils.pp_errors import (
    ApplicationStartupError, CheckpointIntegrityError, ForecastBusyError,
    IdempotencyConflictError, MatchStateError, MissionCapacityError, MissionNotFoundError,
    PPError,
)
from utils.pp_helpers import canonical_json_bytes, canonical_sha256, decode_canonical_object, is_sha256_digest, strict_record_id

MIGRATIONS = (Migration(1, "Parallel Operations pairs and receipts", (
    """CREATE TABLE competitions (
        id TEXT PRIMARY KEY, revision INTEGER NOT NULL, mode TEXT NOT NULL,
        scenario_id TEXT NOT NULL, status TEXT NOT NULL,
        metadata BLOB NOT NULL, left_replay BLOB NOT NULL, right_replay BLOB NOT NULL,
        digest TEXT NOT NULL
    )""",
    """CREATE TABLE competition_receipts (
        request_id TEXT PRIMARY KEY, fingerprint TEXT NOT NULL,
        receipt BLOB NOT NULL, digest TEXT NOT NULL
    )""",
)),)


def _encoded(pair: Competition):
    assert_pair(pair)
    meta = {"version": VERSION, "id": pair.id, "mode": pair.mode,
            "revision": pair.revision, "canceled": pair.canceled,
            "slai_revision": pair.slai_revision, "npc_version": pair.npc_version,
            "slai_version": pair.slai_version, "seed": pair.seed,
            "agent_evidence": to_primitive(pair.agent_evidence)}
    left, right = build_replay(pair.left), build_replay(pair.right)
    digest = canonical_sha256({"metadata": meta, "left": sha256(left).hexdigest(),
                               "right": sha256(right).hexdigest()})
    raw = canonical_json_bytes(meta)
    if len(raw) > 512 * 1024:
        raise CheckpointIntegrityError("Competitive metadata exceeds its bounded storage limit.")
    return raw, left, right, digest


def _restore(row) -> Competition:
    try:
        meta = decode_canonical_object(row["metadata"], max_bytes=512 * 1024)
        if set(meta) != {"version", "id", "mode", "revision", "canceled", "slai_revision",
                         "npc_version", "slai_version", "seed", "agent_evidence"} or meta.pop("version") != VERSION:
            raise ValueError("Unsupported competition version.")
        strict_record_id(meta["id"])
        left, right = row["left_replay"], row["right_replay"]
        if any(type(x) is not bytes or not 0 < len(x) <= MAX_REPLAY_BYTES for x in (left, right)):
            raise ValueError("Invalid competitive replay size.")
        expected = canonical_sha256({"metadata": {**meta, "version": VERSION},
                                     "left": sha256(left).hexdigest(), "right": sha256(right).hexdigest()})
        if row["digest"] != expected or row["id"] != meta["id"] or row["revision"] != meta["revision"]:
            raise ValueError("Competitive checkpoint digest mismatch.")
        evidence = meta.pop("agent_evidence")
        if type(evidence) is not list or len(evidence) > 400:
            raise ValueError("Invalid competitive agent evidence inventory.")
        audits = tuple(AgentAudit(**{**a, "calls": tuple(AgentCall(**c) for c in a["calls"])}) for a in evidence)
        pair = Competition(**meta, left=restore_replay(left), right=restore_replay(right),
                           agent_evidence=audits)
        assert_pair(pair)
        if (row["mode"], row["scenario_id"], row["status"]) != (pair.mode, pair.left.scenario.id, pair.status):
            raise ValueError("Competitive summary does not match checkpoint.")
        return pair
    except (BadRequest, PPError, ValueError, TypeError, KeyError) as exc:
        raise CheckpointIntegrityError("Competitive checkpoint could not be verified.") from exc


class CompetitionStore:
    def __init__(self, path: Path, *, runtime: ControllerRuntime, max_matches: int):
        self.runtime = runtime
        self.max_matches = max_matches
        self._slot = BoundedSemaphore(1)
        self._db = Database(path, MIGRATIONS, backups_dir=path.parent / "competition-backups")
        try:
            if str(self._db.scalar("PRAGMA journal_mode")).lower() != "wal":
                raise ApplicationStartupError("Competition database requires WAL-capable storage.")
            self._db.execute("PRAGMA synchronous=FULL")
        except BaseException:
            self._db.close()
            raise

    def close(self):
        self._db.close()

    def pair(self, match_id: str) -> Competition:
        strict_record_id(match_id, "match_id")
        row = self._db.row("SELECT * FROM competitions WHERE id = ?", (match_id,))
        if row is None:
            raise MissionNotFoundError("Competition not found.")
        return _restore(row)

    def view(self, match_id: str):
        return public_view(self.pair(match_id))

    def list(self, *, offset: int, limit: int):
        with self._db.transaction():
            total = self._db.scalar("SELECT COUNT(*) FROM competitions")
            rows = self._db.rows("SELECT id AS match_id, mode, scenario_id, revision, status FROM competitions ORDER BY id LIMIT ? OFFSET ?", (limit, offset))
        return {"items": rows, "total": total,
                "offset": offset, "limit": limit}

    def _receipt(self, request_id: str, fingerprint: str | None):
        previous = self._db.row("SELECT * FROM competition_receipts WHERE request_id = ?", (request_id,))
        if previous is None:
            return None
        try:
            value = decode_canonical_object(previous["receipt"], max_bytes=4096)
            if (not is_sha256_digest(previous["fingerprint"])
                    or previous["digest"] != canonical_sha256({"fingerprint": previous["fingerprint"], "receipt": value})
                    or set(value) != {"request_id", "operation", "match_id", "revision", "status"}
                    or value["request_id"] != request_id or value["operation"] not in ("create", "step", "cancel")
                    or type(value["revision"]) is not int or not 0 <= value["revision"] <= 201
                    or value["status"] not in ("active", "terminal", "canceled")
                    or (value["operation"] == "create" and (value["revision"] != 0 or value["status"] != "active"))
                    or (value["operation"] != "create" and value["revision"] == 0)
                    or (value["operation"] == "cancel") != (value["status"] == "canceled")):
                raise ValueError("Invalid competition receipt.")
            strict_record_id(value["match_id"])
        except (BadRequest, PPError, ValueError, TypeError, KeyError) as exc:
            raise CheckpointIntegrityError("Competitive receipt could not be verified.") from exc
        if fingerprint is not None and previous["fingerprint"] != fingerprint:
            raise IdempotencyConflictError("Request ID was already used for a different competitive command.")
        return value

    def _command(self, request_id: str, operation: str, payload: dict, prepare: Callable):
        strict_record_id(request_id, "request_id")
        fingerprint = canonical_sha256({"operation": operation, "payload": payload})
        previous = self._receipt(request_id, fingerprint)
        if previous is not None:
            return previous
        if not self._slot.acquire(blocking=False):
            raise ForecastBusyError("Competitive controller is busy. Retry the same command.")
        try:
            previous = self._receipt(request_id, fingerprint)
            if previous is not None:
                return previous
            pair = prepare()
            meta, left, right, digest = _encoded(pair)
            with self._db.transaction():
                previous = self._receipt(request_id, fingerprint)
                if previous is not None:
                    return previous
                if operation == "create":
                    if self._db.scalar("SELECT COUNT(*) FROM competitions") >= self.max_matches:
                        raise MissionCapacityError("Stored competition limit reached.")
                    self._db.execute("INSERT INTO competitions VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                                     (pair.id, pair.revision, pair.mode, pair.left.scenario.id, pair.status,
                                      meta, left, right, digest))
                else:
                    cursor = self._db.execute(
                        "UPDATE competitions SET revision=?, status=?, metadata=?, left_replay=?, right_replay=?, digest=? WHERE id=? AND revision=?",
                        (pair.revision, pair.status, meta, left, right, digest, pair.id, payload["revision"]))
                    if cursor.rowcount != 1:
                        raise MatchStateError("Competition changed before persistence.")
                receipt = {"request_id": request_id, "operation": operation, "match_id": pair.id,
                           "revision": pair.revision, "status": pair.status}
                raw = canonical_json_bytes(receipt)
                self._db.execute("INSERT INTO competition_receipts VALUES (?, ?, ?, ?)",
                                 (request_id, fingerprint, raw,
                                  canonical_sha256({"fingerprint": fingerprint, "receipt": receipt})))
                return receipt
        finally:
            self._slot.release()

    def create(self, request_id: str, mode: str, scenario_id: str, lookup: Callable[[str], Scenario]):
        return self._command(request_id, "create", {"mode": mode, "scenario_id": scenario_id},
                             lambda: create_competition(new_id(), mode, lookup(scenario_id), self.runtime))

    def step(self, match_id: str, request_id: str, revision: int, token, actions):
        return self._command(request_id, "step", {"match_id": match_id, "revision": revision,
                                                 "token": token, "actions": actions},
                             lambda: advance_pair(self.pair(match_id), revision, token, actions, self.runtime))

    def cancel(self, match_id: str, request_id: str, revision: int):
        return self._command(request_id, "cancel", {"match_id": match_id, "revision": revision},
                             lambda: cancel_pair(self.pair(match_id), revision))

    def replay(self, match_id: str, side: str):
        return terminal_replay(self.pair(match_id), side)

    def audit(self):
        with self._db.transaction():
            if self._db.integrity() != "ok":
                raise CheckpointIntegrityError("Competition database integrity check failed.")
            pairs = self._db.rows("SELECT id FROM competitions")
            for row in pairs:
                self.pair(row["id"])
            receipts = self._db.rows("SELECT request_id FROM competition_receipts")
            for row in receipts:
                self._receipt(row["request_id"], None)
            return {"competitions": len(pairs), "competition_receipts": len(receipts)}
