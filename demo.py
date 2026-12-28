"""Run a disposable, interactive notebook lesson."""
import argparse
from pathlib import Path
from tempfile import TemporaryDirectory
from session import History

GOAL = "use lemmas nat f*((a+b)*c)=f*(c*(a+b))"
STEPS = [
    ("calculate (3/4)^2", "computed"),
    ("target matrix 1 2 | 3; 2 4 | 6 target 1 2", "exact"),
    ("prove A -> A", "checked"),
    ("prove A -> B", "refuted"),
    (GOAL, "unresolved"),
    ("teach lemma nat a*b=b*a", "checked"),
    ("approve lemmas #6", "reference"),
    (GOAL, "checked"),
    ("withdraw lemma #6", "reference"),
    (GOAL, "unresolved"),
]


def lesson(history, interactive=False, show=False):
    import time
    for i, (prompt, expected) in enumerate(STEPS, 1):
        if show:
            print(f"\n{i}. {prompt}")
        if interactive:
            input("Press Enter to try it ")
        start = time.perf_counter()
        r = history.ask("Demo", prompt)["result"]
        elapsed = time.perf_counter() - start
        if show:
            print(r["answer"])
        if r["status"] != expected or (i == 8 and r["used"] != [6]):
            raise RuntimeError(f"Step {i} expected {expected}, got {r['status']}. Check Lean installation.")
        checks = r.get("checks", [])
        if expected == "checked" and (len(checks) != 2 or any(c["rc"] or
                "does not depend on any axioms" not in c["stdout"] for c in checks)):
            raise RuntimeError(f"Unexpected Lean audit at step {i}")
        yield dict(step=i, status=r["status"], ms=round(elapsed*1000, 3),
                   lean_checks=len(checks), used=r.get("used", []))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--auto", action="store_true")
    args = parser.parse_args()
    with TemporaryDirectory() as directory:
        list(lesson(History(Path(directory)/"lesson.sqlite"), not args.auto, True))
