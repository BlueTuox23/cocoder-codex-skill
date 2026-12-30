"""Map focused CoCoder work to a small, stable set of writers. No project imports."""
from collections import defaultdict
from pathlib import PurePosixPath
from inventory import safe_name


def focus_graph(items, focus):
    """Keep the read context while restricting ownership to explicit write targets.

    Preserve transitive dependencies through an unchanged intermediary. A search
    stops at the first editable node on each path, including in cycles.
    """
    targets = set() if focus else set(items)
    for raw in focus or ():
        name = safe_name(raw)
        matches = {f for f in items if f == name or f.startswith(name + "/")}
        if not matches:
            raise ValueError(
                f"Target {name!r} is outside the indexed scope, use --scope or --graph"
            )
        targets.update(matches)
    focused = {}
    for f in sorted(targets):
        frontier = list(items[f]["dependencies"])
        seen, providers = set(), set()
        while frontier:
            p = frontier.pop()
            if p in seen or p == f:
                continue
            seen.add(p)
            if p in targets:
                providers.add(p)
            else:
                frontier.extend(items[p]["dependencies"])
        focused[f] = dict(items[f], dependencies=sorted(providers))
    return focused


def assign(tasks, items, cap):
    """Keep one owner per group. Balance simultaneous load across barrier phases."""
    cost = defaultdict(lambda: defaultdict(int))
    for task in tasks.values():
        weight = sum(max(1, items[f].get("_lines", 1)) for f in task["files"])
        cost[task["owner"]][task["phase"]] += weight
    lanes = [defaultdict(int) for _ in range(cap)]
    owners = {}
    order = sorted(cost, key=lambda g: (-sum(cost[g].values()), g))
    for group in order:
        # Place long groups first. Prefer a previously used lane when phases do not overlap.
        def burden(i):
            return (
                max(lanes[i].get(p, 0) + size for p, size in cost[group].items()),
                sum(lanes[i].get(p, 0) for p in cost[group]),
                i,
            )

        lane = min(range(cap), key=burden)
        owners[group] = lane
        for phase, weight in cost[group].items():
            lanes[lane][phase] += weight
    phases = {p for lane in lanes for p in lane}
    return owners, sum(max(lane.get(p, 0) for lane in lanes) for p in phases)


def choose(tasks, items, jobs, min_gain):
    if not 0 <= min_gain <= 1:
        raise ValueError("--min-gain must be between 0 and 1")
    if not tasks:
        return {}, 0, 0
    best, serial = assign(tasks, items, 1)
    work = serial
    workers = 1
    for cap in range(2, min(jobs, len(tasks)) + 1):
        candidate, cost = assign(tasks, items, cap)
        # If an extra position made no difference, a later jump must still
        # justify each new position (e.g. four equal tasks on two or four workers).
        count = len(set(candidate.values()))
        if count <= workers or cost >= work:
            continue
        if cost / work <= (1 - min_gain) ** (count - workers) + 1e-12:
            best, work, workers = candidate, cost, count
    return best, serial, work


def make_dispatch(plan, items, focused, jobs, min_gain):
    mapping, serial, parallel = choose(plan["tasks"], items, jobs, min_gain)
    downstream = defaultdict(set)
    for file, meta in items.items():
        for dep in meta["dependencies"]:
            downstream[dep].add(file)
    lanes = {}
    for tid, t in sorted(plan["tasks"].items(), key=lambda pair: (pair[1]["phase"], pair[0])):
        lane = mapping[t["owner"]]
        dest = lanes.setdefault(lane, {"id": lane + 1, "steps": []})
        dest["steps"].append(dict(id=tid, phase=t["phase"], write=t["files"], after=t["requires"]))
    assigned = [f for lane in lanes.values() for step in lane["steps"] for f in step["write"]]
    if len(set(assigned)) != len(assigned) or set(assigned) != set(focused):
        raise RuntimeError("Writer ownership mismatch")
    for lane in lanes.values():
        files = {f for step in lane["steps"] for f in step["write"]}
        deps = {d for f in files for d in items[f]["dependencies"]} - files
        users = {u for f in files for u in downstream[f]} - files
        signals = {tag for f in files for tag in items[f].get("_signals", ())}
        lane["checks"] = sorted(signals)
        # First read shared interfaces and the nearest consumers. Keep the
        # machine-readable full graph available separately on high fan-out.
        for key, values in (("providers", deps), ("consumers", users)):
            ranked = sorted(
                values,
                key=lambda f: (f not in focused, PurePosixPath(f).name.startswith("test_"), f),
            )
            lane[key] = ranked[:8]
            if len(ranked) > 8:
                lane[key + "_omitted"] = len(ranked) - 8
    return dict(
        mode="team" if len(lanes) > 1 else ("solo" if lanes else "empty"),
        indexed=len(items),
        targets=len(focused),
        groups=plan["summary"]["groups"],
        # A proxy in source lines, never a time or price estimate.
        work_lines=dict(serial=serial, parallel=parallel),
        writers=[lanes[i] for i in sorted(lanes)],
        cycles=plan["cycles"],
        warnings=plan["warnings"],
        shared_review=plan["shared_review"],
        ros_package_requires=plan["ros_package_requires"],
    )
