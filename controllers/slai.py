"""Persistent subprocess client for real SLAI decisions.

A worker belongs to one match/evaluation run. No automatic retry, policy fallback,
shared opponent memory or private replay is passed to the subprocess.
"""
from __future__ import annotations

from dataclasses import dataclass
import os
from pathlib import Path
import shutil
import tempfile
import subprocess
from threading import RLock
from time import perf_counter_ns
from uuid import uuid4

from controllers.protocol import (
    VERSION, SLAI_ALLOWED_REVISIONS, MAX_FRAME, frame, decode_frame, request, response, feature_digest,
    startup_response,
)
from controllers.search import SEARCH_VERSION, candidate_pool, available_intents, intent_matches, select
from controllers.transport import WorkerTransport
from controllers.startup_diagnostics import startup_error_description
from logs.logger import get_logger
from utils.slai_runtime import native_slai_root, worker_checkout_allowed
from utils.runtime_identity import checkout_identity
from core.observation import Observation, observation_digest
from core.state import Action
from utils.pp_errors import (
    ControllerDependencyError, ControllerExecutionError, ControllerProtocolError,
    ControllerTimeoutError, InvalidActionError, MatchStateError,
)

POLICY_VERSION = "slai-intent-3/" + SEARCH_VERSION
WORKER = Path(__file__).with_name("worker.py").resolve()
PROJECT_ROOT = WORKER.parents[1]
logger = get_logger("Parallax SLAI Controller")


def public_features(obs: Observation, pool: tuple[tuple[Action, ...], ...]) -> dict:
    """Small explicit projection, not a redacted GameState.

    Recent comparable public readings inform trend features. A verified versus
    unverified transition is not evidence of physical change.
    """
    if type(obs) is not Observation or obs.phase != "planning" or obs.outcome != "active":
        raise MatchStateError("SLAI requires an active planning observation.")
    t = obs.tuning
    previous = {r.id: r for r in obs.history[-2].readings} if len(obs.history) >= 2 else {}
    facts = set()
    for name, condition in (
        ("discrepancy", obs.discrepancy > 0),
        ("shortfall", obs.delivered < obs.demand),
        ("hostile", any(f.trust <= t.hostile_trust for f in obs.factions)),
        ("scarce", obs.resources.energy < 2 * t.stabilize_energy),
        ("offline", any(r.offline for r in obs.relays)),
        ("late", obs.rounds - obs.round < t.repair_delay),
    ):
        if condition:
            facts.add(("grid", name))
    relays = {r.id: r for r in obs.relays}
    coupled = {r.id: 0 for r in obs.relays}
    for trunk in obs.trunks:
        coupled[trunk.a] += relays[trunk.b].strain * trunk.integrity
        coupled[trunk.b] += relays[trunk.a].strain * trunk.integrity
    for index, relay in enumerate(obs.relays):
        subject = f"relay-{index}"
        before = previous.get(relay.id)
        for name, condition in (
            ("offline", relay.offline),
            ("unverified", not relay.offline and not relay.verified),
            ("at_cap", not relay.offline and relay.strain == t.ghost_cap),
            ("rising", not relay.offline and before is not None
             and before.verified == relay.verified and relay.strain > before.strain),
            ("degrading", not relay.offline and relay.strain >= t.degrading_at),
            ("damaged", not relay.offline and relay.integrity < t.reset_min_integrity + 20),
            ("loaded", not relay.offline and 4 * relay.load >= 3 * relay.capacity),
            ("coupled_risk", not relay.offline and coupled[relay.id] >= 100 * t.compromised_at),
            ("disclosed_shock", any(e.kind == "strain" and e.target == relay.id
                                    and e.round == obs.round and e.amount > 0 for e in obs.events)),
        ):
            if condition:
                facts.add((subject, name))
    return {"relay_count": len(obs.relays), "facts": [list(f) for f in sorted(facts)],
            "available_intents": available_intents(pool)}


@dataclass(frozen=True)
class AgentCall:
    agent: str
    operation: str
    elapsed_us: int


@dataclass(frozen=True)
class DecisionEvidence:
    observation_token: str
    request_id: str
    intent: str
    targets: tuple[str, ...]
    agents: tuple[str, ...]
    conclusions: tuple[str, ...]
    calls: tuple[AgentCall, ...]
    intent_matched: bool
    actions: tuple[Action, ...]
    candidates: int
    hypotheses: int
    search_nodes: int
    score: tuple[int, ...]
    worker_ms: int
    search_ms: int


def _check_checkout(root: Path, *, allow_local: bool = False) -> str:
    try:
        # Only the actual enclosing installation may use the local identity.
        local = allow_local and root.resolve() == native_slai_root(PROJECT_ROOT)
        return checkout_identity(root, SLAI_ALLOWED_REVISIONS, local=local)
    except ValueError as exc:
        raise ControllerDependencyError(str(exc)) from exc
    except (OSError, subprocess.SubprocessError) as exc:
        raise ControllerDependencyError("Could not verify the SLAI checkout revision.") from exc


class SLAIController:
    """Lifecycle and bounded JSON transport. The host still owns all rules."""

    def __init__(self, *, python: Path, checkout: Path, mode: str = "full",
                 startup_timeout: float = 120, decision_timeout: float = 30,
                 allow_local: bool = False):
        if mode not in ("reasoning", "full"):
            raise ValueError("Unsupported SLAI controller mode.")
        for value in (startup_timeout, decision_timeout):
            if type(value) not in (int, float) or not 0 < value <= 600:
                raise ValueError("Controller timeout must be in (0, 600] seconds.")
        try:
            # Do not resolve the interpreter symlink: venv identity depends
            # on its executable path even when it points to system Python.
            self.python = Path(os.path.abspath(os.fspath(python)))
            self.checkout = Path(checkout).resolve(strict=True)
            if not self.python.is_file() or not self.checkout.is_dir():
                raise OSError("Invalid interpreter or checkout.")
        except OSError as exc:
            raise ControllerDependencyError("Explicit SLAI interpreter and checkout are required.") from exc
        if not worker_checkout_allowed(self.checkout, PROJECT_ROOT):
            raise ControllerDependencyError("Use the native SLAI parent or a separate worker checkout.")
        self.allow_local = allow_local
        self.mode = mode
        self.startup_timeout, self.decision_timeout = startup_timeout, decision_timeout
        self._lock = RLock()
        self._transport = None
        self._closed = False
        self._diagnostics = ""
        self._staging = None
        self.revision = None
        self.decisions = 0
        self.failures = 0
        self.timeouts = 0
        self.startup_ms = None
        self.last_decision: DecisionEvidence | None = None

    def _stop(self, *, graceful: bool = False) -> None:
        transport, self._transport = self._transport, None
        self._closed = True
        try:
            if transport is not None:
                try:
                    transport.close(graceful=graceful)
                except (OSError, subprocess.SubprocessError) as exc:
                    raise ControllerExecutionError("SLAI worker could not be reaped.") from exc
                finally:
                    self._diagnostics = transport.diagnostic_tail()
        finally:
            staging, self._staging = self._staging, None
            if staging is not None:
                staging.cleanup()

    def close(self) -> None:
        with self._lock:
            self._stop(graceful=True)

    def diagnostic_tail(self) -> str:
        """Local operator diagnostics only; never part of a decision response."""
        return self._transport.diagnostic_tail() if self._transport is not None else self._diagnostics

    def __enter__(self):
        self.start()
        return self

    def __exit__(self, *exc):
        self.close()

    def _exchange(self, outgoing: dict | None, timeout: float) -> dict:
        if self._transport is None:
            raise ControllerExecutionError("SLAI worker is not running.")
        try:
            return decode_frame(self._transport.exchange(
                frame(outgoing) if outgoing is not None else None, timeout))
        except TimeoutError as exc:
            self.timeouts += 1
            raise ControllerTimeoutError("SLAI worker exceeded its response deadline.") from exc
        except ValueError as exc:
            raise ControllerProtocolError("SLAI worker response was absent or malformed.") from exc
        except OSError as exc:
            raise ControllerExecutionError("SLAI worker pipe or process failed.") from exc

    def start(self) -> None:
        with self._lock:
            if self._closed:
                raise ControllerExecutionError("Closed SLAI controller cannot be restarted.")
            if self._transport is not None:
                if self._transport.process.poll() is not None:
                    self._stop()
                    raise ControllerExecutionError("SLAI worker exited.")
                return
            self.revision = _check_checkout(self.checkout, allow_local=self.allow_local)
            started = perf_counter_ns()
            # Do not inherit application tokens, PYTHONPATH, model credentials,
            # or arbitrary user-supplied command-line flags.
            keep = {"PATH", "SYSTEMROOT", "WINDIR", "COMSPEC", "LANG", "LC_ALL"}
            env = {k: v for k, v in os.environ.items() if k.upper() in keep}
            env["PARALLAX_WORKER_MODE"] = self.mode
            env["OMP_NUM_THREADS"] = "1"
            try:
                # The worker import path contains only its protocol and utility
                # dependencies, not the game source/config/replay directory.
                self._staging = tempfile.TemporaryDirectory(prefix="parallax-worker-")
                stage = Path(self._staging.name).resolve()
                for relative in ("controllers/worker.py", "controllers/protocol.py",
                                 "controllers/startup_diagnostics.py", "controllers/worker_io.py",
                                 "controllers/planning_runtime.py",
                                 "utils/pp_helpers.py", "utils/pp_errors.py"):
                    target = stage / relative
                    target.parent.mkdir(exist_ok=True)
                    shutil.copyfile(PROJECT_ROOT / relative, target)
                for package in ("controllers", "utils"):
                    (stage / package / "__init__.py").touch()
                home = stage / "home"
                home.mkdir()
                env.update({key: str(home) for key in
                            ("HOME", "USERPROFILE", "APPDATA", "LOCALAPPDATA", "TMP", "TEMP", "TMPDIR")})
                env["XDG_CACHE_HOME"] = str(home / "cache")
                env["XDG_CONFIG_HOME"] = str(home / "config")
                env["XDG_DATA_HOME"] = str(home / "data")
                self._transport = WorkerTransport(
                    [str(self.python), "-I", "-X", "utf8", "-B", "-u", str(stage / "controllers/worker.py"),
                     str(self.checkout), self.revision],
                    cwd=self.checkout, env=env, max_frame=MAX_FRAME,
                )
                ready = self._exchange(None, self.startup_timeout)
                try:
                    startup_response(ready, self.revision, self.mode)
                except ValueError as exc:
                    raise ControllerProtocolError("Worker startup response did not match the requested runtime.") from exc
                if ready["status"] == "error":
                    raise ControllerDependencyError(startup_error_description(ready["error"], ready.get("diagnostic")),
                                                    details=ready.get("diagnostic"))
                self.startup_ms = (perf_counter_ns() - started) // 1_000_000
            except OSError as exc:
                self._stop()
                raise ControllerDependencyError("SLAI worker could not start.") from exc
            except BaseException:
                self._stop()
                if self._diagnostics:
                    logger.error("SLAI worker startup failed | diagnostic=%s", self._diagnostics)
                raise

    def __call__(self, obs: Observation) -> tuple[Action, ...]:
        with self._lock:
            self.last_decision = None
            try:
                if type(obs) is not Observation or obs.phase != "planning" or obs.outcome != "active":
                    raise MatchStateError("SLAI requires an active planning observation.")
                pool = candidate_pool(obs)
                features = public_features(obs, pool)
                req = request({"protocol": VERSION, "op": "decide", "request_id": uuid4().hex,
                               "observation_token": observation_digest(obs), "mode": self.mode,
                               "feature_digest": feature_digest(features), "features": features})
                self.start()
                started = perf_counter_ns()
                raw = self._exchange(req, self.decision_timeout)
                try:
                    reply = response(raw, req)
                except ValueError as exc:
                    raise ControllerProtocolError("SLAI response did not match the request contract.") from exc
                if reply["status"] != "ok":
                    raise ControllerExecutionError("Required SLAI agent execution failed: " + reply["error"])
                worker_ms = (perf_counter_ns() - started) // 1_000_000
                result = reply["result"]
                targets = tuple(obs.relays[i].id for i in result["targets"])
                started = perf_counter_ns()
                choice = select(obs, pool, intent=result["intent"], targets=targets)
                if self.allow_local and _check_checkout(self.checkout, allow_local=True) != self.revision:
                    raise ControllerDependencyError("SLAI runtime changed during the decision; no round was committed.")
                self.last_decision = DecisionEvidence(
                    req["observation_token"], req["request_id"], result["intent"], targets,
                    tuple(result["agents"]), tuple(result["conclusions"]),
                    tuple(AgentCall(**call) for call in result["calls"]),
                    bool(intent_matches(choice.actions, result["intent"])), choice.actions,
                    choice.candidate_count, choice.hypothesis_count, choice.search_nodes,
                    choice.score, worker_ms, (perf_counter_ns() - started) // 1_000_000,
                )
                self.decisions += 1
                return choice.actions
            except BaseException:
                self.failures += 1
                self._stop()
                if self._diagnostics:
                    logger.error("SLAI worker decision failed | diagnostic=%s", self._diagnostics)
                raise
