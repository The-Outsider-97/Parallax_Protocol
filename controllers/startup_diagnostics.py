"""Bounded public startup diagnostics, with raw causes kept on local stderr."""
from __future__ import annotations

import re

COMPONENTS = ("agent_hub", "reasoning", "planning", "reasoning_setup", "planning_setup")
MODULE_NAME = re.compile(r"[A-Za-z_][A-Za-z0-9_]*(?:\.[A-Za-z_][A-Za-z0-9_]*)*\Z")
EXCEPTION_NAME = re.compile(r"[A-Za-z_][A-Za-z0-9_]{0,79}\Z")
LABELS = {
    "agent_hub": "SLAI AgentHub",
    "reasoning": "Reasoning Agent",
    "planning": "Planning Agent",
    "reasoning_setup": "Reasoning Agent adapter",
    "planning_setup": "Planning Agent adapter",
}


def startup_failure(exc: Exception, component: str, reason: str | None = None) -> tuple[str, dict]:
    """Recover AgentHub's original exception category without publishing raw messages."""
    kind = type(exc).__name__
    missing = getattr(exc, "name", None) if isinstance(exc, ModuleNotFoundError) else None
    if isinstance(reason, str):
        original, separator, message = reason.partition(": ")
        if separator and EXCEPTION_NAME.fullmatch(original):
            kind = original
            if kind == "ModuleNotFoundError":
                match = re.fullmatch(r"No module named ['\"]([^'\"]+)['\"](?:; .*)?", message)
                missing = match.group(1) if match else None
    diagnostic = {"component": component, "exception": kind}
    if isinstance(missing, str) and len(missing) <= 160 and MODULE_NAME.fullmatch(missing):
        diagnostic["missing_module"] = missing
    error = "dependency_missing" if kind in ("ModuleNotFoundError", "ImportError", "DependencyMissing") else "initialization_failed"
    validate_diagnostic(diagnostic)
    return error, diagnostic


def validate_diagnostic(value: object) -> dict:
    if (type(value) is not dict or set(value) not in (
            {"component", "exception"}, {"component", "exception", "missing_module"})
            or value["component"] not in COMPONENTS
            or not isinstance(value["exception"], str)
            or not EXCEPTION_NAME.fullmatch(value["exception"])):
        raise ValueError("Invalid startup diagnostic.")
    if "missing_module" in value and (
            value["exception"] != "ModuleNotFoundError"
            or not isinstance(value["missing_module"], str)
            or len(value["missing_module"]) > 160
            or not MODULE_NAME.fullmatch(value["missing_module"])):
        raise ValueError("Invalid missing module diagnostic.")
    return value


def startup_error_description(error: str, diagnostic: dict | None = None) -> str:
    if diagnostic is None:
        return "Required SLAI agents did not initialize: " + error
    diagnostic = validate_diagnostic(diagnostic)
    label = LABELS[diagnostic["component"]]
    if "missing_module" in diagnostic:
        return f"{label} could not initialize: missing Python module {diagnostic['missing_module']}."
    return f"{label} could not initialize ({diagnostic['exception']}). See the local Parallax log for the original cause."
