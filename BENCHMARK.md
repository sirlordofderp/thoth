# Preview benchmark

Use a fresh checkout of this release with CPython 3.15.0, the platform-specific Lean 4.36.0 toolchain and assertions enabled. Install psutil in a virtual environment. Only the benchmark needs it.

    python -m pip install psutil==7.2.2
    python -B -m unittest -v test_preview
    python -B benchmark.py --samples 20 > local-run.json

The command creates temporary notebooks and prints JSON only on success. Keep failed runs and report their error separately. It stops on incorrect arithmetic, missing proof checks, incorrect lesson use or a changed status. Run while idle and record machine, power setting and competing workloads when comparing systems. CI runs three samples as a correctness check without a speed threshold.

## Surface Pro 9 · 27 December 2026 local time

[Raw run](sp9.json) · Intel Core i7-1265U · 16 GB installed · Windows 11 build 26200. One development session, with no controlled power setting or system cache flush. Timing includes the sampler. The UTC timestamp falls on 28 December.

| Workload | Median | p95 |
| --- | ---: | ---: |
| Fresh CLI and profile, 20 launches | 243.700 ms | 267.379 ms |
| Open notebook, 20 turns | 7.311 ms | 11.598 ms |

Both compute (3/4)^2 = 9/16. Each pair runs in that order after one untimed warm turn. Fresh latency includes process launch, imports, database creation and CLI output. Open latency measures History.ask in a growing thread. Percentiles use nearest rank. These are whole requests. The notebook does not generate a stream of language tokens.

Peak sampled working set was **290.1 MiB** across the benchmark and its children including Lean. The sampler sums resident bytes then waits 10 ms. Short spikes may be missed and shared pages can be counted more than once. The measurement includes harness overhead.

## What changed after teaching?

The [ten prompts](demo.py) run once in a separate empty notebook. Step numbers correspond to the raw lesson array.

| Step | Result | Time |
| --- | --- | ---: |
| 3 · identity | checked twice | 1070.064 ms |
| 4 · invalid implication | refuted with a valuation | 8.849 ms |
| 5 · new rewrite | unresolved | 4.967 ms |
| 6 · teach commutativity | checked twice | 1091.463 ms |
| 7 · approve lesson 6 | reference | 6.644 ms |
| 8 · same rewrite | checked twice using lesson 6 | 1089.220 ms |
| 9 · withdraw lesson 6 | reference | 13.604 ms |
| 10 · same rewrite | unresolved | 10.692 ms |

Three checked statements each produced two successful Lean invocations reporting no axioms. Two abstentions are expected. An earlier development walkthrough returned unresolved on the identity during a slow run. A repeat and this benchmark completed. The cause of that earlier miss was not isolated.

The learning measurement isolates explicit local lemma reuse and withdrawal on one fixed goal. It does not measure parameter training, independent generalization, or performance on sealed exams. For synthetic ranking experiments see [Training](TRAINING.md).
