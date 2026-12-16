"""Local, versioned, integrity-checked Parallax controller model artifacts.

This module does not select policies, train models, import inference runtimes,
download artifacts or deserialize executable objects. Controller code owns
backend choice and inference. The manifest is trusted release metadata, not
an authorization or signature system. SHA-256 binds bytes to that metadata;
it does not authenticate a manifest that an attacker can also rewrite.

One ModelRegistry instance freezes the manifest. Each load verifies the exact
bytes returned to the caller, avoiding verification followed by a second read.
The models directory and manifest must be administrator-controlled; untrusted
writers, including concurrent filesystem replacement, are outside this local
loader's trust boundary.
"""
from __future__ import annotations

import hashlib
import hmac
import re
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from types import MappingProxyType
from typing import Any

from .pp_errors import (
    ModelCompatibilityError,
    ModelIntegrityError,
    ModelManifestError,
    ModelNotFoundError,
)
from .pp_helpers import decode_json

DEFAULT_MODELS_DIR = Path(__file__).resolve().parents[1] / "models"
DEFAULT_MANIFEST_PATH = DEFAULT_MODELS_DIR / "manifest.json"
MANIFEST_SCHEMA_VERSION = 1
MAX_MANIFEST_BYTES = 1 << 20
DEFAULT_MAX_MODEL_BYTES = 64 << 20

_IDENTIFIER = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,127}\Z")
_DIGEST = re.compile(r"[0-9a-f]{64}\Z")
_FORMAT_SUFFIX = {"json": ".json", "safetensors": ".safetensors", "onnx": ".onnx"}
_FIELDS = frozenset({
    "id", "version", "format", "path", "sha256", "size_bytes", "contract"
})


@dataclass(frozen=True)
class ModelSpec:
    """Immutable declared identity; contract names are versioned by controllers."""

    id: str
    version: str
    format: str
    path: str
    sha256: str
    size_bytes: int
    contract: str


@dataclass(frozen=True)
class VerifiedModel:
    """Verified immutable bytes, not an initialized inference model."""

    spec: ModelSpec
    data: bytes

    def json_data(self) -> dict[str, Any]:
        """Decode a data-only JSON model mapping; validate its policy schema separately."""
        if self.spec.format != "json":
            raise ModelCompatibilityError("The selected artifact is not a JSON model.")
        try:
            value = decode_json(self.data)
        except (ValueError, RecursionError, UnicodeError) as exc:
            raise ModelIntegrityError("Invalid JSON model artifact.") from exc
        if not isinstance(value, dict):
            raise ModelIntegrityError("JSON model must contain an object.")
        return value


def _identifier(value: Any) -> bool:
    return type(value) is str and _IDENTIFIER.fullmatch(value) is not None


def _relative_path(value: Any) -> bool:
    if type(value) is not str or not value or len(value) > 512:
        return False
    # Manifest uses portable POSIX relative paths, including on Windows.
    if "\\" in value or ":" in value or any(ord(char) < 32 or ord(char) == 127 for char in value):
        return False
    pieces = value.split("/")
    return all(
        part not in ("", ".", "..")
        and part == part.rstrip(" .")
        and not PurePosixPath(part).is_absolute()
        for part in pieces
    )


def _read_bounded(path: Path, limit: int) -> bytes:
    if not path.is_file():
        raise OSError("Expected a regular file.")
    with path.open("rb") as stream:
        return stream.read(limit + 1)


def _parse_spec(value: Any, limit: int) -> ModelSpec:
    if type(value) is not dict or set(value) != _FIELDS:
        raise ModelManifestError("A model entry must contain exactly the version-1 fields.")
    if not all(_identifier(value[key]) for key in ("id", "version", "contract")):
        raise ModelManifestError("Invalid model ID, version or compatibility contract.")
    fmt = value["format"]
    if type(fmt) is not str or fmt not in _FORMAT_SUFFIX:
        raise ModelManifestError("Unsupported model artifact format.")
    if not _relative_path(value["path"]) or PurePosixPath(value["path"]).suffix != _FORMAT_SUFFIX[fmt]:
        raise ModelManifestError("Invalid model artifact path or extension.")
    if type(value["sha256"]) is not str or not _DIGEST.fullmatch(value["sha256"]):
        raise ModelManifestError("Model SHA-256 must be 64 lowercase hexadecimal characters.")
    if type(value["size_bytes"]) is not int or not 1 <= value["size_bytes"] <= limit:
        raise ModelManifestError("Model size is outside the configured limit.")
    return ModelSpec(**value)


class ModelRegistry:
    """Read a local manifest once; select exact versions without implicit fallback."""

    def __init__(
        self,
        manifest_path: str | Path = DEFAULT_MANIFEST_PATH,
        *,
        max_model_bytes: int = DEFAULT_MAX_MODEL_BYTES,
    ) -> None:
        if type(max_model_bytes) is not int or max_model_bytes <= 0:
            raise ValueError("max_model_bytes must be a positive integer.")
        self._max_model_bytes = max_model_bytes
        try:
            path = Path(manifest_path).expanduser().resolve(strict=True)
            self._root = path.parent
            raw = _read_bounded(path, MAX_MANIFEST_BYTES)
            if len(raw) > MAX_MANIFEST_BYTES:
                raise ModelManifestError("Model manifest exceeds its size limit.")
            document = decode_json(raw)
        except (OSError, RuntimeError, ValueError, RecursionError) as exc:
            raise ModelManifestError("Unable to read a valid local model manifest.") from exc

        if (
            type(document) is not dict
            or set(document) != {"schema_version", "models"}
            or type(document["schema_version"]) is not int
            or document["schema_version"] != MANIFEST_SCHEMA_VERSION
            or type(document["models"]) is not list
        ):
            raise ModelManifestError("Unsupported model manifest schema.")

        entries: dict[tuple[str, str], ModelSpec] = {}
        for value in document["models"]:
            spec = _parse_spec(value, max_model_bytes)
            key = (spec.id, spec.version)
            if key in entries:
                raise ModelManifestError("Duplicate model ID and version.")
            entries[key] = spec
        self._entries = MappingProxyType(entries)
        self._manifest_sha256 = hashlib.sha256(raw).hexdigest()

    @property
    def manifest_sha256(self) -> str:
        """Fingerprint of the exact manifest bytes used by this registry."""
        return self._manifest_sha256

    def list_models(self) -> tuple[ModelSpec, ...]:
        """Canonical metadata listing; no artifact reads or runtime imports."""
        return tuple(self._entries[key] for key in sorted(self._entries))

    def get(self, model_id: str, version: str) -> ModelSpec:
        if not _identifier(model_id) or not _identifier(version):
            raise ModelNotFoundError("An exact model ID and version are required.")
        try:
            return self._entries[(model_id, version)]
        except KeyError as exc:
            raise ModelNotFoundError("Requested model version is not registered.") from exc

    def load(self, model_id: str, version: str, *, expected_contract: str) -> VerifiedModel:
        """Return verified bytes only for a matching controller compatibility contract.

        An artifact must be inside the manifest directory, including after
        symlink resolution. Never use a manifest writable by an untrusted
        party, and never pass arbitrary artifacts to unsafe deserializers.
        """
        spec = self.get(model_id, version)
        if not _identifier(expected_contract) or spec.contract != expected_contract:
            raise ModelCompatibilityError("Model compatibility contract does not match.")
        try:
            path = (self._root / spec.path).resolve(strict=True)
            if not path.is_relative_to(self._root):
                raise ModelIntegrityError("Model artifact escapes the manifest directory.")
            raw = _read_bounded(path, min(spec.size_bytes, self._max_model_bytes))
        except (OSError, RuntimeError, ValueError) as exc:
            raise ModelIntegrityError("Unable to read registered model artifact.") from exc
        if len(raw) != spec.size_bytes:
            raise ModelIntegrityError("Model artifact size does not match its manifest.")
        actual = hashlib.sha256(raw).hexdigest()
        if not hmac.compare_digest(actual, spec.sha256):
            raise ModelIntegrityError("Model artifact digest does not match its manifest.")
        return VerifiedModel(spec=spec, data=raw)


def load_model(
    model_id: str,
    version: str,
    *,
    expected_contract: str,
    manifest_path: str | Path = DEFAULT_MANIFEST_PATH,
    max_model_bytes: int = DEFAULT_MAX_MODEL_BYTES,
) -> VerifiedModel:
    """Convenience for one-off loads; retain a registry for a frozen match."""
    return ModelRegistry(manifest_path, max_model_bytes=max_model_bytes).load(
        model_id, version, expected_contract=expected_contract
    )


__all__ = [
    "DEFAULT_MODELS_DIR", "DEFAULT_MANIFEST_PATH", "MANIFEST_SCHEMA_VERSION",
    "MAX_MANIFEST_BYTES", "DEFAULT_MAX_MODEL_BYTES",
    "ModelSpec", "VerifiedModel", "ModelRegistry", "load_model",
]
