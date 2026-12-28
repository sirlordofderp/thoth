"""Read-only access to the local Lean process controls."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time




class Cancelled(Exception):
    pass


def run(argv, cwd, stop, limit=30, env=None):
    if stop.is_set():
        raise Cancelled()
    start = time.monotonic()
    with subprocess.Popen(argv, cwd=cwd, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                          stderr=subprocess.PIPE, env=env, creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0) as p:
        try:
            while True:
                if stop.is_set():
                    raise Cancelled()
                if time.monotonic() - start > limit:
                    raise TimeoutError("Worker budget exhausted")
                try:
                    out, err = p.communicate(timeout=.1)
                    return p.returncode, out, err
                except subprocess.TimeoutExpired:
                    continue
        finally:
            if p.poll() is None:
                p.kill()
                p.communicate()



ELAN = Path(os.environ.get("ELAN_HOME") or Path.home() / ".elan")
LEAN = ELAN / "toolchains/leanprover--lean4---v4.36.0/bin" / ("lean.exe" if os.name == "nt" else "lean")
