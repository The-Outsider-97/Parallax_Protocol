"""Pure shared Parallax primitives; no game rules, I/O or mutable global state.

The authoritative rules modules own action legality, resource accounting,
observation construction and physics. Generic request validation, storage,
logging and configuration belong to SLAI's shared tools.
"""
from __future__ import annotations

import hashlib
import json
import math
import re
from typing import Any

from applications.tools.validation import record_id
from applications.tools.errors import BadRequest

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


def is_utf8_text(value: Any) -> bool:
    """True only for a string that can be encoded as strict UTF-8."""
    if type(value) is not str:
        return False
    try:
        value.encode("utf-8", errors="strict")
    except UnicodeError:
        return False
    return True


def _validate_json_domain(value: Any, depth: int = 0, *, canonical: bool = True) -> None:
    if depth > MAX_CANONICAL_DEPTH:
        raise CanonicalEncodingError("JSON data is nested too deeply.")
    kind = type(value)
    if value is None or kind is bool:
        return
    if kind is int:
        if canonical and not -MAX_SAFE_INTEGER <= value <= MAX_SAFE_INTEGER:
            raise CanonicalEncodingError("Canonical integer is outside the safe range.")
        return
    if not canonical and kind is float and math.isfinite(value):
        return
    if kind is str:
        if not is_utf8_text(value):
            raise CanonicalEncodingError("JSON text is not valid UTF-8.")
        return
    if kind is list:
        for item in value:
            _validate_json_domain(item, depth + 1, canonical=canonical)
        return
    if kind is dict:
        for key, item in value.items():
            if type(key) is not str:
                raise CanonicalEncodingError("Canonical mapping keys must be strings.")
            _validate_json_domain(key, depth + 1, canonical=canonical)
            _validate_json_domain(item, depth + 1, canonical=canonical)
        return
    raise CanonicalEncodingError("Unsupported JSON value domain.")


def canonical_json_bytes(value: Any) -> bytes:
    """Encode already-normalized authoritative data for replay/hash identity.

    Contract: strict JSON types, safe integers, Unicode code-point key ordering,
    UTF-8, no insignificant whitespace, no normalization of strings, no floats.
    List order is preserved; callers explicitly sort semantically unordered
    collections before calling. This is Parallax's encoding, not RFC 8785/JCS.
    """
    _validate_json_domain(value)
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


def _parse_json(data: bytes) -> Any:
    if type(data) is not bytes:
        raise ValueError("JSON input must be bytes.")
    try:
        return json.loads(
            data.decode("utf-8", errors="strict"),
            object_pairs_hook=_unique_pairs,
            parse_float=_finite_float,
            parse_constant=_reject_constant,
        )
    except RecursionError as exc:
        raise ValueError("JSON data is nested too deeply.") from exc


def decode_json(data: bytes) -> Any:
    """Strict UTF-8 JSON reader for bounded, data-only inputs.

    Model parameters may contain finite floats and integers outside the
    canonical safe range. Reject duplicate keys, non-finite numbers, lone
    surrogates and nesting beyond MAX_CANONICAL_DEPTH. Callers own byte
    limits, policy schema validation and domain-specific error translation.
    """
    try:
        value = _parse_json(data)
        _validate_json_domain(value, canonical=False)
        return value
    except CanonicalEncodingError as exc:
        raise ValueError("Invalid JSON value domain.") from exc


def strict_record_id(value: Any, label: str = "id") -> str:
    """Shared SLAI opaque ID, tightened to exactly 32 characters.

    Used by both the HTTP and persistence boundaries. The shared validator
    owns identifier syntax; the explicit length prevents end-anchor aliases.
    """
    result = record_id(value, label)
    if len(result) != 32:
        raise BadRequest(f"{label} is not a valid identifier")
    return result


def is_sha256_digest(value: Any) -> bool:
    """A canonical lowercase SHA-256 hex identifier, without coercion."""
    return type(value) is str and re.fullmatch(r"[0-9a-f]{64}", value) is not None


def require_object_fields(value: Any, required: set[str], *,
                          optional: set[str] | None = None) -> dict[str, Any]:
    """Strict object schema; do not echo arbitrary untrusted field names."""
    if type(value) is not dict:
        raise ValueError("Expected a JSON object.")
    names = set(value)
    if not required <= names <= required | (optional or set()):
        raise ValueError("Object contains missing or unsupported fields.")
    return value


def decode_canonical_object(data: bytes, *, max_bytes: int) -> dict[str, Any]:
    """Decode bounded integer-domain JSON; no floats, surrogates or duplicate keys.

    Unlike canonical_json_bytes, input key order and whitespace are irrelevant.
    Errors are ValueError so API/storage callers can classify the boundary.
    """
    if type(max_bytes) is not int or max_bytes <= 0:
        raise ValueError("Invalid byte limit.")
    if type(data) is not bytes or not 0 < len(data) <= max_bytes:
        raise ValueError("JSON body is empty or outside its size limit.")
    try:
        value = _parse_json(data)
        _validate_json_domain(value)
    except (ValueError, RecursionError, CanonicalEncodingError) as exc:
        raise ValueError("Invalid integer-domain JSON.") from exc
    if type(value) is not dict:
        raise ValueError("Expected a JSON object.")
    return value


def allocate_proportionally(requests: tuple[int, ...], capacity: int) -> tuple[int, ...]:
    """Proportional integer floors, then residual units in input order.

    Callers supply a canonical request order. No allocation exceeds its
    request, and the sum equals min(capacity, sum(requests)). Python uses
    exact integer intermediates; a port must preserve that arithmetic.
    """
    if type(requests) is not tuple:
        raise StateInvariantError("Allocation requires an ordered tuple.")
    _safe_integer(capacity)
    for value in requests:
        _safe_integer(value)
    if capacity < 0 or any(value < 0 for value in requests):
        raise StateInvariantError("Allocation requires nonnegative inputs.")
    total = sum(requests)
    if total == 0:
        return (0,) * len(requests)
    budget = min(capacity, total)
    values = [value * budget // total for value in requests]
    residual = budget - sum(values)
    for i, request in enumerate(requests):
        if residual and values[i] < request:
            values[i] += 1
            residual -= 1
    if residual or sum(values) != budget:
        raise StateInvariantError("Allocation did not conserve capacity.")
    return tuple(values)


__all__ = [
    "MAX_SAFE_INTEGER",
    "MAX_CANONICAL_DEPTH",
    "clamp_int",
    "floor_div",
    "round_half_up",
    "canonical_edge",
    "is_utf8_text",
    "canonical_json_bytes",
    "canonical_sha256",
    "decode_json",
    "strict_record_id",
    "is_sha256_digest",
    "require_object_fields",
    "decode_canonical_object",
    "allocate_proportionally",
]
