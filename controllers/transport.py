"""Bounded private subprocess transport; no dependency on game or SLAI state.

The controller translates ordinary I/O, framing and timeout failures into the
existing Parallax error hierarchy. This layer never retries or restarts a child.
"""
from __future__ import annotations

from collections import deque
import os
from queue import Empty, Queue
import signal
import subprocess
from threading import Lock, Thread


class WorkerTransport:
    def __init__(self, command, *, cwd, env, max_frame: int):
        if type(max_frame) is not int or max_frame < 2:
            raise ValueError("Invalid transport frame limit.")
        self.max_frame = max_frame
        self._tail = deque(maxlen=32)
        self._tail_lock = Lock()
        self._exchange_lock = Lock()
        self._io = None
        self._closed = False
        self.process = subprocess.Popen(
            command, cwd=cwd, env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
            stderr=subprocess.PIPE, shell=False, bufsize=0,
            start_new_session=(os.name == "posix"),
        )
        self._stderr = Thread(target=self._drain, daemon=True, name="parallax-worker-stderr")
        self._stderr.start()

    def _drain(self):
        try:
            while chunk := self.process.stderr.read(4096):
                with self._tail_lock:
                    self._tail.append(chunk)
        except (OSError, ValueError):
            pass

    def diagnostic_tail(self) -> str:
        with self._tail_lock:
            return b"".join(self._tail).decode("utf-8", errors="replace")

    def exchange(self, outgoing: bytes | None, timeout: float) -> bytes:
        """One frame in each direction; deadline covers blocked writes and reads."""
        if not self._exchange_lock.acquire(blocking=False):
            raise RuntimeError("Concurrent worker exchange is prohibited.")
        try:
            # Startup can fail after writing its structured response and exit
            # before the host begins reading. Drain that buffered response;
            # a new request to an already exited child is still prohibited.
            if self._closed or (outgoing is not None and self.process.poll() is not None):
                raise OSError("Worker is not running.")
            if outgoing is not None and (type(outgoing) is not bytes or
                    len(outgoing) > self.max_frame or not outgoing.endswith(b"\n")
                    or b"\n" in outgoing[:-1]):
                raise ValueError("Invalid outgoing worker frame.")
            result = Queue(maxsize=1)

            def io():
                try:
                    if outgoing is not None:
                        remaining = memoryview(outgoing)
                        while remaining:
                            n = self.process.stdin.write(remaining)
                            if not n:
                                raise OSError("Worker pipe closed.")
                            remaining = remaining[n:]
                        self.process.stdin.flush()
                    # Popen uses raw pipes: FileIO.readline reads one byte at
                    # a time. Read bounded chunks instead, retaining at most
                    # max_frame + 1 bytes and refusing unsolicited extra data.
                    raw = bytearray()
                    while len(raw) <= self.max_frame:
                        chunk = self.process.stdout.read(min(8192, self.max_frame + 1 - len(raw)))
                        if not chunk:
                            break
                        raw.extend(chunk)
                        if b"\n" in chunk:
                            break
                    if (not raw or len(raw) > self.max_frame or not raw.endswith(b"\n")
                            or b"\n" in raw[:-1]):
                        raise ValueError("Worker frame absent, truncated, too large or unsolicited.")
                    result.put((True, bytes(raw)))
                except (OSError, ValueError) as exc:
                    result.put((False, exc))

            self._io = Thread(target=io, daemon=True, name="parallax-worker-io")
            self._io.start()
            try:
                ok, value = result.get(timeout=timeout)
            except Empty as exc:
                self.close()
                raise TimeoutError("Worker exceeded response deadline.") from exc
            self._io.join(timeout=1)
            if not ok:
                self.close()
                raise value
            return value
        finally:
            self._exchange_lock.release()

    def close(self, *, graceful: bool = False):
        if self._closed:
            return
        self._closed = True
        process = self.process
        if graceful and process.poll() is None and (self._io is None or not self._io.is_alive()):
            try:
                process.stdin.close()
                process.wait(timeout=2)
            except (OSError, subprocess.TimeoutExpired):
                pass
        try:
            if os.name == "posix":
                os.killpg(process.pid, signal.SIGKILL)
            elif process.poll() is None:
                process.kill()
        except ProcessLookupError:
            pass
        try:
            process.wait(timeout=5)
        finally:
            for thread in (self._io, self._stderr):
                if thread is not None:
                    thread.join(timeout=1)
            for stream in (process.stdin, process.stdout, process.stderr):
                stream.close()
