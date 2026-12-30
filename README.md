# CoCoder for Codex

[简体中文](README.zh-CN.md) · [Original Co-Coder repository](https://github.com/Flitternie/CoCoder) · [NeurIPS 2026 paper](https://neurips.cc/virtual/2026/poster/148594) · [Planner reference](skills/cocoder/references/usage.md)

An independent Codex skill for deciding **which files can change in parallel, who owns each change and what must pass before integration**. A local Python planner reads source or a declared dependency graph and returns JSON. A Codex coordinator can use that plan to assign work and review results.

This project adapts the graph partitioner from [Co-Coder by Xu Yang, Lunyiu Nie, Ethan Chandra, Stanislav Gannutin, Fangru Lin and Swarat Chaudhuri](https://github.com/Flitternie/CoCoder). This community adaptation targets existing codebases. It is unofficial and implies no endorsement by the authors or OpenAI.

## Quick start

Use CPython 3.11 with `venv`, a POSIX shell and a compatible [Infomap 2.16.1 wheel](https://pypi.org/project/infomap/2.16.1/#files). The reference test environment is Linux with CPython 3.11. The dependency lock also lists Linux and macOS wheels for CPython 3.11–3.14. Other combinations have not been validated here.

```sh
git clone https://github.com/BlueTuox23/cocoder-codex-skill.git
cd cocoder-codex-skill
python3.11 -I -B install.py
skill="$HOME/.agents/skills/cocoder"
"$skill/scripts/plan" . --only-graph --graph examples/graph.json --dispatch
```

The [installer](install.py) copies an explicit list of files, creates a private virtual environment in the skill directory and uses pip to install a hash-checked wheel. It refuses to overwrite an existing destination. It leaves Codex settings and global routing rules unchanged.

To try the planner alone, give `install.py` a fresh `--dest` directory outside your skill search path and set `skill` to that directory. A Codex account is unnecessary for the planner. If installation fails, inspect the incomplete directory and retry with a fresh destination. For an offline install, point pip at a local directory of matching wheels using `PIP_NO_INDEX=1` and `PIP_FIND_LINKS`.

### Understand the example

The [synthetic graph](examples/graph.json) gives `summary.py` two prerequisites. The example command produces `mode=team` with three targets and two writers.

| Phase | Writer 1 | Writer 2 | Condition |
| --- | --- | --- | --- |
| 0 | `src/metrics.py` | `src/reader.py` | Independent inputs |
| 1 | `src/summary.py` | — | Both phase 0 tasks must pass |

Add `--jobs 1` to require one writer. Add `--focus src/metrics.py --focus src/reader.py` to keep the summary as a read-only consumer. The JSON input maps files to prerequisites. Output edges point from prerequisites to consumers.

### Use in Codex

After a default install, start a new Codex session. Try a plan-only request first.

> $cocoder Plan changes to the reader and metrics modules. Keep the summary read-only, identify integration tests and wait before editing.

For real source, run the planner from your project root. Replace the paths with relevant files.

```sh
"$HOME/.agents/skills/cocoder/scripts/plan" . --scope src --dispatch \
  --focus src/reader.py --focus src/metrics.py
```

The [skill](skills/cocoder/SKILL.md) asks the coordinator to check native agent support, use Max effort with isolated member contexts where available and keep responsibility for integration. If Max cannot be confirmed, the coordinator handles the work directly. An [optional worker role](examples/cocoder_worker.toml) is included for clients with compatible role settings. Installing the skill does not activate the role or force any session into Ultra.

## Method and attribution

| Stage | Implementation in this repository |
| --- | --- |
| Index | [inventory.py](skills/cocoder/scripts/inventory.py) extracts Python imports and symbol signatures from an AST. Optional JSON supplies missing dependencies, planned files and other languages. Some literal ROS launch and package references are recognized. |
| Focus | [dispatch.py](skills/cocoder/scripts/dispatch.py) restricts ownership to selected targets while preserving dependencies through unchanged intermediaries. |
| Partition | [partition.py](skills/cocoder/scripts/partition.py) adapts Co-Coder's symbol cosine weights, role threshold of 0.4, directed Infomap with seed 42, sibling splitting and final `__init__.py` attachment. |
| Schedule | [plan.py](skills/cocoder/scripts/plan.py) keeps each file-level strongly connected component with one owner. Cross-owner dependencies create phases. The dispatcher assigns groups to a bounded set of writers. |
| Verify | The coordinator checks write boundaries, interface compatibility, independent counterexamples and integration tests using the [review checklist](skills/cocoder/references/review.md). |

The upstream [partition modules](https://github.com/Flitternie/CoCoder/tree/64fddee20db2b7ec992fa7e0f5b088fb9147a0fa/code_team/cohesionbase/partition) and [grouping tool](https://github.com/Flitternie/CoCoder/blob/64fddee20db2b7ec992fa7e0f5b088fb9147a0fa/code_team/cohesionbase/tools/partition_into_groups.py) are the source of the adapted routines. This version consolidates the defaults, accepts declared non-Python nodes and uses Infomap's Result API. It builds an index from existing source and uses phased scheduling in Codex. The upstream agent runtime, shared task service, benchmarks and datasets are outside this distribution.

## Evidence and limits

Run the checks from the repository root after installation.

```sh
skill="$HOME/.agents/skills/cocoder"
OMP_NUM_THREADS=1 "$skill/.venv/bin/python" -I -B -m unittest discover -s tests -v
```

The tests cover the example, file ownership, dependency order, cycles, read-only paths, installation safeguards and optional diagnostics on synthetic data. Fixed seeds exercise 150 scheduling graphs and 100 focus projections. These tests check behavior of the planner. They do not measure model intelligence, engineering error rates, time savings or billing. The original paper's benchmark results apply to its own experiments.

- The default two-writer cap and 20% minimum estimated load reduction are adjustable heuristics. `work_lines` sums peak per-phase loads using line counts. It omits coordination, review and resource contention. Small edits and serial chains often fit one context.
- Static imports can miss runtime wiring, ambiguous names, generated code and shared state. Check warnings and callers. Use `--graph` to add constraints. A write plan is a coordination agreement without filesystem enforcement.
- For a performance study, fix tasks, model, effort and budgets. Randomize repeated runs. Count coordinator and worker usage separately, include integration time, and score functional correctness with independent tests.

## Privacy and operating boundaries

The planner reads local files without importing project modules, calling a model, starting agents or uploading a graph. Its JSON may reveal project paths and interfaces. Review it before sharing. Codex sessions follow the data controls of the client and service in use.

Two [optional diagnostics](skills/cocoder/references/usage.md) are separate from planning. `mode.py` requires an explicitly configured client binary. `usage.py` queries local child counters. Its `--details` option additionally reads selected session files that may contain private text. Both depend on version-specific client interfaces. Neither runs during installation or ordinary planning. Share sanitized examples instead of session logs in issues.

## Acknowledgments and citation

We thank **Xu Yang, Lunyiu Nie, Ethan Chandra, Stanislav Gannutin, Fangru Lin and Swarat Chaudhuri** for formulating the trade-off between parallel computation and cross-agent communication and for releasing the [Co-Coder implementation](https://github.com/Flitternie/CoCoder). Their work made this adaptation possible.

**When Parallelism Pays Off: Cohesion-Aware Task Partitioning for Multi-Agent Coding**. Advances in Neural Information Processing Systems, 2026. [Conference](https://neurips.cc/virtual/2026/poster/148594) · [OpenReview](https://openreview.net/forum?id=wYda526jWp) · [arXiv](https://arxiv.org/abs/2606.00953)

Please cite the original paper when using the method. The entry below follows the [authors' recommended citation](https://github.com/Flitternie/CoCoder/tree/64fddee20db2b7ec992fa7e0f5b088fb9147a0fa#citing-us). [CITATION.cff](CITATION.cff) identifies this software separately.

```bibtex
@inproceedings{yang2026parallelismpaysoffcohesionaware,
      title={When Parallelism Pays Off: Cohesion-Aware Task Partitioning for Multi-Agent Coding},
      author={Xu Yang and Lunyiu Nie and Ethan Chandra and Stanislav Gannutin and Fangru Lin and Swarat Chaudhuri},
      booktitle={Advances in Neural Information Processing Systems},
      year={2026},
      url={https://openreview.net/forum?id=wYda526jWp},
}
```

## License

Source in this repository is released under [Apache-2.0](LICENSE). The original code retains **Copyright 2026 Co-Coder Authors**. The modified file and [NOTICE](NOTICE) document provenance and changes. Keep the applicable license, attribution and modification notices when redistributing.

[Infomap 2.16.1](https://pypi.org/project/infomap/2.16.1/) is a separately installed [GPL-3.0-or-later](https://github.com/mapequation/infomap/blob/master/LICENSE_GPLv3.txt) dependency. This repository contains no Infomap library or wheel. If you distribute a combined program, environment or image, assess and comply with the applicable GPL obligations, including corresponding source requirements.
