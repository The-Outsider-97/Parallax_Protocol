"""Versioned, bounded, integer-domain IPC for the trusted SLAI worker.

Only public observation-derived facts and legal intent availability cross this
boundary. No executable payloads, private scenario, paths or authoritative state.
"""
from __future__ import annotations

import re

from utils.pp_helpers import (
    canonical_json_bytes, canonical_sha256, decode_canonical_object,
    is_sha256_digest, require_object_fields,
)

VERSION = "pp-controller-1"
MAX_FRAME = 128 * 1024
SLAI_REVISION = "c8c30da9754040e9a6edb1dbb3fc9e6b0a3e319e"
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
RELAY_FACTS = frozenset({"unverified", "at_cap", "rising", "degrading", "offline", "disclosed_shock"})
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


def feature_digest(features: dict) -> str:
    return canonical_sha256(features)


def validate_features(features: dict) -> dict:
    require_object_fields(features, {"relay_count", "facts", "available_intents"})
    n = features["relay_count"]
    facts = features["facts"]
    intents = features["available_intents"]
    if (type(n) is not int or not 2 <= n <= 64
            or type(facts) is not list or len(facts) > 6 + n * 6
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
    result = require_object_fields(value["result"], {"intent", "targets", "agents", "conclusions"})
    expected = ["reasoning"] if req["mode"] == "reasoning" else ["reasoning", "planning"]
    if (result["agents"] != expected or result["intent"] not in req["features"]["available_intents"]
            or type(result["targets"]) is not list
            or any(type(x) is not int or not 0 <= x < req["features"]["relay_count"] for x in result["targets"])
            or result["targets"] != sorted(set(result["targets"]))
            or type(result["conclusions"]) is not list
            or any(type(x) is not str or x not in CONCLUSIONS for x in result["conclusions"])
            or result["conclusions"] != sorted(set(result["conclusions"]))):
        raise ValueError("Invalid controller decision.")
    return value
