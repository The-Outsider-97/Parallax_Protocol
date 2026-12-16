"""Pure shared Parallax primitives; no game rules, I/O or mutable global state.

The authoritative rules modules own action legality, resource accounting,
observation construction and physics. Generic request validation, storage,
logging and configuration belong to SLAI's shared tools.
"""
from __future__ import annotations

import hashlib
import json
import math
from typing import Any

from .pp_errors import CanonicalEncodingError, StateInvariantError

MAX_SAFE_INTEGER = (1 << 53) - 1
MAX_CANONICAL_DEPTH = 64


def _safe_integer(value: int) -> None:
    if type(value) is not int or not -MAX_SAFE_INTEGER <= value <= MAX_SAFE_INTEGER:
        raise StateInvariantError("Expected a cross-runtime safe integer.")


def clamp_int(value: int, lower: int, upper: int) -> int:
    """Clamp an integer to inclusive bounds; reject invalid bounds and bools."""
    for item in (value, lower, upper):
        _safe_integer(item)
    if lower > upper:
        raise StateInvariantError("Invalid integer bounds.")
    return min(upper, max(lower, value))


def floor_div(numerator: int, denominator: int) -> int:
    """Nonnegative integer division, rounded toward zero (equivalently floor)."""
    _safe_integer(numerator)
    _safe_integer(denominator)
    if numerator < 0 or denominator <= 0:
        raise StateInvariantError("Division requires n >= 0 and d > 0.")
    return numerator // denominator


def round_half_up(numerator: int, denominator: int) -> int:
    """Round a nonnegative rational to the nearest integer; ties round upward.

    Quotient/remainder avoids the overflow-prone expression 2*n + d.
    """
    quotient = floor_div(numerator, denominator)
    remainder = numerator % denominator
    return quotient + int(remainder >= denominator - remainder)


def canonical_edge(a: str, b: str) -> tuple[str, str]:
    """Identity of an undirected, non-self trunk, independent of input order."""
    if any(type(node) is not str or not node or node != node.strip()
           for node in (a, b)) or a == b:
        raise StateInvariantError("A trunk requires two distinct non-empty relay IDs.")
    return (a, b) if a < b else (b, a)


def _validate_canonical(value: Any, depth: int = 0) -> None:
    if depth > MAX_CANONICAL_DEPTH:
        raise CanonicalEncodingError("Canonical data is nested too deeply.")
    kind = type(value)
    if value is None or kind is bool:
        return
    if kind is int:
        if not -MAX_SAFE_INTEGER <= value <= MAX_SAFE_INTEGER:
            raise CanonicalEncodingError("Canonical integer is outside the safe range.")
        return
    if kind is str:
        try:
            value.encode("utf-8", errors="strict")
        except UnicodeError as exc:
            raise CanonicalEncodingError("Canonical text is not valid UTF-8.") from exc
        return
    if kind is list:
        for item in value:
            _validate_canonical(item, depth + 1)
        return
    if kind is dict:
        for key, item in value.items():
            if type(key) is not str:
                raise CanonicalEncodingError("Canonical mapping keys must be strings.")
            _validate_canonical(key, depth + 1)
            _validate_canonical(item, depth + 1)
        return
    raise CanonicalEncodingError("Canonical data must contain only JSON integer-domain types.")


def canonical_json_bytes(value: Any) -> bytes:
    """Encode already-normalized authoritative data for replay/hash identity.

    Contract: strict JSON types, safe integers, Unicode code-point key ordering,
    UTF-8, no insignificant whitespace, no normalization of strings, no floats.
    List order is preserved; callers explicitly sort semantically unordered
    collections before calling. This is Parallax's encoding, not RFC 8785/JCS.
    """
    _validate_canonical(value)
    return json.dumps(
        value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False
    ).encode("utf-8")


def canonical_sha256(value: Any) -> str:
    """SHA-256 of canonical JSON bytes; never disclose private-state digests."""
    return hashlib.sha256(canonical_json_bytes(value)).hexdigest()


def _unique_pairs(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("Duplicate JSON object key.")
        result[key] = value
    return result


def _finite_float(token: str) -> float:
    value = float(token)
    if not math.isfinite(value):
        raise ValueError("Non-finite JSON number.")
    return value


def _reject_constant(token: str) -> Any:
    raise ValueError("Non-finite JSON constant.")


def decode_json(data: bytes) -> Any:
    """Strict UTF-8 JSON reader for bounded, data-only inputs.

    Unlike canonical replay data, model parameters may contain finite floats.
    Reject duplicate object keys and non-finite numeric values. Callers own
    byte limits, schema validation and domain-specific error translation.
    """
    return json.loads(
        data.decode("utf-8", errors="strict"),
        object_pairs_hook=_unique_pairs,
        parse_float=_finite_float,
        parse_constant=_reject_constant,
    )


__all__ = [
    "MAX_SAFE_INTEGER",
    "MAX_CANONICAL_DEPTH",
    "clamp_int",
    "floor_div",
    "round_half_up",
    "canonical_edge",
    "canonical_json_bytes",
    "canonical_sha256",
    "decode_json",
]
