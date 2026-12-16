"""Keep worker diagnostics Unicode-safe and separate from binary IPC."""
from contextlib import contextmanager
import os
import sys


@contextmanager
def protocol_output():
    """Reserve stdout for frames; configure diagnostic streams before agent imports."""
    sys.stdout.flush()
    sys.stderr.flush()
    with os.fdopen(os.dup(sys.stdout.fileno()), "wb", buffering=0) as output:
        os.dup2(sys.stderr.fileno(), sys.stdout.fileno())
        for stream in (sys.stdout, sys.stderr):
            stream.reconfigure(encoding="utf-8", errors="backslashreplace", write_through=True)
        yield output
