"""Parallax-specific errors extending SLAI's shared application error contract.

Use the shared storage/HTTP error machinery rather than introducing a second
base exception or response format. Messages and details passed to AppError are
client-visible: do not include hidden game state, private plans, tokens, local
absolute paths, raw model contents or exception tracebacks. Preserve technical
causes with exception chaining and log them only at the trusted boundary.
"""
from __future__ import annotations

from applications.tools.errors import (
    AppError,
    BadRequest,
    Conflict,
    DependencyMissing,
    Forbidden,
    NotFound,
)


class PPError(AppError):
    """Common catch boundary for Parallax-specific application errors."""

    code = "pp_error"


class ConfigurationError(PPError):
    """A game-specific configuration contract is invalid."""

    code = "pp_configuration_invalid"


class ScenarioValidationError(BadRequest, PPError):
    """A scenario definition violates its public schema or constraints."""

    code = "pp_scenario_invalid"


class InvalidActionError(BadRequest, PPError):
    """A submitted action or batch violates the public action contract."""

    code = "pp_action_invalid"


class ResourceConflictError(Conflict, PPError):
    """A publicly known resource or capacity constraint prevents a commitment."""

    code = "pp_resource_conflict"


class MatchStateError(Conflict, PPError):
    """The match, round, phase or commitment version does not permit the request."""

    code = "pp_match_state_conflict"


class ObservationAccessError(Forbidden, PPError):
    """The caller is not authorized to access the requested observation."""

    code = "pp_observation_forbidden"


class StateInvariantError(PPError):
    """An authoritative state or transition violates an internal invariant."""

    code = "pp_state_invariant"


class CanonicalEncodingError(PPError):
    """Data cannot be represented in the deterministic replay encoding."""

    code = "pp_canonical_encoding"


class ReplayIntegrityError(PPError):
    """Replay verification failed; never continue with unverified state."""

    code = "pp_replay_integrity"


class ModelManifestError(PPError):
    """The trusted local model manifest is missing, malformed or unsupported."""

    code = "pp_model_manifest_invalid"


class ModelNotFoundError(NotFound, PPError):
    """The requested explicit model identity is not in the manifest."""

    code = "pp_model_not_found"


class ModelIntegrityError(PPError):
    """A model artifact failed path, size, digest or data-format verification."""

    code = "pp_model_integrity"


class ModelCompatibilityError(Conflict, PPError):
    """A model's declared contract does not match the controller's contract."""

    code = "pp_model_incompatible"


class ControllerDependencyError(DependencyMissing, PPError):
    """A requested controller or approved model backend is unavailable."""

    code = "pp_controller_dependency_missing"


__all__ = [
    "PPError",
    "ConfigurationError",
    "ScenarioValidationError",
    "InvalidActionError",
    "ResourceConflictError",
    "MatchStateError",
    "ObservationAccessError",
    "StateInvariantError",
    "CanonicalEncodingError",
    "ReplayIntegrityError",
    "ModelManifestError",
    "ModelNotFoundError",
    "ModelIntegrityError",
    "ModelCompatibilityError",
    "ControllerDependencyError",
]
