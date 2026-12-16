"""Persistent subprocess client for real SLAI decisions.

A worker belongs to one match/evaluation run. No automatic retry, policy fallback,
shared opponent memory or private replay is passed to the subprocess.
"""
from __future__ import annotations

from collections import deque
from dataclasses import dataclass
import os
from pathlib import Path
from queue import Empty, Queue
import subprocess
import signal
from threading import RLock, Thread
from time import perf_counter_ns
from uuid import uuid4

from controllers.protocol import (
    VERSION, SLAI_REVISION, frame, read_frame, request, response, feature_digest,
)
from controllers.search import SEARCH_VERSION, candidate_pool, available_intents, select
from core.observation import Observation, observation_digest
from core.state import Action
from utils.pp_errors import (
    ControllerDependencyError, ControllerExecutionError, ControllerProtocolError,
    ControllerTimeoutError, InvalidActionError, MatchStateError,
)

POLICY_VERSION = "slai-intent-1/" + SEARCH_VERSION
WORKER = Path(__file__).with_name("worker.py").resolve()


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
            ("disclosed_shock", any(e.kind == "strain" and e.target == relay.id
                                    and e.round == obs.round and e.amount > 0 for e in obs.events)),
        ):
            if condition:
                facts.add((subject, name))
    return {"relay_count": len(obs.relays), "facts": [list(f) for f in sorted(facts)],
            "available_intents": available_intents(pool)}


@dataclass(frozen=True)
class DecisionEvidence:
    observation_token: str
    request_id: str
    intent: str
    targets: tuple[str, ...]
    agents: tuple[str, ...]
    conclusions: tuple[str, ...]
    actions: tuple[Action, ...]
    candidates: int
    hypotheses: int
    search_nodes: int
    score: tuple[int, ...]
    worker_ms: int
    search_ms: int


def _check_checkout(root: Path) -> None:
    try:
        # Bind the actual checkout, not a self-reported version string.
        def git(*args):
            return subprocess.run(["git", "-C", str(root), *args], check=True,
                                  capture_output=True, text=True, timeout=15).stdout.strip()
        if git("rev-parse", "HEAD") != SLAI_REVISION:
            raise ControllerDependencyError("SLAI checkout is not the pinned compatible revision.")
        if git("status", "--porcelain", "--untracked-files=no"):
            raise ControllerDependencyError("Use a dedicated clean SLAI checkout for evaluation.")
    except (OSError, subprocess.SubprocessError) as exc:
        raise ControllerDependencyError("Could not verify the SLAI checkout revision.") from exc


class SLAIController:
    """Lifecycle and bounded JSON transport. The host still owns all rules."""

    def __init__(self, *, python: Path, checkout: Path, mode: str = "full",
                 startup_timeout: float = 120, decision_timeout: float = 30):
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
        self.mode = mode
        self.startup_timeout, self.decision_timeout = startup_timeout, decision_timeout
        self._lock = RLock()
        self._process = None
        self._closed = False
        self._stderr = deque(maxlen=32)
        self._stderr_thread = None
        self._io_thread = None
        self.decisions = 0
        self.failures = 0
        self.timeouts = 0
        self.startup_ms = None
        self.last_decision: DecisionEvidence | None = None

    def _drain_stderr(self, process) -> None:
        try:
            while chunk := process.stderr.read(4096):
                self._stderr.append(chunk)
        except (OSError, ValueError):
            return

    def _stop(self, *, graceful: bool = False) -> None:
        process, self._process = self._process, None
        self._closed = True
        if process is None:
            return
        if graceful and process.poll() is None:
            process.stdin.close()
            try:
                process.wait(timeout=2)
            except subprocess.TimeoutExpired:
                pass
        try:
            if os.name == "posix":
                # Kill the dedicated process group, including any descendants
                # that inherited pipe handles. Never signal the game host.
                os.killpg(process.pid, signal.SIGKILL)
            elif process.poll() is None:
                process.kill()
        except ProcessLookupError:
            pass
        try:
            process.wait(timeout=5)
        except subprocess.TimeoutExpired as exc:
            raise ControllerExecutionError("SLAI worker could not be reaped.") from exc
        for thread in (self._io_thread, self._stderr_thread):
            if thread is not None:
                thread.join(timeout=2)
        for stream in (process.stdin, process.stdout, process.stderr):
            stream.close()

    def close(self) -> None:
        with self._lock:
            self._stop(graceful=True)

    def diagnostic_tail(self) -> str:
        """Local operator diagnostics only; never part of a decision response."""
        return b"".join(list(self._stderr)).decode("utf-8", errors="replace")

    def __enter__(self):
        self.start()
        return self

    def __exit__(self, *exc):
        self.close()

    def _exchange(self, outgoing: dict | None, timeout: float) -> dict:
        process = self._process
        if process is None or process.poll() is not None:
            raise ControllerExecutionError("SLAI worker is not running.")
        data = frame(outgoing) if outgoing is not None else None
        result = Queue(maxsize=1)
        def io():
            try:
                if data is not None:
                    remaining = memoryview(data)
                    while remaining:
                        n = process.stdin.write(remaining)
                        if not n:
                            raise OSError("Worker pipe closed.")
                        remaining = remaining[n:]
                    process.stdin.flush()
                result.put((True, read_frame(process.stdout)))
            except (OSError, ValueError) as exc:
                result.put((False, exc))
        self._io_thread = Thread(target=io, name="parallax-slai-io", daemon=True)
        self._io_thread.start()
        try:
            ok, value = result.get(timeout=timeout)
        except Empty as exc:
            self.timeouts += 1
            self._stop()
            raise ControllerTimeoutError("SLAI worker exceeded its response deadline.") from exc
        self._io_thread.join(timeout=1)
        if not ok:
            raise ControllerProtocolError("SLAI worker response was absent or malformed.") from value
        return value

    def start(self) -> None:
        with self._lock:
            if self._closed:
                raise ControllerExecutionError("Closed SLAI controller cannot be restarted.")
            if self._process is not None:
                if self._process.poll() is not None:
                    self._stop()
                    raise ControllerExecutionError("SLAI worker exited.")
                return
            _check_checkout(self.checkout)
            started = perf_counter_ns()
            # Do not inherit application tokens, PYTHONPATH, model credentials,
            # or arbitrary user-supplied command-line flags.
            keep = {"PATH", "SYSTEMROOT", "WINDIR", "COMSPEC", "TEMP", "TMP",
                    "TMPDIR", "HOME", "USERPROFILE", "APPDATA", "LOCALAPPDATA",
                    "LANG", "LC_ALL", "LD_LIBRARY_PATH"}
            env = {k: v for k, v in os.environ.items() if k.upper() in keep}
            env["PARALLAX_WORKER_MODE"] = self.mode
            env["OMP_NUM_THREADS"] = "1"
            try:
                self._process = subprocess.Popen(
                    [str(self.python), "-I", "-u", str(WORKER), str(self.checkout)],
                    cwd=self.checkout, env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE, shell=False, bufsize=0,
                    start_new_session=(os.name == "posix"),
                )
                self._stderr_thread = Thread(target=self._drain_stderr, args=(self._process,),
                                             name="parallax-slai-stderr", daemon=True)
                self._stderr_thread.start()
                ready = self._exchange(None, self.startup_timeout)
                expected = {"protocol": VERSION, "status": "ready", "revision": SLAI_REVISION,
                            "mode": self.mode, "agents": ["reasoning", "planning"] if self.mode == "full" else ["reasoning"]}
                if ready != expected:
                    raise ControllerDependencyError("Required SLAI agents did not initialize.")
                self.startup_ms = (perf_counter_ns() - started) // 1_000_000
            except OSError as exc:
                self._stop()
                raise ControllerDependencyError("SLAI worker could not start.") from exc
            except BaseException:
                self._stop()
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
                self.last_decision = DecisionEvidence(
                    req["observation_token"], req["request_id"], result["intent"], targets,
                    tuple(result["agents"]), tuple(result["conclusions"]), choice.actions,
                    choice.candidate_count, choice.hypothesis_count, choice.search_nodes,
                    choice.score, worker_ms, (perf_counter_ns() - started) // 1_000_000,
                )
                self.decisions += 1
                return choice.actions
            except BaseException:
                self.failures += 1
                self._stop()
                raise
