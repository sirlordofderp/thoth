# Engineering map

| Area | Entry points |
|---|---|
| Desktop, CLI and local sessions | desktop.py, thoth.py, session.py, notebook_limits.py |
| Exact linear systems and witnesses | linear_exact.py, target_exact.py, local_stdio.py |
| Typed relations and evolving goals | relation_notebook.py, episodes.py, workbench.py |
| Proof search and passive Lean input | propositions.py, proof_graph.py, lean_reader.py, lean_digest.py |
| Reusable theorem application | transfer/skills.py, transfer/lemma_book.py |
| Local learning and representation | numeric_net.py, transfer/policy.py, transfer/notebook.py, math_tokens.py |

The JSON-lines bridge (--stdio) is local to one process. It supports capabilities, target and receipt without notebook access. Begin with {"id":"start","revision":0,"action":"capabilities"}.

## Historical development results

On the original Surface Pro 9 build, seven relevant rules recovered all 512 deliberately selected synthetic misses. Conventional extended search also solved 512. All 128 false controls had witnesses. In the 48-case composition follow-up, 46 example-assisted proofs used multiple distinct rules. The upgraded conventional method also solved all 48. The cases share templates.

The earlier 140-coefficient selector reduced arithmetic rewrites on a different workload. Both it and fixed search solved all 512 goals there. No reliable whole-request speed advantage was established. The learned selector and the symbolic lemma engine are separate. The historical workloads used two logical CPUs and a 2 GiB job cap. These measurements are inherited from the earlier development build. The companion has no embedded benchmark suite or automatic job cap.

The frozen historical baseline, multi-worker experiments and private model artifacts stay outside this distribution. The [preview benchmark](BENCHMARK.md) covers the public Windows notebook and the Linux x86_64 CI path. The optional training experiments have separate [resource controls](TRAINING.md).
