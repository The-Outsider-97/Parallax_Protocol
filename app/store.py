"""Transactional mission persistence using SLAI's shared Database.

The database is private host storage, not a controller-facing document store.
Every accepted mutation and its idempotency receipt commit in one transaction.
No mutable in-memory session is published before its durable checkpoint exists.
"""
from __future__ import annotations

import hashlib
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable

from applications.tools.database import Database, Migration
from applications.tools.errors import BadRequest
from applications.tools.validation import new_id, utc_now

from core.state import Action, Scenario, to_primitive
from services.match import MissionSession, MissionView, SessionCheckpoint
from services.replay import MAX_REPLAY_BYTES
from utils.pp_errors import (
    APIRequestError, CheckpointIntegrityError, IdempotencyConflictError, MatchStateError,
    ApplicationStartupError, MissionCapacityError, MissionNotFoundError, PPError,
)
from utils.pp_helpers import (
    canonical_json_bytes, canonical_sha256, decode_canonical_object,
    is_sha256_digest, require_object_fields, strict_record_id,
)

PARTICIPANT = "local-operator"
MAX_PENDING_BYTES = 16 * 1024
MAX_RECEIPT_BYTES = 4096
MIGRATIONS = (
    Migration(1, "Versioned Parallax missions and command receipts", (
        """CREATE TABLE missions (
            id TEXT PRIMARY KEY, scenario_id TEXT NOT NULL, revision INTEGER NOT NULL CHECK(revision >= 0),
            phase TEXT NOT NULL CHECK(phase IN ('planning','review','terminal')),
            outcome TEXT NOT NULL CHECK(outcome IN ('active','victory','complete','collapse')),
            round_no INTEGER NOT NULL CHECK(round_no >= 1),
            committed INTEGER NOT NULL CHECK(committed IN (0,1)),
            replay BLOB NOT NULL, pending BLOB, digest TEXT NOT NULL,
            created_at TEXT NOT NULL, updated_at TEXT NOT NULL,
            CHECK((pending IS NULL AND committed = 0) OR (pending IS NOT NULL AND committed = 1))
        )""",
        "CREATE INDEX missions_updated ON missions(updated_at DESC, id)",
        """CREATE TABLE command_receipts (
            request_id TEXT PRIMARY KEY, fingerprint TEXT NOT NULL,
            receipt BLOB NOT NULL, digest TEXT NOT NULL
        )""",
    )),
)


@dataclass(frozen=True)
class MutationReceipt:
    request_id: str
    operation: str
    match_id: str
    revision: int
    phase: str
    outcome: str
    committed: bool
    deleted: bool


def _receipt(request_id: str, operation: str, view: MissionView,
             *, deleted: bool = False) -> MutationReceipt:
    return MutationReceipt(
        request_id, operation, view.match_id, view.revision + int(deleted),
        view.observation.phase, view.observation.outcome, view.committed, deleted,
    )


def _valid_receipt_lifecycle(result: MutationReceipt) -> bool:
    """Verify operation-specific revision and phase after structural checks."""
    op, phase, rev = result.operation, result.phase, result.revision
    if op == "create":
        return rev == 0 and phase == "planning" and not result.committed
    if op == "commit":
        return rev % 3 == 1 and phase == "planning" and result.committed
    if op == "resolve":
        return rev % 3 == 2 and phase in ("review", "terminal") and not result.committed
    if op == "advance":
        return rev >= 3 and rev % 3 == 0 and phase == "planning" and not result.committed
    if op == "delete":
        # Deletion increments the prior unlocked revision in the receipt.
        return rev >= 1 and not result.committed and (
            (phase == "planning" and rev % 3 == 1)
            or (phase in ("review", "terminal") and rev % 3 == 0)
        )
    return False


def _snapshot_digest(match_id: str, revision: int, replay: bytes, pending: bytes | None) -> str:
    return canonical_sha256({
        "version": 1, "match_id": match_id, "participant": PARTICIPANT,
        "revision": revision, "replay_sha256": hashlib.sha256(replay).hexdigest(),
        "pending_sha256": None if pending is None else hashlib.sha256(pending).hexdigest(),
    })


def _columns(session: MissionSession) -> tuple[MissionView, bytes, bytes | None, str]:
    snapshot = session.trusted_snapshot()
    view = session.view(snapshot.match_id, PARTICIPANT)
    pending = (None if snapshot.pending_actions is None else
               canonical_json_bytes({"actions": to_primitive(snapshot.pending_actions)}))
    digest = _snapshot_digest(snapshot.match_id, snapshot.revision, snapshot.replay, pending)
    return view, snapshot.replay, pending, digest


def _restore(row: dict[str, Any]) -> MissionSession:
    """Check integrity before reconstructing a real engine session."""
    try:
        strict_record_id(row["id"], "match_id")
        replay, pending = row["replay"], row["pending"]
        if (type(replay) is not bytes or not 0 < len(replay) <= MAX_REPLAY_BYTES
                or (pending is not None and (type(pending) is not bytes or len(pending) > MAX_PENDING_BYTES))
                or not is_sha256_digest(row["digest"])
                or row["digest"] != _snapshot_digest(row["id"], row["revision"], replay, pending)):
            raise CheckpointIntegrityError("Stored checkpoint digest or size is invalid.")
        actions = None
        if pending is not None:
            doc = require_object_fields(decode_canonical_object(pending, max_bytes=MAX_PENDING_BYTES), {"actions"})
            if type(doc["actions"]) is not list:
                raise ValueError("Invalid stored action collection.")
            actions = tuple(Action(**require_object_fields(item, {"kind", "target", "destination"}))
                            for item in doc["actions"])
        session = MissionSession.restore_snapshot(SessionCheckpoint(
            row["id"], PARTICIPANT, row["revision"], replay, actions,
        ))
        view = session.view(row["id"], PARTICIPANT)
        o = view.observation
        if (row["scenario_id"], row["phase"], row["outcome"], row["round_no"], row["committed"]) != (
            o.scenario_id, o.phase, o.outcome, o.round, int(view.committed)
        ):
            raise CheckpointIntegrityError("Stored mission summary disagrees with its checkpoint.")
        return session
    except CheckpointIntegrityError:
        raise
    except (BadRequest, PPError, ValueError, TypeError, KeyError) as exc:
        raise CheckpointIntegrityError("Stored mission could not be verified.") from exc


class MissionStore:
    """Durable single-operator repository; SQLite serializes competing writers."""

    def __init__(self, path: Path, *, max_matches: int):
        if type(max_matches) is not int or not 1 <= max_matches <= 10000:
            raise ValueError("max_matches must be between 1 and 10000.")
        self._max_matches = max_matches
        self._db = Database(path, MIGRATIONS, backups_dir=path.parent / "backups")
        try:
            if str(self._db.scalar("PRAGMA journal_mode")).lower() != "wal":
                raise ApplicationStartupError("Mission database requires WAL-capable local storage.")
            self._db.execute("PRAGMA synchronous=FULL")
        except BaseException:
            self._db.close()
            raise

    def close(self) -> None:
        self._db.close()

    @staticmethod
    def _read_receipt(request_id: str, previous: dict[str, Any]) -> MutationReceipt:
        try:
            document = decode_canonical_object(previous["receipt"], max_bytes=MAX_RECEIPT_BYTES)
            if (not is_sha256_digest(previous["fingerprint"])
                    or previous["digest"] != canonical_sha256({
                        "fingerprint": previous["fingerprint"], "receipt": document
                    })):
                raise CheckpointIntegrityError("Stored command receipt digest is invalid.")
            result = MutationReceipt(**document)
            for value in (result.request_id, result.match_id):
                strict_record_id(value)
            if (result.request_id != request_id or type(result.revision) is not int
                    or not 0 <= result.revision <= 600
                    or result.operation not in ("create", "commit", "resolve", "advance", "delete")
                    or result.phase not in ("planning", "review", "terminal")
                    or result.outcome not in ("active", "victory", "complete", "collapse")
                    or (result.phase == "terminal") != (result.outcome != "active")
                    or type(result.committed) is not bool or type(result.deleted) is not bool
                    or result.deleted != (result.operation == "delete")
                    or not _valid_receipt_lifecycle(result)):
                raise CheckpointIntegrityError("Stored command receipt is invalid.")
            return result
        except CheckpointIntegrityError:
            raise
        except (BadRequest, ValueError, TypeError, KeyError) as exc:
            raise CheckpointIntegrityError("Stored command receipt is invalid.") from exc

    def audit(self) -> dict[str, int]:
        """Verify SQLite plus each saved engine state and immutable receipt."""
        with self._db.transaction():
            if self._db.integrity() != "ok":
                raise CheckpointIntegrityError("Mission database integrity check failed.")
            missions = receipts = 0
            # Fetch only IDs, then one bounded private record at a time.
            for row in self._db.rows("SELECT id FROM missions ORDER BY id"):
                self.session(row["id"])
                missions += 1
            cursor = ""
            while True:
                page = self._db.rows(
                    "SELECT request_id FROM command_receipts WHERE request_id > ? ORDER BY request_id LIMIT 256",
                    (cursor,))
                if not page:
                    break
                for item in page:
                    cursor = item["request_id"]
                    previous = self._db.row(
                        "SELECT fingerprint, receipt, digest FROM command_receipts WHERE request_id = ?", (cursor,))
                    self._read_receipt(cursor, previous)
                    receipts += 1
            if receipts != self._db.scalar("SELECT COUNT(*) FROM command_receipts"):
                raise CheckpointIntegrityError("Command receipt inventory is inconsistent.")
            return {"missions": missions, "receipts": receipts}

    def _row(self, match_id: str) -> dict[str, Any]:
        strict_record_id(match_id, "match_id")
        row = self._db.row("SELECT * FROM missions WHERE id = ?", (match_id,))
        if row is None:
            raise MissionNotFoundError("Mission not found.")
        return row

    def session(self, match_id: str) -> MissionSession:
        # A detached immutable SQLite row is a coherent snapshot. Readers need
        # not hold a write transaction during expensive replay or forecasting.
        return _restore(self._row(match_id))

    def list(self, *, offset: int, limit: int) -> dict[str, Any]:
        with self._db.transaction():
            total = self._db.scalar("SELECT COUNT(*) FROM missions")
            rows = self._db.rows(
                """SELECT id AS match_id, scenario_id, revision, phase, outcome, round_no AS round,
                          committed, created_at, updated_at
                   FROM missions ORDER BY updated_at DESC, id LIMIT ? OFFSET ?""", (limit, offset))
        for row in rows:
            row["committed"] = bool(row["committed"])
        return {"items": rows, "total": total, "offset": offset, "limit": limit}

    def _decide(self, request_id: str, operation: str, payload: dict[str, Any],
                apply: Callable[[], MutationReceipt]) -> MutationReceipt:
        strict_record_id(request_id, "request_id")
        fingerprint = canonical_sha256({"operation": operation, "payload": payload})
        with self._db.transaction():
            previous = self._db.row(
                "SELECT fingerprint, receipt, digest FROM command_receipts WHERE request_id = ?", (request_id,))
            if previous is not None:
                result = self._read_receipt(request_id, previous)
                if previous["fingerprint"] != fingerprint:
                    raise IdempotencyConflictError("This request ID was already used for a different command.")
                return result
            result = apply()
            document = to_primitive(result)
            raw = canonical_json_bytes(document)
            digest = canonical_sha256({"fingerprint": fingerprint, "receipt": document})
            self._db.execute("INSERT INTO command_receipts VALUES (?, ?, ?, ?)",
                             (request_id, fingerprint, raw, digest))
            return result

    def create(self, request_id: str, scenario_id: str,
               lookup: Callable[[str], Scenario]) -> MutationReceipt:
        def apply() -> MutationReceipt:
            if self._db.scalar("SELECT COUNT(*) FROM missions") >= self._max_matches:
                raise MissionCapacityError("Stored mission limit reached. Delete an unused mission first.")
            scenario = lookup(scenario_id)
            session = MissionSession(new_id(), PARTICIPANT, scenario)
            view, replay, pending, digest = _columns(session)
            now = utc_now()
            o = view.observation
            self._db.execute(
                """INSERT INTO missions (id, scenario_id, revision, phase, outcome, round_no,
                   committed, replay, pending, digest, created_at, updated_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (view.match_id, o.scenario_id, view.revision, o.phase, o.outcome, o.round,
                 int(view.committed), replay, pending, digest, now, now))
            return _receipt(request_id, "create", view)
        # Lookup occurs only for a new command, preserving retries even if the
        # server's scenario catalog changed since the original creation.
        return self._decide(request_id, "create", {"scenario_id": scenario_id}, apply)

    def mutate(self, match_id: str, request_id: str, operation: str,
               revision: int, *, token: str | None = None,
               actions: list[dict[str, Any]] | None = None) -> MutationReceipt:
        strict_record_id(match_id, "match_id")
        if operation not in ("commit", "resolve", "advance", "delete"):
            raise APIRequestError("Unsupported mission mutation.")
        if type(revision) is not int or not 0 <= revision <= 600:
            raise APIRequestError("Invalid mission revision.")
        if operation == "commit":
            if not is_sha256_digest(token) or type(actions) is not list:
                raise APIRequestError("Commit requires an observation token and action array.")
        elif token is not None or actions is not None:
            raise APIRequestError("This operation does not accept a token or actions.")
        def apply() -> MutationReceipt:
            session = self.session(match_id)
            if operation == "commit":
                view = session.commit(match_id, PARTICIPANT, revision, token, actions)
            elif operation == "resolve":
                view = session.resolve(match_id, PARTICIPANT, revision)
            elif operation == "advance":
                view = session.advance(match_id, PARTICIPANT, revision)
            else:
                view = session.view(match_id, PARTICIPANT)
                if view.revision != revision or type(revision) is not int:
                    raise MatchStateError("Mission revision is stale.")
                if view.committed:
                    raise MatchStateError("Resolve the committed batch before deleting the mission.")
                cursor = self._db.execute("DELETE FROM missions WHERE id = ? AND revision = ?", (match_id, revision))
                if cursor.rowcount != 1:
                    raise MatchStateError("Mission changed before deletion.")
                return _receipt(request_id, operation, view, deleted=True)
            saved, replay, pending, digest = _columns(session)
            if saved != view:
                raise CheckpointIntegrityError("Session changed while capturing its checkpoint.")
            o = saved.observation
            cursor = self._db.execute(
                """UPDATE missions SET revision = ?, phase = ?, outcome = ?, round_no = ?,
                   committed = ?, replay = ?, pending = ?, digest = ?, updated_at = ?
                   WHERE id = ? AND revision = ?""",
                (saved.revision, o.phase, o.outcome, o.round, int(saved.committed),
                 replay, pending, digest, utc_now(), match_id, revision))
            if cursor.rowcount != 1:
                raise MatchStateError("Mission changed before persistence.")
            return _receipt(request_id, operation, saved)
        return self._decide(request_id, operation, {
            "match_id": match_id, "revision": revision, "token": token, "actions": actions,
        }, apply)
