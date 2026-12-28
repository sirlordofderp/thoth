"""Disposable end-to-end preview benchmark. Requires psutil."""
import argparse
from datetime import datetime, timezone
import json
import math
from pathlib import Path
import platform
import subprocess
import sys
from tempfile import TemporaryDirectory
import threading
import time

import psutil
from demo import History, STEPS, lesson
from provision import RECEIPT, ROOT


def sample(stop, peak):
    parent = psutil.Process()
    while not stop.is_set():
        total = 0
        for p in [parent, *parent.children(recursive=True)]:
            try:
                total += p.memory_info().rss
            except psutil.Error:
                continue
        peak[0] = max(total, peak[0])
        stop.wait(.01)


def summary(samples):
    return dict(ms=samples, **{f"p{p}_ms":sorted(samples)[math.ceil(len(samples)*p/100)-1]
                               for p in (50,95)})


def measure(directory, n):
    cold, warm = [], []
    h = History(directory/"warm.sqlite")
    prompt = STEPS[0][0]
    h.ask("Warm", prompt)
    for i in range(n):
        start = time.perf_counter()
        raw = subprocess.check_output([sys.executable, "-B", str(ROOT/"thoth.py"),
                                       "--profile", str(directory/str(i)), "--ask", prompt])
        cold.append(round(1000*(time.perf_counter()-start),3))
        start = time.perf_counter()
        result = h.ask("Warm", prompt)["result"]
        warm.append(round(1000*(time.perf_counter()-start),3))
        if json.loads(raw)["result"]["value"] != "9/16" or result["value"] != "9/16":
            raise RuntimeError("Arithmetic regression")
    rows = list(lesson(History(directory/"lesson.sqlite")))
    return dict(fresh_cli=summary(cold), open_notebook=summary(warm), lesson=rows,
                learning=[rows[i]["status"] for i in (4,7,9)],
                lean_checks=sum(r["lean_checks"] for r in rows),
                outcomes={k:sum(r["status"]==k for r in rows)
                          for k in ("checked","refuted","unresolved")})


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--samples", type=int, default=20)
    args = parser.parse_args()
    if args.samples < 1:
        parser.error("need positive samples")
    peak, stop = [0], threading.Event()
    worker = threading.Thread(target=sample, args=(stop,peak))
    worker.start()
    try:
        with TemporaryDirectory() as tmp:
            report = measure(Path(tmp), args.samples)
    finally:
        stop.set()
        worker.join()
    report.update(utc=datetime.now(timezone.utc).isoformat(), os=platform.platform(),
                  python=platform.python_version(), psutil=psutil.__version__,
                  compiler=json.loads(RECEIPT.read_bytes()), sampled_tree_peak_bytes=peak[0],
                  physical_bytes=psutil.virtual_memory().total)
    print(json.dumps(report, indent=2))
