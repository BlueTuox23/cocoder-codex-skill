# SPDX-License-Identifier: Apache-2.0
"""CoCoder default graph partitioner. Copyright 2026 Co-Coder Authors.
Apache-2.0, see ../LICENSE. Flitternie/CoCoder 64fddee20db2b7ec992fa7e0f5b088fb9147a0fa.
Modified for this independent Codex skill. The default algorithms were
consolidated from common.py, w_rib_cosine.py, clustering.py, post_processing.py
and tools/partition_into_groups.py. Changes include support for declared
non-Python nodes, use of the Infomap Result API and a standalone entry point.
The upstream SDK integration and unused variants were omitted. See ../NOTICE.
"""
from __future__ import annotations
from collections import Counter, defaultdict
from pathlib import Path
import math

ROLE_THRESHOLD = 0.4


def extract_files(rib: list[dict]) -> dict[str, dict]:
    files = {}
    for m in rib:
        for f in m.get("files", []):
            p = f.get("path", "")
            if p: files[p] = f
    return files


def extract_edges(rib: list[dict]) -> list[tuple[str, str]]:
    files = extract_files(rib)
    return [(d, f.get("path", "")) for m in rib for f in m.get("files", [])
            for d in f.get("dependencies", []) if d in files and d != f.get("path", "")]


def detect_roles(rib: list[dict], threshold: float = 0.5) -> dict[str, str]:
    """in_hub (high in-degree), out_hub (high out-degree), core (rest)."""
    files = extract_files(rib)
    edges = extract_edges(rib)
    non_init = {f for f in files if not f.endswith("__init__.py")}
    n = len(non_init)
    if n <= 1: return {f: "core" for f in non_init}

    deps_of = defaultdict(set)
    depended_by = defaultdict(set)
    for s, t in edges:
        if s in non_init and t in non_init:
            deps_of[t].add(s); depended_by[s].add(t)

    roles = {}
    for f in non_init:
        fi, fo = len(deps_of[f]) / (n - 1), len(depended_by[f]) / (n - 1)
        if fi > threshold: roles[f] = "out_hub"
        elif fo > threshold: roles[f] = "in_hub"
        else: roles[f] = "core"
    return roles


_BUILTIN_TYPES = {"str", "int", "float", "bool", "bytes", "list", "dict", "set",
                  "tuple", "None", "Any", "Optional", "object", "type"}


_DUNDER = {"__init__", "__repr__", "__str__", "__eq__", "__lt__", "__le__",
           "__gt__", "__ge__", "__hash__", "__len__", "__bool__"}


def _build_symbol_vector(file_item: dict) -> Counter:
    vec = Counter()
    # Defined symbols: classes, top-level functions, global_code (higher weight)
    for cls in file_item.get("classes", []):
        name = cls.get("name", "")
        if name:
            vec[name] += 2
            for fn in cls.get("functions", []):
                fn_name = fn.get("name", "")
                if fn_name and fn_name not in _DUNDER:
                    vec[fn_name] += 1
    for fn in file_item.get("functions", []):
        if fn.get("name", ""):
            vec[fn["name"]] += 2
    for gc in file_item.get("global_code", []):
        if gc.get("name", ""):
            vec[gc["name"]] += 2
    # Referenced types in parameter annotations — same key space as definitions
    # so A defining 'Node' (key='Node', w=2) and B referencing 'Node' (key='Node', w=1)
    # properly contribute to the dot product.
    for cls in file_item.get("classes", []):
        for fn in cls.get("functions", []):
            for p in fn.get("parameters", []):
                ptype = p.get("type", "")
                if ptype and ptype not in _BUILTIN_TYPES:
                    vec[ptype] += 1
    for fn in file_item.get("functions", []):
        for p in fn.get("parameters", []):
            ptype = p.get("type", "")
            if ptype and ptype not in _BUILTIN_TYPES:
                vec[ptype] += 1
    return vec


def _cosine_sim(v1: Counter, v2: Counter) -> float:
    common = set(v1.keys()) & set(v2.keys())
    if not common:
        return 0.0
    dot = sum(v1[k] * v2[k] for k in common)
    n1 = math.sqrt(sum(v ** 2 for v in v1.values()))
    n2 = math.sqrt(sum(v ** 2 for v in v2.values()))
    if n1 == 0 or n2 == 0:
        return 0.0
    return dot / (n1 * n2)


def weights_rib_cosine(rib: list[dict], default_weight: float = 0.1) -> dict[tuple, float]:
    files = extract_files(rib)
    edges = extract_edges(rib)
    vectors = {p: _build_symbol_vector(item) for p, item in files.items()
               if not p.endswith("__init__.py")}
    weights = {}
    for source, target in edges:
        sim = _cosine_sim(vectors.get(source, Counter()), vectors.get(target, Counter()))
        # Scale [0,1] → [0,10] using absolute cosine (no max-normalization)
        # so weights are comparable across projects.
        weights[(source, target)] = sim * 10 if sim > 0 else default_weight
    return weights


def infomap_partition(weights: dict[tuple, float], nodes: set[str]) -> dict[str, int]:
    """InfoMap — random walk based, natively directed. (Rosvall & Bergstrom 2008)"""
    from infomap import Infomap
    node_list = sorted(nodes)
    if not node_list:
        return {}
    edge_list = [
        (s, t, w) for (s, t), w in weights.items()
        if w > 0 and s in nodes and t in nodes
    ]
    if not edge_list:
        return {f: i for i, f in enumerate(node_list)}
    node_to_id = {f: i for i, f in enumerate(node_list)}
    im = Infomap(silent=True, directed=True, seed=42)
    for f in node_list: im.add_node(node_to_id[f], name=f)
    for s, t, w in edge_list:
        im.add_link(node_to_id[s], node_to_id[t], w)
    result = im.run()
    partition = {}
    for node_id in result.tree(states=True):
        if node_id.is_leaf:
            partition[node_list[node_id.node_id]] = node_id.module_id
    return partition


def role_grouping(rib, weights, algo_fn, threshold=0.4, **algo_kwargs):
    """Role Detection + algorithm on core files + reassemble non-init files."""
    roles = detect_roles(rib, threshold=threshold)
    in_hubs = sorted(f for f, r in roles.items() if r == "in_hub")
    out_hubs = sorted(f for f, r in roles.items() if r == "out_hub")
    cores = sorted(f for f, r in roles.items() if r == "core")
    core_set = set(cores)
    core_w = {k: v for k, v in weights.items() if k[0] in core_set and k[1] in core_set}

    core_part = algo_fn(core_w, core_set, **algo_kwargs)

    partition = {}; gid = 0
    for f in in_hubs: partition[f] = gid; gid += 1
    cg = defaultdict(list)
    for f, cid in core_part.items(): cg[cid].append(f)
    for _, gf in sorted(cg.items()):
        for f in gf: partition[f] = gid
        gid += 1
    for f in out_hubs: partition[f] = gid
    if out_hubs: gid += 1
    return partition


def lift_independent(partition: dict[str, int], rib: list[dict]) -> dict[str, int]:
    """Split groups where sibling files share a parent but don't depend on each other."""
    edges = extract_edges(rib)
    deps_of = defaultdict(set)
    for s, t in edges: deps_of[t].add(s)

    groups = defaultdict(list)
    for f, gid in partition.items(): groups[gid].append(f)

    new_partition = {}; next_gid = 0

    for gid, files in sorted(groups.items()):
        if len(files) <= 2:
            for f in files: new_partition[f] = next_gid
            next_gid += 1
            continue

        file_set = set(files)
        internal_deps = defaultdict(set)
        internal_depended_by = defaultdict(set)
        for f in files:
            for dep in deps_of.get(f, set()):
                if dep in file_set:
                    internal_deps[f].add(dep)
                    internal_depended_by[dep].add(f)

        internal_hubs = {f for f in files if len(internal_depended_by.get(f, set())) >= 2}

        if not internal_hubs:
            # No hub: split by connected components
            adj = defaultdict(set)
            for f in files:
                for dep in internal_deps.get(f, set()):
                    adj[f].add(dep); adj[dep].add(f)
            visited = set()
            for f in sorted(files):
                if f in visited: continue
                comp = []
                queue = [f]
                while queue:
                    node = queue.pop(0)
                    if node in visited: continue
                    visited.add(node); comp.append(node)
                    for nb in adj.get(node, set()):
                        if nb not in visited: queue.append(nb)
                for cf in comp: new_partition[cf] = next_gid
                next_gid += 1
        else:
            # Has hub: split siblings (files only depending on hub, no dependents)
            siblings, chain_files = [], set()
            for f in files:
                if f in internal_hubs:
                    chain_files.add(f); continue
                f_deps = internal_deps.get(f, set())
                f_dependents = internal_depended_by.get(f, set())
                if f_deps and f_deps.issubset(internal_hubs) and not f_dependents:
                    siblings.append(f)
                else:
                    chain_files.add(f)

            if chain_files:
                for f in sorted(chain_files): new_partition[f] = next_gid
                next_gid += 1
            for f in sorted(siblings):
                new_partition[f] = next_gid; next_gid += 1
            for f in files:
                if f not in new_partition:
                    new_partition[f] = next_gid; next_gid += 1

    return new_partition


def attach_init_files(
    partition: dict[str, int],
    rib: list[dict],
    roles: dict[str, str] | None = None,
) -> tuple[dict[str, int], list[dict]]:
    """Attach __init__.py files after partitioning visible files.

    The returned partition includes init files for ownership/output purposes,
    but the assignment is metadata: init files do not affect role grouping,
    sibling splitting, or merge decisions.
    """
    files = extract_files(rib)
    result = dict(partition)
    attachments = []
    roles = roles or detect_roles(rib)

    def _group_name(gid: int) -> str:
        return f"group_{gid}"

    def _choose_group(candidates: list[str]) -> tuple[int | None, list[str]]:
        by_group: dict[int, list[str]] = defaultdict(list)
        for f in candidates:
            if f in result:
                by_group[result[f]].append(f)
        if not by_group:
            return None, []
        gid, via = sorted(
            by_group.items(),
            key=lambda item: (-len(item[1]), item[0]),
        )[0]
        return gid, sorted(via)

    out_hub_files = [
        f for f, role in roles.items()
        if role == "out_hub" and f in result
    ]
    out_hub_gid, out_hub_via = _choose_group(out_hub_files)
    next_gid = (max(result.values()) + 1) if result else 0

    for init_path in sorted(f for f in files if f.endswith("__init__.py")):
        item = files[init_path]
        deps = [
            d for d in item.get("dependencies", [])
            if d in result and not d.endswith("__init__.py")
        ]
        gid, via = _choose_group(deps)
        reason = "dependency" if gid is not None else ""

        parts = Path(init_path).parts
        is_root_init = len(parts) == 2
        if gid is None and is_root_init and out_hub_gid is not None:
            gid = out_hub_gid
            via = out_hub_via
            reason = "root_out_hub"

        if gid is None:
            parent = str(Path(init_path).parent)
            same_dir = [
                f for f in result
                if not f.endswith("__init__.py")
                and str(Path(f).parent) == parent
            ]
            gid, via = _choose_group(same_dir)
            if gid is not None:
                reason = "same_dir"

        if gid is None:
            gid = next_gid
            next_gid += 1
            via = []
            reason = "hidden_init"

        result[init_path] = gid
        attachments.append({
            "file": init_path,
            "attached_to_group": _group_name(gid),
            "reason": reason,
            "via": via,
        })

    return result, attachments


def _compute_mq(partition: dict[str, int], weights: dict[tuple, float]) -> float:
    if len(set(partition.values())) <= 1:
        return 0.0
    intra = inter = 0.0
    for (s, t), w in weights.items():
        if s in partition and t in partition:
            if partition[s] == partition[t]:
                intra += w
            else:
                inter += w
    total = intra + inter
    return (intra - inter) / total if total else 0.0

def partition(rib):
    weights = weights_rib_cosine(rib)
    roles = detect_roles(rib, threshold=ROLE_THRESHOLD)
    groups = role_grouping(rib, weights, infomap_partition, threshold=ROLE_THRESHOLD)
    groups = lift_independent(groups, rib)
    mq = _compute_mq(groups, weights)
    owners, attachments = attach_init_files(groups, rib, roles)
    return owners, roles, mq, attachments
