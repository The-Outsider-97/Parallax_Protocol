"""Versioned, bounded, integer-domain IPC for the trusted SLAI worker.

Only public observation-derived facts and legal intent availability cross this
boundary. No executable payloads, private scenario, paths or authoritative state.
"""
from __future__ import annotations

import re

from controllers.startup_diagnostics import validate_diagnostic

from utils.pp_helpers import (
    canonical_json_bytes, canonical_sha256, decode_canonical_object,
    is_sha256_digest, require_object_fields,
)

VERSION = "pp-controller-3"
MAX_FRAME = 128 * 1024
# Reviewed runtime candidates. Host verifies the exact clean checkout, then
# the real integration gate establishes runtime compatibility for that revision.
SLAI_REVISION = "c0205ede00679b7b19180d26098ee0f8b27a8b7e"
SLAI_LEGACY_REVISION = "c8c30da9754040e9a6edb1dbb3fc9e6b0a3e319e"
SLAI_ALLOWED_REVISIONS = frozenset({SLAI_REVISION, SLAI_LEGACY_REVISION})
AGENT_OPERATIONS = {"reasoning": "forward_chaining", "planning": "decompose_task"}
INTENTS = ("recover", "support", "investigate", "contain", "maintain", "hold")
INTENT_KINDS = {
    "recover": frozenset({"repair"}),
    "support": frozenset({"negotiate", "reserve"}),
    "investigate": frozenset({"audit"}),
    "contain": frozenset({"quarantine", "reroute", "shed"}),
    "maintain": frozenset({"stabilize", "hard_reset", "overhaul"}),
    "hold": frozenset(),
}
GRID_FACTS = frozenset({
    "discrepancy", "shortfall", "hostile", "scarce", "offline", "late",
})
RELAY_FACTS = frozenset({"unverified", "at_cap", "rising", "degrading", "offline", "disclosed_shock",
    "damaged", "loaded", "coupled_risk"})
CONCLUSIONS = frozenset({"suspect", "pressure", "recover", "support", "investigate", "contain", "maintain"})
ID = re.compile(r"[0-9a-f]{32}\Z")
RELAY = re.compile(r"relay-(0|[1-9][0-9]?)\Z")


def frame(value: dict) -> bytes:
    raw = canonical_json_bytes(value)
    if len(raw) >= MAX_FRAME:
        raise ValueError("Controller frame exceeds byte limit.")
    return raw + b"\n"


def decode_frame(raw: bytes) -> dict:
    if (type(raw) is not bytes or not raw or len(raw) > MAX_FRAME
            or not raw.endswith(b"\n") or b"\n" in raw[:-1]):
        raise ValueError("Controller frame absent, truncated or too large.")
    return decode_canonical_object(raw[:-1], max_bytes=MAX_FRAME)


def read_frame(stream) -> dict:
    return decode_frame(stream.readline(MAX_FRAME + 1))


def write_frame(stream, value: dict) -> None:
    """Emit one complete frame even if the raw pipe performs a short write."""
    remaining = memoryview(frame(value))
    while remaining:
        count = stream.write(remaining)
        if type(count) is not int or not 0 < count <= len(remaining):
            raise OSError("Worker response pipe failed to make progress.")
        remaining = remaining[count:]
    stream.flush()


def valid_runtime_identity(value: object) -> bool:
    """A reviewed revision or an explicitly unqualified native runtime fingerprint."""
    return isinstance(value, str) and (value in SLAI_ALLOWED_REVISIONS or
        re.fullmatch(r"local(?:-v2)?:[0-9a-f]{40}:[0-9a-f]{64}", value) is not None)


def startup_message(revision: str, mode: str, *, error: str | None = None,
                    diagnostic: dict | None = None) -> dict:
    if not valid_runtime_identity(revision) or mode not in ("reasoning", "full"):
        raise ValueError("Invalid worker startup identity.")
    identity = {"protocol": VERSION, "revision": revision, "mode": mode}
    if error is not None:
        if error not in ("dependency_missing", "initialization_failed"):
            raise ValueError("Invalid worker startup error.")
        return {**identity, "status": "error", "error": error,
                **({"diagnostic": validate_diagnostic(diagnostic)} if diagnostic is not None else {})}
    if diagnostic is not None:
        raise ValueError("A ready worker cannot carry a startup failure diagnostic.")
    return {**identity, "status": "ready",
            "agents": ["reasoning", "planning"] if mode == "full" else ["reasoning"]}


def startup_response(value: dict, revision: str, mode: str) -> dict:
    """Bind a ready/error response to the selected runtime, mode and protocol."""
    if type(value) is not dict:
        raise ValueError("Invalid worker startup response.")
    expected = startup_message(revision, mode, error=value.get("error") if value.get("status") == "error" else None,
                               diagnostic=value.get("diagnostic"))
    if value != expected:
        raise ValueError("Worker startup response does not match the requested runtime.")
    return value


def feature_digest(features: dict) -> str:
    return canonical_sha256(features)


def validate_features(features: dict) -> dict:
    require_object_fields(features, {"relay_count", "facts", "available_intents"})
    n = features["relay_count"]
    facts = features["facts"]
    intents = features["available_intents"]
    if (type(n) is not int or not 2 <= n <= 64
            or type(facts) is not list or len(facts) > len(GRID_FACTS) + n * len(RELAY_FACTS)
            or type(intents) is not list or not intents
            or any(type(x) is not str or x not in INTENTS for x in intents)
            or intents != [x for x in INTENTS if x in intents] or "hold" not in intents):
        raise ValueError("Invalid controller features.")
    previous = None
    for fact in facts:
        if type(fact) is not list or len(fact) != 2 or any(type(x) is not str for x in fact):
            raise ValueError("Invalid controller fact.")
        subject, predicate = fact
        match = RELAY.fullmatch(subject)
        if not ((subject == "grid" and predicate in GRID_FACTS)
                or (match and int(match.group(1)) < n and predicate in RELAY_FACTS)):
            raise ValueError("Unsupported controller fact.")
        key = tuple(fact)
        if previous is not None and key <= previous:
            raise ValueError("Controller facts are not canonical.")
        previous = key
    return features


def request(value: dict) -> dict:
    require_object_fields(value, {"protocol", "op", "request_id", "observation_token",
                                  "feature_digest", "features", "mode"})
    if (value["protocol"] != VERSION or value["op"] != "decide"
            or type(value["request_id"]) is not str or not ID.fullmatch(value["request_id"])
            or not is_sha256_digest(value["observation_token"])
            or not is_sha256_digest(value["feature_digest"])
            or value["mode"] not in ("reasoning", "full")):
        raise ValueError("Invalid controller request.")
    features = validate_features(value["features"])
    if feature_digest(features) != value["feature_digest"]:
        raise ValueError("Controller feature digest mismatch.")
    return value


def binding(req: dict) -> dict:
    return {k: req[k] for k in ("protocol", "request_id", "observation_token", "feature_digest", "mode")}


def response(value: dict, req: dict) -> dict:
    keys = set(binding(req))
    require_object_fields(value, keys | {"status"}, optional={"result", "error"})
    if any(value[k] != v for k, v in binding(req).items()):
        raise ValueError("Controller response binding mismatch.")
    if value["status"] == "error":
        if set(value) != keys | {"status", "error"} or value["error"] not in (
                "reasoning_failed", "planning_failed", "invalid_request"):
            raise ValueError("Invalid controller error.")
        return value
    if value["status"] != "ok" or set(value) != keys | {"status", "result"}:
        raise ValueError("Invalid controller response.")
    result = require_object_fields(value["result"], {"intent", "targets", "agents", "conclusions", "calls"})
    expected = ["reasoning"] if req["mode"] == "reasoning" else ["reasoning", "planning"]
    if (result["agents"] != expected or result["intent"] not in req["features"]["available_intents"]
            or type(result["targets"]) is not list
            or any(type(x) is not int or not 0 <= x < req["features"]["relay_count"] for x in result["targets"])
            or result["targets"] != sorted(set(result["targets"]))
            or type(result["conclusions"]) is not list
            or any(type(x) is not str or x not in CONCLUSIONS for x in result["conclusions"])
            or result["conclusions"] != sorted(set(result["conclusions"]))):
        raise ValueError("Invalid controller decision.")
    supported = set(result["conclusions"]).intersection(req["features"]["available_intents"])
    if (supported and result["intent"] not in supported
            or not supported and result["intent"] != "hold"):
        raise ValueError("Controller intent is not supported by its reported conclusions.")
    calls = result["calls"]
    if type(calls) is not list or len(calls) != len(expected):
        raise ValueError("Controller call evidence is incomplete.")
    for call, agent in zip(calls, expected, strict=True):
        require_object_fields(call, {"agent", "operation", "elapsed_us"})
        if (call["agent"] != agent or call["operation"] != AGENT_OPERATIONS[agent]
                or type(call["elapsed_us"]) is not int
                or not 0 <= call["elapsed_us"] <= 600_000_000):
            raise ValueError("Invalid agent call evidence.")
    return value
