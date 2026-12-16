"""Strict Parallax v1 HTTP request contracts.

The shared SLAI Request owns bounded body reads and shared validation owns
generic scalar checks. This boundary additionally rejects ambiguous JSON,
unsupported fields and non-integer canonical data before command hashing.
"""
from __future__ import annotations

import re
from typing import Any

from applications.tools.server import Request
from applications.tools.validation import integer, record_id, text

from utils.pp_errors import APIRequestError
from utils.pp_helpers import decode_canonical_object, is_sha256_digest, require_object_fields

MAX_API_BODY = 64 * 1024
MAX_BATCH_ACTIONS = 12
MAX_REVISION = 600  # core scenario maximum: 200 rounds, three lifecycle changes per round
MAX_LIST_LIMIT = 100
MAX_DEBRIEF_LIMIT = 10
MAX_FORECAST_HORIZON = 10
MAX_FORECAST_HYPOTHESES = 128
MAX_FORECAST_NODES = 100000

_SCENARIO_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,63}\Z")
_QUERY_INT = re.compile(r"[0-9]{1,10}\Z")


def opaque_id(value: Any, label: str) -> str:
    """Use SLAI record identifiers; additionally reject trailing newline aliases."""
    result = record_id(value, label)
    if len(result) != 32:
        raise APIRequestError(f"{label} is not a valid identifier.")
    return result


def scenario_id(value: Any) -> str:
    result = text(value, "scenario_id", 64)
    if result != value or not _SCENARIO_ID.fullmatch(result):
        raise APIRequestError("Invalid scenario identifier.")
    return result


def request_id(body: dict[str, Any]) -> str:
    return opaque_id(body["request_id"], "request_id")


def match_id(request: Request) -> str:
    return opaque_id(request.params.get("match_id"), "match_id")


def revision(body: dict[str, Any]) -> int:
    return integer(body["revision"], "revision", 0, MAX_REVISION)


def observation_token(body: dict[str, Any]) -> str:
    token = body["observation_token"]
    if not is_sha256_digest(token):
        raise APIRequestError("Invalid observation token.")
    return token


def actions(body: dict[str, Any]) -> list[dict[str, Any]]:
    batch = body["actions"]
    if type(batch) is not list or len(batch) > MAX_BATCH_ACTIONS:
        raise APIRequestError("Actions must be an array containing at most twelve operations.")
    if any(type(action) is not dict for action in batch):
        raise APIRequestError("Each action must be a JSON object.")
    # The core's action validator is authoritative for kinds, fields, targets,
    # legal combinations and resource costs. Do not copy its rule table here.
    return batch


def read_object(request: Request, required: set[str], *,
                optional: set[str] | None = None) -> dict[str, Any]:
    """Accept only a complete UTF-8 application/json integer-domain object."""
    if request.query:
        raise APIRequestError("Query parameters are not supported for this operation.")
    media = request.headers.get("content-type", "").lower().strip()
    if media not in ("application/json", "application/json; charset=utf-8",
                     "application/json;charset=utf-8"):
        raise APIRequestError("Content-Type must be application/json with UTF-8 encoding.")
    if request.headers.get("content-encoding", "identity").lower() != "identity":
        raise APIRequestError("Compressed request bodies are not supported.")
    if "transfer-encoding" in request.headers:
        raise APIRequestError("Transfer-Encoding is not supported.")
    raw = request.bytes(MAX_API_BODY)
    try:
        body = decode_canonical_object(raw, max_bytes=MAX_API_BODY)
        return require_object_fields(body, required, optional=optional)
    except ValueError as exc:
        raise APIRequestError("Request body must be valid JSON with exactly the supported fields.") from exc


def read_query(request: Request, allowed: set[str]) -> None:
    if request.length or "transfer-encoding" in request.headers:
        raise APIRequestError("Read requests must not contain a body.")
    if not set(request.query) <= allowed:
        raise APIRequestError("Unsupported query parameter.")


def query_int(request: Request, name: str, default: int, low: int, high: int) -> int:
    if name not in request.query:
        return default
    raw = request.query[name]
    if type(raw) is not str or not _QUERY_INT.fullmatch(raw):
        raise APIRequestError(f"{name} must be a whole number.")
    return integer(int(raw), name, low, high)


def forecast_options(body: dict[str, Any]) -> dict[str, int]:
    return {
        "horizon": integer(body.get("horizon", 5), "horizon", 1, MAX_FORECAST_HORIZON),
        "max_hypotheses": integer(body.get("max_hypotheses", 64), "max_hypotheses", 1, MAX_FORECAST_HYPOTHESES),
        "node_budget": integer(body.get("node_budget", MAX_FORECAST_NODES), "node_budget", 1, MAX_FORECAST_NODES),
    }
