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
    LimitExceeded,
    StartupError,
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


class ControllerProtocolError(PPError):
    """External controller returned malformed or mismatched data."""
    status, code = 502, "pp_controller_protocol"


class ControllerExecutionError(PPError):
    """Controller execution failed; no replacement policy was used."""
    status, code = 502, "pp_controller_execution"


class ControllerTimeoutError(ControllerExecutionError):
    """External controller exceeded its bounded response time."""
    status, code = 504, "pp_controller_timeout"


class APIRequestError(BadRequest, PPError):
    """Malformed or unsupported public API request."""

    code = "pp_api_request_invalid"


class IdempotencyConflictError(Conflict, PPError):
    """A command key was reused for a different request."""

    code = "pp_idempotency_conflict"


class MissionNotFoundError(NotFound, PPError):
    """No mission exists with the requested identifier."""

    code = "pp_mission_not_found"


class MissionCapacityError(LimitExceeded, PPError):
    """The configured number of stored missions has been reached."""

    code = "pp_mission_capacity"


class CheckpointIntegrityError(PPError):
    """Stored mission identity, revision, receipt or checkpoint is inconsistent."""

    code = "pp_checkpoint_integrity"


class ApplicationStartupError(StartupError, PPError):
    """Required application configuration or storage could not be initialized."""

    code = "pp_startup_failed"


class ApplicationClosedError(PPError):
    """The application is shutting down or already closed."""

    status, code = 503, "pp_application_closed"


class ForecastBusyError(PPError):
    """The bounded forecast worker capacity is currently occupied."""

    status, code = 429, "pp_forecast_busy"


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
    "ControllerProtocolError",
    "ControllerExecutionError",
    "ControllerTimeoutError",
    "APIRequestError",
    "IdempotencyConflictError",
    "MissionNotFoundError",
    "MissionCapacityError",
    "CheckpointIntegrityError",
    "ApplicationStartupError",
    "ApplicationClosedError",
    "ForecastBusyError",
]
