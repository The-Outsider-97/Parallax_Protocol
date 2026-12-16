"""Discover the native SLAI application layout without importing SLAI first."""
from __future__ import annotations

from pathlib import Path
import sys

PROJECT_ROOT = Path(__file__).resolve().parents[1]


def native_slai_root(project: Path = PROJECT_ROOT) -> Path | None:
    project = project.resolve()
    if project.parent.name != "applications":
        return None
    root = project.parent.parent
    markers = ("applications/tools/errors.py", "applications/tools/agents.py",
               "logs/logger.py", "src/__init__.py")
    if all((root / marker).is_file() for marker in markers):
        return root
    return None


def configure_runtime(checkout: Path | None = None, python: Path | None = None,
                      *, project: Path = PROJECT_ROOT) -> tuple[Path | None, Path | None]:
    """Use the parent foundation and current interpreter; allow explicit worker overrides.

    Standalone development retains its existing PYTHONPATH and explicit runtime
    configuration. Never put SLAI ahead of Parallax's own top-level packages.
    """
    if (checkout is None) != (python is None):
        raise ValueError("--slai-checkout and --slai-python must be supplied together")
    root = native_slai_root(project)
    if root is not None:
        project_path, root_path = str(project.resolve()), str(root)
        sys.path[:] = [p for p in sys.path if p not in (project_path, root_path)]
        sys.path[:0] = [project_path, root_path]
        if checkout is None:
            return root, Path(sys.executable)
    return checkout, python


def worker_checkout_allowed(checkout: Path, project: Path = PROJECT_ROOT) -> bool:
    """Permit the verified native parent or a separate checkout, not arbitrary ancestors."""
    checkout, project = checkout.resolve(), project.resolve()
    if checkout == project or project in checkout.parents:
        return False
    if checkout in project.parents:
        return checkout == native_slai_root(project)
    return True
