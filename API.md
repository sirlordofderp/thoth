# Local JSON lines · version 1

Run `python -B thoth.py --stdio` from the checkout. Keep one child per session. Write one UTF-8 JSON object per line and read one response before sending the next. Close stdin to finish. This offline endpoint only handles rational target certificates and receipts. It has no profile, file access commands, lesson approval, shell, or Lean execution. It is a subprocess protocol, not an MCP server.

## Try a conversation

```jsonl
{"id":"hello","action":"capabilities","revision":0}
{"id":"solve","action":"target","revision":0,"rows":"1 2 | 3; 2 4 | 6 target 1 2"}
{"id":"evidence","action":"receipt","revision":1}
```

The first response has status `ok`, version 1, the actions, domain Q and max_bytes. Each row gives coefficients followed by a vertical bar and the right side. The final vector selects the linear combination to recover. Here x + 2y is always 3. The response has status `exact`, kind `determined`, a feasible x of ["3","0"] and lambda ["1","0"]. The final response has status `ok`, source `solve` and the same receipt. Receipt fields include problem and certificate hashes, method, checker, parent and revision. A hash identifies bytes and does not authenticate a sender.

| Target kind | Certificate fields | Meaning |
| --- | --- | --- |
| determined | x, lambda | A solution and a combination of rows giving the target |
| variable | x, d | A solution and a null direction changing the target |
| inconsistent | z | A row combination contradicting feasibility |

## Codex subprocess example

Save as a separate script in the checkout and run with Python. Treat stdout as data. Branch on status and kind before using an answer.

```python
import json
import subprocess
import sys

with subprocess.Popen([sys.executable, "-B", "thoth.py", "--stdio"],
                      stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                      encoding="utf-8") as child:
    def ask(**request):
        child.stdin.write(json.dumps(request) + "\n")
        child.stdin.flush()
        response = json.loads(child.stdout.readline())
        if response["status"] not in ("ok", "exact"):
            raise RuntimeError(response)
        return response

    result = ask(id="q", action="target", revision=0,
                 rows="1 2 | 3; 2 4 | 6 target 1 2")
    assert result["kind"] == "determined"
    audit = ask(id="r", action="receipt", revision=result["revision"])
    assert audit["source"] == "q" and audit["receipt"] == result["receipt"]
    print(result["answer"])
```

## Session rules

- Supply exactly id, action and revision. Only target also requires rows. Use 1–40 ASCII letters, digits, underscores or hyphens for id. Rows must be ASCII, at most 8,192 characters. Duplicate keys and extra fields fail.
- Revision starts at integer 0. Only a successful new target advances it. Receipt reads the latest target. An identical retry returns the original revision and timings with replayed=true and current_revision. Changed content under an accepted id fails.
- Successful replies include id, version, revision, wall_s and cpu_s. A rejected line returns status rejected and the unchanged revision. This includes malformed input, a stale revision, a missing receipt and failure to certify within the three-second result budget. Set a separate client timeout for unattended use.
- The process accepts at most 128 input lines including failures. A line over 16,384 bytes including newline yields oversize and ends the session. Cancellation can end it with cancelled. Start a new process after EOF. No receipts survive restart.

Run `python -B -m unittest -v test_preview` for subprocess, rejection, certificate and compiler-pin tests.
