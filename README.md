# Thoth · Mathematical notebook

[Apache License 2.0](LICENSE) · [Software, model and data terms](LICENSES/STATUS.md)

Engineering preview of CSC-001, part of [Generative Structural Dynamics](https://github.com/sirlordofderp/gsd-evidence). Work through an equation, ask which quantities are fixed, or teach a reusable proof in a local conversation. This distribution contains no pretrained weights, personal profile or remote inference service.

## Start offline

Use CPython 3.15 with Tk on Windows or Linux x86_64. From this directory run the following in your shell. The first command opens the desktop. The other commands use the same local profile. Choose --profile with a new directory for an isolated notebook.

    python -B thoth.py
    python -B thoth.py --ask "calculate (3/4)^2"
    python -B thoth.py --ask "target matrix 1 2 | 3; 2 4 | 6 target 1 2"
    python -B thoth.py --help

The arithmetic and matrix paths do not require Lean. For proof checking run `elan toolchain install leanprover/lean4:v4.36.0`. The bridge uses ELAN_HOME or ~/.elan. The expected executable SHA-256 is in [compiler.json](compiler.json) on Windows and [compiler-linux.json](compiler-linux.json) on Linux x86_64. If it differs, proof status must stay unresolved. The file reader inspects Lean text passively. Only generated proofs of supported statements are checked.

[Arithmetic and certificates](ARITHMETIC.md) · [Teach a proof](LESSONS.md) · [Architecture and evaluation](ENGINEERING.md) · [Training tools](TRAINING.md) · [License coverage](LICENSES/STATUS.md)

## Take a guided tour

![Thoth desktop showing exact arithmetic, a matrix certificate and a counterexample](notebook.png)

Run `python -B demo.py` after installing Lean. Press Enter for each turn. The notebook lives in a temporary directory.

1. Compute a fraction and recover a fixed quantity from two redundant equations.
2. Compare a checked identity with a false implication. Look for the explicit counterexample.
3. Try the rewrite, approve a checked lemma, retry and withdraw it. Compare steps 5, 8 and 10.

Use `python -B demo.py --auto` for an unattended walkthrough. On Linux use **Open Lean file** for passive import. Native drag and drop is Windows-only.

[JSON-lines API for Codex](API.md) · [Reproduce the Surface Pro 9 benchmark](BENCHMARK.md) · [Automated checks](.github/workflows/verify.yml) · [Research site](https://generative-structural-dynamics.sirlordofderp.chatgpt.site/thoth.html)

## Scope

The input grammar is limited. The notebook has local storage, so use a separate profile for sensitive work. Imported source, history, proof exports and trained artifacts should stay outside Git. This edition uses a separate local profile. It does not include the original archive provisioning system, sealed exams, historic checkpoints or a full language model. No v1 designation or general reasoning benchmark claim.
