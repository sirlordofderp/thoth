# Local experiments

For ordinary use start with [notebook training](LESSONS.md). These optional scripts reconstruct synthetic workloads locally. No historical exam data, model weights, profile or research archive is needed. Use a fresh disposable checkout on Windows or Linux x86_64 with CPython 3.15.0 and the pinned local Lean executable. Keep assertions on. Start in the repository root. Stop at a failing command. Retain any failure output for diagnosis.

## Order selection

    python -B -m transfer.curriculum
    python -B transfer/run.py evidence
    python -B transfer/run.py fit
    python -B transfer/run.py evaluate
    python -B transfer/run.py score

Generate disjoint synthetic groups with 2,048 training rows, 256 validation rows and 640 development rows. Fit small linear and nonlinear models from checked preferences. Select by validation regret, then linear architecture and lower seed. The selection file identifies this new fit for the development replay. It is not an authenticated external reference or prior published result. Never substitute downloaded inputs or reuse another person's working directory. Outputs are local under transfer and are not loaded automatically by the desktop.

## Reusable proofs

    python -B -m transfer.challenge
    python -B transfer/run.py skill_trial
    python -B transfer/run.py composition

This second challenge tests operations that both older strategies struggled with. Compare irrelevant, relevant, conventional and combined methods. Measure checked completion separately from refutations and report misses and ties. Synthetic variants share structure. Replaying them is not an independent examination.

The Windows job launcher limits each study worker to two logical CPUs and a 2 GiB job. On Linux the launcher selects up to two available CPUs and applies a 20-minute process-group timeout. It reports child CPU time and maximum child RSS for the launcher session. It does not enforce the Windows memory cap. Use an externally limited cgroup for a hard memory budget and report that configuration separately. CI exercises Linux worker startup only. The generating commands create new files and are intended for a clean worktree. Keep generated outputs and checkpoints outside Git.
