"""Static planner. Does not run project code or start agents."""
from __future__ import annotations
import argparse
from collections import defaultdict
from graphlib import TopologicalSorter
import json
from pathlib import Path
import sys
import xml.etree.ElementTree as ET

sys.path.insert(0, str(Path(__file__).resolve().parent))
from inventory import scan, overlay
from partition import partition, extract_edges, ROLE_THRESHOLD


def components(graph):
    """Find only true file-level cycles with an iterative Kosaraju pass."""
    reverse = {n: set() for n in graph}
    for n in graph:
        for p in graph[n]:
            reverse[p].add(n)
    seen, order = set(), []
    for root in sorted(graph):
        stack = [(root, False)]
        while stack:
            n, done = stack.pop()
            if done:
                order.append(n)
            elif n not in seen:
                seen.add(n)
                stack.append((n, True))
                stack.extend((p, False) for p in sorted(graph[n], reverse=True))
    seen, result = set(), []
    for root in reversed(order):
        if root in seen:
            continue
        component = []
        stack = [root]
        while stack:
            n = stack.pop()
            if n not in seen:
                component.append(n)
                seen.add(n)
                stack.extend(reverse[n])
        result.append(sorted(component))
    return sorted(result)


def schedule(owners, file_deps, jobs):
    """Keep CoCoder groups as owners across phases. A group may depend on itself later."""
    units = components(file_deps)
    unit_of = {f: i for i, files in enumerate(units) for f in files}
    deps = {i: sorted({unit_of[p] for f in files for p in file_deps[f]} - {i})
            for i, files in enumerate(units)}
    # A real cycle spanning groups is atomic and has one designated writer.
    owner = {i: min(owners[f] for f in files) for i, files in enumerate(units)}
    phase, by_key = {}, defaultdict(list)
    for i in TopologicalSorter(deps).static_order():
        # A local dependency can be handled in sequence within the same task.
        phase[i] = max((phase[d] + int(owner[i] != owner[d]) for d in deps[i]), default=0)
        by_key[phase[i], owner[i]].append(i)
    ids = {key: f"T{n:02d}" for n, key in enumerate(sorted(by_key), 1)}
    tasks, phases, batches = {}, defaultdict(list), []
    for (level, group), tid in ids.items():
        members = by_key[level, group]
        need = {ids[phase[d], owner[d]] for i in members for d in deps[i]} - {tid}
        tasks[tid] = {"owner": group, "phase": level, "requires": sorted(need),
                      "files": [f for i in members for f in units[i]]}
        phases[level].append(tid)
    for ready in phases.values():
        batches.extend(ready[i:i + jobs] for i in range(0, len(ready), jobs))
    return tasks, batches, [files for files in units if len(files) > 1]


def build(root, scopes=(), jobs=3, graph=None, only_graph=False, *,
          focus=(), dispatch=False, min_gain=.2):
    if not root.is_dir():
        raise ValueError("Project directory not found")
    if not 1 <= jobs <= 32:
        raise ValueError("--jobs must be between 1 and 32")
    if only_graph and (not graph or scopes):
        raise ValueError("--only-graph needs --graph and cannot be combined with --scope")
    items, ros, shared, warnings, launch_edges = scan(root.resolve(), scopes, only_graph, dispatch=dispatch)
    if graph:
        overlay(items, graph)
    all_items = items
    if focus:
        from dispatch import focus_graph
        items = focus_graph(all_items, focus)
        launch_edges = [(a,b) for a,b in launch_edges if a in items and b in items]
    rib = [{"files": [items[k] for k in sorted(items)]}]
    edges = sorted(set(extract_edges(rib)))
    owners, roles, mq, attachments = partition(rib)
    if set(owners) != set(items):
        raise RuntimeError("Partition did not cover all input nodes")
    file_deps = {k: set(v["dependencies"]) for k, v in items.items()}
    tasks, batches, cycles = schedule(owners, file_deps, jobs)
    plan = {"algorithm": "rib_cos__infomap__role__sibling", "role_threshold": ROLE_THRESHOLD,
            "summary": dict(files=len(items), edges=len(edges), groups=len(set(owners.values())),
                            tasks=len(tasks), batches=len(batches), cycles=len(cycles),
                            mq=round(mq, 4), jobs=jobs),
            "ros_package_requires": ros, "ros_launch_edges": launch_edges,
            "shared_review": shared, "warnings": warnings,
            "cycles": cycles, "hubs": {f: r for f, r in sorted(roles.items()) if r != "core"},
            "batches": batches, "tasks": tasks, "file_to_group": dict(sorted(owners.items())),
            "init_attachments": attachments, "edges_provider_to_consumer": edges}
    if dispatch:
        from dispatch import make_dispatch
        return make_dispatch(plan,all_items,items,jobs,min_gain)
    return plan


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("root", nargs="?", type=Path, default=Path.cwd())
    ap.add_argument("--scope", action="append", default=[], help="relative file or subtree, repeatable")
    ap.add_argument("--graph", type=Path, help="JSON mapping relative files to prerequisite files")
    ap.add_argument("--only-graph", action="store_true", help="skip scanning the project")
    ap.add_argument("--jobs", type=int, help="writer cap, normally 2 for dispatch or 3 for raw plan")
    ap.add_argument("--focus", action="append", default=[], help="limit planned writes to relative file/subtree, repeatable")
    ap.add_argument("--dispatch", action="store_true", help="compact writer plan with interface checks")
    ap.add_argument("--min-gain", type=float, default=None, help="minimum relative line-load reduction per added lane (default .20)")
    ap.add_argument("--brief", action="store_true", help="omit raw edge and partition details")
    args = ap.parse_args()
    try:
        if args.min_gain is not None and not args.dispatch:
            ap.error("--min-gain requires --dispatch")
        if args.dispatch and args.brief:
            ap.error("--dispatch already emits compact output")
        jobs = args.jobs if args.jobs is not None else (2 if args.dispatch else 3)
        value = build(args.root, args.scope, jobs, args.graph, args.only_graph,
                      focus=args.focus, dispatch=args.dispatch,
                      min_gain=args.min_gain if args.min_gain is not None else .2)
    except (OSError, ValueError, SyntaxError, ET.ParseError, ImportError) as exc:
        ap.error(str(exc))
    if args.brief:
        for field in ("file_to_group", "init_attachments", "edges_provider_to_consumer"):
            del value[field]
    if args.dispatch:
        print(json.dumps(value,ensure_ascii=False,separators=(",",":")))
    else:
        print(json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
