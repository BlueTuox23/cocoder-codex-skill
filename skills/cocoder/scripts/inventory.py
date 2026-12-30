"""Build CoCoder's repository interface blueprint (RIB) from local source, without imports."""
from __future__ import annotations
import ast
from collections import defaultdict
import json
import os
import re
import sys
from pathlib import Path, PurePosixPath
import tokenize
import xml.etree.ElementTree as ET

SKIP = {"build", "install", "log", "logs", "node_modules", "dist", "__pycache__",
        "third_party", "venv", "vendor", "site-packages", "bazel-out", "target"}


def safe_name(value: str) -> str:
    if (not isinstance(value, str) or not value or PurePosixPath(value).is_absolute()
            or ".." in PurePosixPath(value).parts or str(PurePosixPath(value)) != value
            or value == "." or "\\" in value or any(ord(x) < 32 for x in value)):
        raise ValueError(f"Expected a normalized project-relative path: {value!r}")
    return value


def source_files(root, scopes):
    found = set()
    for scope in scopes or ["."]:
        base = root if scope == "." else root / safe_name(scope)
        if not base.exists() or base.resolve() != base:
            raise ValueError(f"Missing or symlinked scope: {scope}")
        if base.is_file():
            found.add(base)
            continue
        def fail(exc):
            raise exc
        for parent, dirs, names in os.walk(base, onerror=fail):
            dirs[:] = sorted(d for d in dirs if d not in SKIP and not d.startswith(".")
                             and not (Path(parent) / d).is_symlink())
            for name in names:
                if name.startswith(".") or not (name.endswith(".py") or name == "package.xml"):
                    continue
                file = Path(parent) / name
                if file.is_file() and not file.is_symlink():
                    found.add(file)
    return sorted((p.relative_to(root).as_posix() for p in found))


def function(item):
    args = item.args
    params = [*args.posonlyargs, *args.args, *args.kwonlyargs, args.vararg, args.kwarg]
    def typename(node):
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            return node.value
        return ast.unparse(node)
    return {"name": item.name, "parameters": [{"type": typename(p.annotation)}
            for p in params if p is not None and p.annotation is not None]}


def check_signals(tree):
    """Review hints for boundary conditions, not inferred bugs or mandatory changes."""
    words = set()
    for node in ast.walk(tree):
        if isinstance(node, (ast.Name, ast.Attribute, ast.arg, ast.FunctionDef, ast.AsyncFunctionDef)):
            name = (getattr(node, "id", None) or getattr(node, "attr", None)
                    or getattr(node, "arg", None) or getattr(node, "name", ""))
            words.update(name.lower().split("_"))
    categories = {
        "time": {"stamp", "timestamp", "stamps", "offsets", "ns", "clock", "elapsed"},
        "mask": {"mask", "missing", "weighted", "weights", "visible", "valid", "colored", "confidence"},
        "geometry": {"intrinsics", "transform", "extrinsics", "frame", "projection", "pose", "optical"},
        "storage": {"save", "load", "restore", "persist", "checkpoint", "serialize"},
        "state": {"merge", "update", "reset", "integrate", "accumulate", "cache"},
    }
    return sorted(key for key,identifiers in categories.items() if identifiers & words)


def symbols(tree, path):
    fn = (ast.FunctionDef, ast.AsyncFunctionDef)
    classes, functions, globals_ = [], [], []
    for node in tree.body:
        if isinstance(node, ast.ClassDef):
            classes.append({"name": node.name, "functions": [
                function(f) for f in node.body if isinstance(f, fn)]})
        elif isinstance(node, fn):
            functions.append(function(node))
        elif isinstance(node, (ast.Assign, ast.AnnAssign)):
            targets = node.targets if isinstance(node, ast.Assign) else [node.target]
            globals_.extend({"name": t.id} for t in targets if isinstance(t, ast.Name))
    return dict(path=path, classes=classes, functions=functions, global_code=globals_)


def module_index(paths, manifests):
    # A ROS workspace can contain several Python roots. Resolve only unique names.
    names = defaultdict(set)
    for path in sorted(paths):
        stem = PurePosixPath(path).with_suffix("")
        parts = stem.parts[:-1] if stem.name == "__init__" else stem.parts
        # Only project, src, true package roots and ROS package/script roots.
        # Do not match an arbitrary leaf such as other/json.py to import json.
        roots = {0}
        for i in range(1, len(parts)):
            parent = PurePosixPath(*parts[:i])
            package = parent / parts[i] / "__init__.py"
            if (parent.name == "src" or parent in manifests or str(package) in paths
                    or (parent.name == "scripts" and parent.parent in manifests)):
                roots.add(i)
        for i in sorted(roots):
            if parts[i:] and all(s.isidentifier() for s in parts[i:]):
                names[".".join(parts[i:])].add(path)
    return names


def dependencies(path, tree, paths, names, warnings):
    parent = PurePosixPath(path).parent
    found = set()

    dynamic = {"__import__", "import_module"}
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.module == "importlib":
            dynamic.update(a.asname or a.name for a in node.names if a.name == "import_module")

    def resolve(name, level):
        if not name:
            return None
        base = parent
        if level > 1:
            if level - 1 > len(parent.parts):
                return None
            base = parent.parents[level - 2]
        # Unqualified sibling imports are common in ROS console scripts.
        local = base.joinpath(*name.split("."))
        for target in (f"{local}.py", f"{local}/__init__.py"):
            if target in paths:
                return target
        if level or name.split(".")[0] in sys.stdlib_module_names:
            return None
        candidates = names.get(name, set())
        if len(candidates) == 1:
            return next(iter(candidates))
        if candidates:
            warnings.add(f"{path}: ambiguous import {name}, use --graph")
        return None

    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom):
            for alias in node.names:
                full = ".".join(x for x in (node.module, alias.name) if x)
                dep = resolve(full, node.level) or resolve(node.module, node.level)
                if dep:
                    found.add(dep)
                elif node.level:
                    warnings.add(f"{path}:{node.lineno}: unresolved relative import {full}")
        elif isinstance(node, ast.Import):
            for alias in node.names:
                dep = resolve(alias.name, 0)
                if dep:
                    found.add(dep)
        elif isinstance(node, ast.Call) and (getattr(node.func, "id", "") in dynamic
                or getattr(node.func, "attr", "") == "import_module"):
            literal = getattr(node.args[0], "value", None) if node.args else None
            dep = resolve(literal, 0) if isinstance(literal, str) and not literal.startswith(".") else None
            if dep:
                found.add(dep)
            else:
                warnings.add(f"{path}:{node.lineno}: check dynamic import manually")
    return sorted(found - {path})


def scan(root, scopes, only_graph=False, *, dispatch=False):
    paths = [] if only_graph else source_files(root, scopes)
    py = {p for p in paths if p.endswith(".py")}
    names = module_index(py, {PurePosixPath(p).parent for p in paths if p.endswith("package.xml")})
    launches, executables = {}, defaultdict(set)
    items, packages, shared, warnings = {}, {}, [], set()
    for path in paths:
        file = root / path
        if path in py:
            with tokenize.open(file) as stream:
                tree = ast.parse(stream.read(), filename=path)
            if path.endswith(".launch.py"):
                launches[path] = tree
            items[path] = symbols(tree, path)
            if dispatch:
                items[path]["_lines"] = max((n.end_lineno or 1 for n in tree.body), default=1)
                items[path]["_signals"] = check_signals(tree)
            items[path]["dependencies"] = dependencies(path, tree, py, names, warnings)
        elif file.name == "package.xml":
            doc = ET.parse(file).getroot()
            name = doc.findtext("name", "").strip()
            if not name or name in packages:
                raise ValueError(f"Invalid or duplicate ROS package {name!r}: {path}")
            packages[name] = {(x.text or "").strip() for x in doc
                              if x.tag == "depend" or x.tag.endswith("_depend")}
            shared.append(path)
            cmake = file.with_name("CMakeLists.txt")
            if cmake.is_file() and not cmake.is_symlink():
                shared.append(cmake.relative_to(root).as_posix())
                # Restrict to literal install(PROGRAMS ... DESTINATION ... [RENAME ...]).
                content = re.sub(r"#[^\n]*", "", cmake.read_text(encoding="utf-8"))
                for body in re.findall(r"(?is)\binstall\s*\(\s*PROGRAMS\s+([^()]*)\)", content):
                    fields = body.replace('"', '').split()
                    if "DESTINATION" not in fields:
                        continue
                    sources = fields[:fields.index("DESTINATION")]
                    for src in sources:
                        target = str(PurePosixPath(path).parent / src)
                        if target in py:
                            rename = re.search(r"\bRENAME\s+([^\s\"]+)", body)
                            exe = rename[1] if rename and len(sources) == 1 else Path(src).name
                            executables[name, exe].add(target)
        else:
            warnings.add(f"{path}: use --graph for non-Python nodes")
    ros = {n: sorted((set(packages) & deps) - {n}) for n, deps in sorted(packages.items())}
    launch_edges = []
    for path, tree in launches.items():
        launch_deps = set()
        for call in (n for n in ast.walk(tree) if isinstance(n, ast.Call)):
            fn = getattr(call.func, "id", None) or getattr(call.func, "attr", None)
            if fn == "Node":
                kw = {k.arg: k.value.value for k in call.keywords if isinstance(k.value, ast.Constant)
                      and isinstance(k.value.value, str)}
                pkg, exe = kw.get("package"), kw.get("executable")
                matches = executables.get((pkg, exe), set())
                if len(matches) == 1:
                    launch_deps.update(matches)
                elif pkg in packages or not pkg:
                    warnings.add(f"{path}:{call.lineno}: verify launch node {pkg}/{exe} with --graph")
            elif fn == "PythonLaunchDescriptionSource":
                for arg in ast.walk(call):
                    if (isinstance(arg, ast.Constant) and isinstance(arg.value, str)
                            and arg.value.endswith(".launch.py")):
                        target = str(PurePosixPath(path).parent / arg.value)
                        if target in py and target != path:
                            launch_deps.add(target)
        launch_edges.extend((d, path) for d in sorted(launch_deps))
        items[path]["dependencies"] = sorted(launch_deps.union(items[path]["dependencies"]))
    return items, ros, sorted(shared), sorted(warnings), launch_edges


def overlay(items, filename):
    """Allow planned files, non-Python files, build edges and runtime data dependencies."""
    data = json.loads(Path(filename).read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError("--graph requires an object mapping file to prerequisite files")
    for name, deps in data.items():
        safe_name(name)
        if not isinstance(deps, list):
            raise ValueError(f"Expected a list of dependencies for {name}")
        for dep in deps:
            safe_name(dep)
            if dep not in data and dep not in items:
                raise ValueError(f"{name} has undeclared dependency {dep}")
        node = items.setdefault(name, {"path": name, "dependencies": []})
        node["dependencies"] = sorted((set(node["dependencies"]) | set(deps)) - {name})
