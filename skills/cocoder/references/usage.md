# Planner reference

## Setup and scope

`scripts/plan` runs Python in isolated mode with one OpenMP thread. The standalone installer prepares `.venv` inside this skill directory. If you copied the folder manually, run the following from the copied folder in a clean environment with CPython 3.11 and venv.

```sh
python3.11 -m venv .venv
.venv/bin/python -I -m pip install --only-binary=:all: --require-hashes --no-deps -r requirements.txt
```

To reuse a trusted environment with Infomap 2.16.1, set `COCODER_PYTHON` to its interpreter's absolute path. From the project root, adapt the paths to your installation and candidate files.

```sh
plan="$HOME/.agents/skills/cocoder/scripts/plan"
"$plan" . --scope src --scope tests --brief
"$plan" . --scope src --graph dependencies.json
"$plan" . --only-graph --graph dependencies.json --dispatch --jobs 2
```

`--graph` takes a UTF-8 JSON object mapping each relative path to its **prerequisites**. Edges are added to any scanned imports. Declare every referenced file that the scan does not cover. `--only-graph` skips the scan, disallows `--scope` and requires a complete graph. Planned files and non-Python deliverables are allowed.

```json
{
  "src/reader.py": [],
  "src/metrics.py": [],
  "src/summary.py": ["src/reader.py", "src/metrics.py"]
}
```

## Interpreting a plan

- Index relevant source roots with repeatable `--scope`. Directory walks skip hidden entries, symlinks and common build and dependency trees. A narrower scope can omit relevant imports. Resolve ambiguous names and dynamic imports manually. Use explicit edges for other languages and runtime dependencies.
- `edges_provider_to_consumer` points from a prerequisite to a consumer, the reverse of the JSON lookup direction. `file_to_group` is the preliminary partition. `tasks` assigns actual work. Files within a task are in dependency order except inside cycles. `batches` respects the job cap. `--brief` omits edges, group membership and initialization attachments. `mq` summarizes weighted locality. A single group returns zero by convention.
- `ros_launch_edges` includes candidate links inferred from literal ROS launch nodes, CMake installation rules and some adjacent launch files. Conditional nodes can add speculative edges. Package dependencies appear separately in `ros_package_requires`. Inspect `shared_review`, topics, macros and resource conflicts by hand.
- `--focus` takes a relative file or subtree and can be repeated. Dependency paths through unchanged nodes are preserved between targets. This restricts candidate ownership only. Without a focus, every indexed file is a candidate. File write permission always comes from the task.
- `--dispatch` emits a compact plan. Use `writers[].steps[].write` for file ownership, `phase` for barriers and `after` for prerequisite task IDs. Each writer handles its steps in order. `providers` and `consumers` contain at most eight immediate neighbors each. An `_omitted` suffix gives extra counts. Omit both `--dispatch` and `--focus` to inspect the full graph. See [review checks](review.md).
- `--jobs` caps positions at 1–32. The default is 2 in dispatch and 3 in the full plan. `--jobs 1` forces solo planning for nonempty inputs. `--min-gain` accepts 0–1 in dispatch. Its default 0.20 requires the estimated load to fall by at least 20% per additional active position, compounded across jumps. The estimate sums the largest writer load in each phase. Source cost uses the last top-level statement's ending line, with a minimum of one. A declaration without source counts as one. The heuristic omits communication and integration costs.

## Optional local diagnostics

The planner calls neither helper. Use them only in a trusted local environment with the user's permission. Internal Codex schemas vary. Treat unavailable values as unknown.

`scripts/mode.py` needs a trusted absolute path in `COCODER_CODEX_BIN` and the current `CODEX_THREAD_ID`. It calls the client's app-server with `includeTurns=false` and reports the current configuration, `child` or `unknown`. It never picks a binary from a project. An unavailable mode must not trigger automatic delegation.

`scripts/usage.py` accepts unique task names of **direct children** of this thread. In the skill directory, run only when usage accounting is requested.

```sh
.venv/bin/python -I -B scripts/usage.py worker_a worker_b
.venv/bin/python -I -B scripts/usage.py --details worker_a worker_b
```

The helper queries a compatible local Codex `state_5.sqlite` database in read-only mode. `--details` additionally scans the selected children's session files for cumulative usage events, which can involve reading sensitive records. It emits only task names, counters, scope and availability flags. Missing or inconsistent breakdowns are withheld. Keep terminal output local.

Totals exclude the coordinator. For reused workers subtract before from after. Cached tokens are a subset of input and reasoning tokens are included in output. Do not add cumulative snapshots or interpret token counts as charges.

## Provenance

The partitioner adapts [Co-Coder's partition code](https://github.com/Flitternie/CoCoder/tree/64fddee20db2b7ec992fa7e0f5b088fb9147a0fa/code_team/cohesionbase) and its default grouping pipeline. See [the paper](https://arxiv.org/abs/2606.00953), [NOTICE](../NOTICE) and [Apache 2.0 license](../LICENSE). [Infomap](https://pypi.org/project/infomap/2.16.1/) is a separate GPL-3.0-or-later dependency.
