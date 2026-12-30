---
name: cocoder
description: "Plan and coordinate cross-module coding, research experiments and independent review using Co-Coder dependency graphs. Use when explicitly invoked with $cocoder, when the user requests a CoCoder team or when the user has enabled an Ultra routing rule. Skip casual mentions and respect requests for solo work."
license: Apache-2.0
---

# CoCoder for Codex

Keep the coordinator responsible for the problem definition, final reasoning, integration and acceptance. Preserve existing edits. Planning and review requests stay read-only. Delegation carries only the original permissions.

## Decide whether to split

Handle a small edit, a serial chain or a shared mutable resource in one context. For a requested team, assign a substantive independent check when supported. Separate experiments by data, method or counterexample only when results can be reconciled independently.

For code changes, first establish the intended write set. Run this skill's `scripts/plan` from its installation directory using an explicit project root, or use its absolute path. Index the relevant packages and restrict candidate edits with `--focus`. For example, from a project root with the default installation:

```sh
"$HOME/.agents/skills/cocoder/scripts/plan" . --scope src --dispatch \
  --focus src/reader.py --focus src/metrics.py
```

Adapt the paths to the actual project. Read `warnings`, inspect callers and verify units, interfaces, configuration, runtime links and shared resources. Confirm uncertain edges or add an explicit graph. Treat `mode` as a recommendation. Line counts approximate work. See [planner options and examples](references/usage.md).

## Coordinate and review

- Check client support and user intent before delegation. Use native agents with `reasoning_effort="max"` and `fork_turns="none"` for every member including reviewers, inheriting the model. If a client exposes only roles, verify a configured Max role. If support is unclear, explain the limit and work solo. Keep the coordinator's effort unchanged. Members never delegate.
- Start from two execution slots, which can include the coordinator. Adjust for available capacity and task cost. Keep each file and each dependency cycle with one writer. Run a later `phase` only after its prerequisites in `after` pass. Reuse the same writer when a group resumes.
- Give members just the goal, project root, write set, relevant contracts, checks and acceptance commands. Batch independent reads and probes, preserving individual exit statuses. Keep dependent steps in order. Ask for a counterexample, changed files, evidence and unresolved risks. Report issues outside the write set without editing those files.
- The coordinator checks caller compatibility and probes a different failure case. Use the [review checklist](references/review.md) for applicable signals, unspecified behavior and comparisons with trusted baselines. Review the final diff, check write boundaries and run integration and regression tests. Isolate or serialize shared builds, devices and compute resources.
- Report verified outcomes, omissions and uncertainty. Measure usage only on explicit request. Keep private source, plans and session records out of public reports.

See [NOTICE](NOTICE) for the original authors and changes.
