"""Git-bound identities for local play and clean, reviewed qualification runs."""
from __future__ import annotations

from hashlib import sha256
from pathlib import Path
import re
import subprocess

# Local play fingerprints runtime inputs, not unrelated applications or data.
# Planning persistence is isolated in the worker's private configuration;
# the shared legacy statistics and checkpoints are not controller inputs.
_INPUTS = ("src", "applications/tools", "checkpointing", "logs", "configs",
           "config", "templates", "model", "requirements.txt", "pyproject.toml", "uv.lock")
_OUTPUTS = ("logs/run.log", "logs/parsed_metrics.json", "logs/runtime/**",
            "logs/audit/**", "logs/training/**",
            "src/agents/planning/checkpoints/**",
            "src/agents/planning/models/heuristic_performance.joblib")


def bind_runtime_identity(stored: str, current: str, *, completed_rounds: int) -> str:
    """Finalize an unplayed native match, never rewrite executed provenance."""
    if stored == current:
        return stored
    if (completed_rounds == 0 and stored.startswith(("local:", "local-v2:"))
            and current.startswith("local-v2:")):
        return current
    raise ValueError("The SLAI runtime differs from this played or pinned match. Start a new match to use the current runtime.")


def checkout_identity(root: Path, reviewed: frozenset[str], *, local: bool = False) -> str:
    """Return a reviewed commit or a distinct, non-qualified local identity.

    Local v2 fingerprints bind HEAD, tracked working-tree changes and nonignored
    files in the runtime input trees. They are provenance,
    not a sandbox or proof of the complete Python environment's reproducibility.
    """
    root = root.resolve(strict=True)

    def git(*args: str) -> bytes:
        return subprocess.run(["git", "-C", str(root), *args], check=True,
                              capture_output=True, timeout=30).stdout

    if Path(git("rev-parse", "--show-toplevel").decode("utf-8").strip()).resolve() != root:
        raise ValueError("The worker path is not a Git checkout root.")
    revision = git("rev-parse", "HEAD").decode("ascii").strip()
    if not re.fullmatch(r"[0-9a-f]{40}", revision):
        raise ValueError("Unsupported SLAI Git revision.")
    if not local:
        if revision not in reviewed:
            raise ValueError("SLAI checkout is not a reviewed pinned revision.")
        if git("status", "--porcelain", "--untracked-files=no"):
            raise ValueError("Formal qualification requires clean tracked SLAI files.")
        return revision

    exclusions = tuple(":(exclude)" + name for name in _OUTPUTS) + (
        ":(glob,exclude)**/__pycache__/**", ":(glob,exclude)**/*.pyc")
    diff = git("diff", "--binary", "--no-color", "--no-ext-diff", "--no-textconv",
               "--no-renames", "HEAD", "--", *_INPUTS, *exclusions)
    digest = sha256()
    digest.update(len(diff).to_bytes(8, "big"))
    digest.update(diff)
    files = git("ls-files", "--others", "--exclude-standard", "-z", "--",
                *_INPUTS, *exclusions)
    for name in sorted(filter(None, files.split(b"\0"))):
        path = root / name.decode("utf-8")
        if not path.is_file():
            continue
        digest.update(len(name).to_bytes(8, "big"))
        digest.update(name)
        content = sha256()
        with path.open("rb") as stream:
            for block in iter(lambda: stream.read(1024 * 1024), b""):
                content.update(block)
        digest.update(content.digest())
    return f"local-v2:{revision}:{digest.hexdigest()}"
