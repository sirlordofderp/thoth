# Thoth · Mathematical notebook

[Apache License 2.0](LICENSE) · [Software, model and data terms](LICENSES/STATUS.md)

Engineering preview of CSC-001, part of [Generative Structural Dynamics](https://github.com/sirlordofderp/gsd-evidence). Work through an equation, ask which quantities are fixed, or teach a reusable proof in a local conversation. This distribution contains no pretrained weights, personal profile or remote inference service.

## Start offline

Use CPython 3.15 with Tk on Windows. From this directory run the following in PowerShell. The first command opens the desktop. The other commands use the same local profile. Choose --profile with a new directory for an isolated notebook.

    python -B thoth.py
    python -B thoth.py --ask "calculate (3/4)^2"
    python -B thoth.py --ask "target matrix 1 2 | 3; 2 4 | 6 target 1 2"
    python -B thoth.py --help

The arithmetic and matrix paths do not require Lean. For proof checking install the pinned Lean 4.36.0 Windows toolchain under the standard elan directory. See compiler.json for the expected executable digest. If it differs, proof status must stay unresolved. The file reader inspects Lean text passively. Only generated proofs of supported statements are checked.

[Arithmetic and certificates](ARITHMETIC.md) · [Teach a proof](LESSONS.md) · [Architecture and evaluation](ENGINEERING.md) · [Training tools](TRAINING.md) · [License coverage](LICENSES/STATUS.md)

## Scope

The input grammar is limited. The notebook has local storage, so use a separate profile for sensitive work. Imported source, history, proof exports and trained artifacts should stay outside Git. This edition uses a separate local profile. It does not include the original archive provisioning system, sealed exams, historic checkpoints or a full language model. No v1 designation or general reasoning benchmark claim.
