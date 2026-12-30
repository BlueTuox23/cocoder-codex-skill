"""Run with CoCoder's isolated Python, no target project modifications."""
import json
from pathlib import Path
import random
import sys
from tempfile import TemporaryDirectory
import unittest

base = Path(__file__).resolve().parents[1] / "skills" / "cocoder"
sys.path.insert(0, str(base / "scripts"))
from plan import build, schedule, components
from partition import weights_rib_cosine, lift_independent


def check(plan):
    by_file = {}
    done = set()
    for n, batch in enumerate(plan["batches"]):
        assert len(batch) <= plan["summary"]["jobs"]
        assert len({plan["tasks"][tid]["owner"] for tid in batch}) == len(batch)
        for tid in batch:
            t = plan["tasks"][tid]
            assert set(t["requires"]) <= done
            for f in t["files"]:
                assert f not in by_file
                by_file[f] = (n, tid)
        done.update(batch)
    assert done == set(plan['tasks'])
    assert set(by_file) == set(plan['file_to_group'])
    for a, b in plan["edges_provider_to_consumer"]:
        assert by_file[a][0] < by_file[b][0] or by_file[a][1] == by_file[b][1]
    for cyc in plan["cycles"]:
        assert len({by_file[f] for f in cyc}) == 1


class PlannerTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()

    def write(self, files):
        for name, text in files.items():
            p = self.root/name
            p.parent.mkdir(exist_ok=True,parents=True)
            p.write_text(text)

    def plan(self, **kw):
        value = build(self.root, **kw)
        check(value)
        return value

    def test_empty_single_init(self):
        self.assertFalse(self.plan()["tasks"])
        self.write({"foo/__init__.py": ""})
        self.assertEqual(self.plan()["summary"]["files"], 1)

    def test_two_communities_and_no_execution(self):
        self.write({"a.py":"import b\nraise SystemExit('never run')","b.py":"import a",
                    "c.py":"import d","d.py":"import c", "e.py":"", "f.py":""})
        result = self.plan()
        groups = result["file_to_group"]
        self.assertEqual(groups["a.py"], groups["b.py"])
        self.assertNotEqual(groups["a.py"], groups["c.py"])
        self.assertEqual(result["cycles"], [["a.py","b.py"],["c.py","d.py"]])

    def test_hubs(self):
        self.write({"core.py":"", "a.py":"import core", "b.py":"import core",
                    "c.py":"import core", "all.py":"import a,b,c"})
        self.assertEqual(self.plan()["hubs"], {"core.py":"in_hub","all.py":"out_hub"})

    def test_relative_packages_and_paths(self):
        self.write({"p/__init__.py":"from .a import A", "p/a.py":"class A: pass",
                    "p/q/b.py":"from ..a import A", "other.py":"from p import a",
                    "build/bad.py":"# skipped", "third_party/bad.py":"syntax error"})
        (self.root/"linked.py").symlink_to(self.root/"p/a.py")
        val = self.plan()
        self.assertEqual(val["summary"]["files"], 4)
        self.assertEqual(val["summary"]["edges"], 3)
        self.assertEqual(val["init_attachments"][0]["reason"],"dependency")

    def test_cosine(self):
        rib=[{"files":[{"path":"x.py","classes":[{"name":"Pose"}]},
                       {"path":"y.py","dependencies":["x.py"],
                        "functions":[{"name":"track","parameters":[{"type":"Pose"}]}]},
                       {"path":"z.py","dependencies":["x.py"]}]}]
        w=weights_rib_cosine(rib)
        self.assertAlmostEqual(w["x.py","y.py"],10/(5**.5))
        self.assertEqual(w["x.py","z.py"],0.1)

    def test_siblings(self):
        items = [{"path": name, "dependencies": deps} for name, deps in
                 [("a.py",[]),("b.py",["a.py"]),("c.py",["a.py"])]]
        self.assertEqual(len(set(lift_independent({f["path"]:0 for f in items},
                                                  [{"files":items}]).values())),3)

    def test_cycle_and_overlay(self):
        path = self.root/"graph.json"
        path.write_text(json.dumps({"a.hpp":["b.cpp"],"b.cpp":["a.hpp"],"c.md":["b.cpp"]}))
        self.assertEqual(self.plan(graph=path,only_graph=True)["cycles"],[["a.hpp","b.cpp"]])
        for invalid in ({"foo":["lost"]},{"../escape":[]},{"abs":"/no"},{"/a":[]}):
            path.write_text(json.dumps(invalid))
            with self.assertRaises(ValueError):
                self.plan(graph=path,only_graph=True)

    def test_group_cycle_is_not_a_file_cycle(self):
        tasks,batches,cycles=schedule({"a":0,"b":1,"c":0},{"a":set(),"b":{"a"},"c":{"b"}},3)
        self.assertEqual(cycles,[])
        self.assertEqual(len(batches),3)
        self.assertEqual([tasks[x[0]]["files"] for x in batches],[["a"],["b"],["c"]])

    def test_ros_packages(self):
        self.write({"p/package.xml":"<package><name>p</name><exec_depend>q</exec_depend></package>",
                    "q/package.xml":"<package><name>q</name></package>","p/CMakeLists.txt":""})
        val = self.plan()
        self.assertEqual(val["ros_package_requires"], {"p":["q"],"q":[]})
        self.assertIn("p/CMakeLists.txt", val["shared_review"])

    def test_imports(self):
        self.write({"other/json.py":"", "lib.py":"", "scripts/a.py":"",
                    "main.py":"import json\nfrom importlib import import_module as load\nload('lib')\nload(name)"})
        val = self.plan()
        self.assertEqual(val["edges_provider_to_consumer"], [("lib.py","main.py")])
        self.assertEqual(len(val["warnings"]), 1)

    def test_launch_edges(self):
        self.write({"p/package.xml":"<package><name>p</name></package>",
                    "p/CMakeLists.txt":"install(PROGRAMS p/node.py DESTINATION lib/p RENAME mapper)",
                    "p/p/node.py":"", "p/launch/common.launch.py":"",
                    "p/launch/start.launch.py":"Node(package='p', executable='mapper')\nPythonLaunchDescriptionSource('common.launch.py')"})
        val = self.plan()
        self.assertEqual(len(val["ros_launch_edges"]), 2)
        self.assertEqual(val["summary"]["edges"], 2)

    def test_bad_syntax(self):
        self.write({"bad.py":"if:"})
        with self.assertRaises(SyntaxError):
            self.plan()

    def test_random_graphs(self):
        rng=random.Random(917)
        for _ in range(150):
            n=rng.randrange(1,35)
            owners={f:rng.randrange(5) for f in range(n)}
            deps={f:{i for i in owners if i!=f and rng.random()<.08} for f in owners}
            jobs=rng.randint(1,5)
            tasks,batches,cycles=schedule(owners,deps,jobs)
            check({"batches":batches,"summary":{"jobs":jobs},"tasks":tasks,
                   "file_to_group":owners,"edges_provider_to_consumer":[(p,f) for f in deps for p in deps[f]],
                   "cycles":cycles})
            reach={k:v|{k} for k,v in deps.items()}
            for i in owners:
                for s in reach.values():
                    if i in s: s.update(reach[i])
            self.assertEqual({frozenset(c) for c in components(deps)},
                             {frozenset(x for x in reach[k] if k in reach[x]) for k in owners})


from dispatch import choose, focus_graph
from usage import measure
import sqlite3
from contextlib import closing


class DispatchTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()

    def scatter(self, files, **kw):
        for name, text in files.items():
            p = self.root / name
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(text)
        return build(self.root, dispatch=True, **kw)

    def test_empty_solo(self):
        self.assertEqual(self.scatter({})["mode"], "empty")
        files = {"a.py": "import b", "b.py": "import c", "c.py": ""}
        self.assertEqual(self.scatter(files)["mode"], "solo")
        for target in ("missing", "../b.py", "./c.py", "/a.py", "b"):
            with self.assertRaises(ValueError):
                self.scatter({}, focus=[target])

    def test_read_only_bridge(self):
        files = {
            "base.py": "pass",
            "bridge.py": "import base",
            "consumer.py": "import bridge",
            "end.py": "import consumer",
        }
        focus = ["base.py", "consumer.py"]
        result = self.scatter(files, focus=focus)
        self.assertEqual(result["indexed"], 4)
        self.assertEqual(result["targets"], 2)
        self.assertEqual(result["mode"], "solo")
        writer = result["writers"][0]
        self.assertEqual(writer["providers"], ["bridge.py"])
        self.assertEqual(writer["consumers"], ["bridge.py", "end.py"])
        self.assertEqual([f for t in writer["steps"] for f in t["write"]], focus)
        self.assertEqual(
            build(self.root, focus=focus)["edges_provider_to_consumer"],
            [("base.py", "consumer.py")],
        )

    def test_read_only_cycle(self):
        files = {"a.py": "import b", "b.py": "import c", "c.py": "import a"}
        z = self.scatter(files, focus=["a.py", "c.py"])
        self.assertEqual(z["cycles"], [["a.py", "c.py"]])
        self.assertEqual(len(z["writers"]), 1)
        self.assertEqual(z["writers"][0]["steps"][0]["write"], ["a.py", "c.py"])

    def test_overlay_scope_and_tags(self):
        path = self.root / "map.json"
        path.write_text(
            json.dumps({"src/code.cpp": ["in.hpp"], "in.hpp": [], "test.txt": ["src/code.cpp"]})
        )
        result = self.scatter({}, graph=path, only_graph=True, focus=["src"])
        one = result["writers"][0]
        self.assertEqual(one["providers"], ["in.hpp"])
        self.assertEqual(one["consumers"], ["test.txt"])
        self.assertEqual(one["steps"][0]["write"], ["src/code.cpp"])
        files = {"src/mod.py": "def update_pose(mask,stamp_ns):\n    save(mask)"}
        z = self.scatter(files, graph=path, focus=["src/mod.py"])
        self.assertEqual(
            z["writers"][0]["checks"], ["geometry", "mask", "state", "storage", "time"]
        )

    def test_limited_interfaces(self):
        files = {f"m{n}.py": "import api" for n in range(15)}
        w = self.scatter(dict(files, **{"api.py": ""}), focus=["api.py"])["writers"][0]
        self.assertEqual(len(w["consumers"]), 8)
        self.assertEqual(w["consumers_omitted"], 7)

    def test_thresholds_and_limits(self):
        files = {f"m{n}.py": "pass\n" * 5 for n in range(4)}
        self.assertEqual(len(self.scatter(files, jobs=4)["writers"]), 4)
        self.assertEqual(len(self.scatter(files, jobs=4, min_gain=0.4)["writers"]), 2)
        self.assertEqual(len(self.scatter(files, jobs=3)["writers"]), 2)
        self.assertEqual(self.scatter(files, jobs=1)["mode"], "solo")
        self.assertEqual(self.scatter(files, min_gain=1)["mode"], "solo")
        for g in (-0.01, 1.1, float("nan")):
            with self.assertRaises(ValueError):
                self.scatter(files, min_gain=g)
        files["m0.py"] = "pass\n" * 200
        self.assertEqual(self.scatter(files)["mode"], "solo")
        self.assertEqual(self.scatter(files, min_gain=0)["mode"], "team")

    def test_sparse_work_distribution(self):
        tasks = {
            "A": dict(owner=1, phase=0, files=["a"]),
            "B": dict(owner=2, phase=1, files=["b"]),
            "C": dict(owner=1, phase=2, files=["c"]),
            "D": dict(owner=3, phase=1, files=["d"]),
        }
        assignment, s, p = choose(tasks, {f: {} for f in "abcd"}, 3, 0.20)
        self.assertEqual((s, p), (4, 3))
        self.assertNotEqual(assignment[2], assignment[3])
        self.assertEqual(len(set(assignment.values())), 2)

    def test_random_projection(self):
        rng = random.Random(9155)

        def reachable(g, src):
            todo, seen = [src], set()
            while todo:
                u = todo.pop()
                if u not in seen:
                    seen.add(u)
                    todo.extend(g[u]["dependencies"])
            return seen

        for _ in range(100):
            names = [f"mod{i}" for i in range(rng.randrange(2, 35))]
            graph = {
                k: dict(
                    dependencies=[n for n in names if k != n and rng.random() < 0.10],
                    _lines=rng.randint(1, 300),
                )
                for k in names
            }
            target = rng.sample(names, rng.randint(1, len(names)))
            sub = focus_graph(graph, target)
            for f in target:
                self.assertEqual(reachable(sub, f), reachable(graph, f) & set(target))
            owners = {f: rng.randrange(5) for f in target}
            cap = rng.randint(1, 4)
            tasks, _, cycles = schedule(
                owners, {k: set(r["dependencies"]) for k, r in sub.items()}, cap
            )
            assignment, serial, parallel = choose(tasks, graph, cap, 0.2)
            self.assertEqual(serial, sum(sub[k]["_lines"] for k in target))
            self.assertLessEqual(parallel, serial)
            self.assertLessEqual(len(set(assignment.values())), cap)
            self.assertEqual(set(assignment), {task["owner"] for task in tasks.values()})


class UsageTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.path = self.root / "sessions" / "counter.jsonl"
        self.path.parent.mkdir()
        self.db = self.root / "state_5.sqlite"
        with closing(sqlite3.connect(self.db)) as cx:
            cx.executescript(
                """
            CREATE TABLE thread_spawn_edges(parent_thread_id,child_thread_id);
            CREATE TABLE threads(id,model,reasoning_effort,created_at,tokens_used,rollout_path,agent_path);
            """
            )
            for i, par, name, count in (
                (1, "p", "a", 24),
                (2, "p", "b", 24),
                (3, "q", "a", 40),
                (4, "q", "c", 20),
                (5, "p", "d", 0),
                (6, "p", "e", 99),
            ):
                cx.execute("INSERT INTO thread_spawn_edges VALUES(?,?)", (par, i))
                cx.execute(
                    "INSERT INTO threads VALUES(?,?,?,?,?,?,?)",
                    (i, "local", "max", 0, count, str(self.path), "/test/" + name),
                )
            cx.commit()
        self.path.write_text(
            "".join(
                json.dumps(
                    dict(
                        type="event_msg",
                        payload=dict(
                            type="token_count",
                            info=dict(
                                total_token_usage=dict(
                                    input_tokens=n,
                                    output_tokens=4,
                                    cached_input_tokens=5,
                                    total_tokens=n + 4,
                                )
                            ),
                        ),
                    )
                )
                + "\n"
                for n in (6, 20)
            )
        )

    def test_opt_in_exact_direct_child(self):
        old = self.db.read_bytes()
        r = measure(self.root, "p", ["a", "b"])
        self.assertEqual(r["total"], {"total_tokens": 48})
        z = measure(self.root, "p", ["a", "b"], True)
        self.assertEqual(
            z["total"],
            dict(
                input_tokens=40,
                cached_input_tokens=10,
                output_tokens=8,
                total_tokens=48,
                uncached_input_tokens=30,
            ),
        )
        self.assertEqual(old, self.db.read_bytes())
        self.assertNotIn(str(self.root), json.dumps(z))

    def test_missing_mismatched_or_invalid(self):
        for names in (["c"], ["d"], ["../a"], ["a", "a"], [], ["/test/a"]):
            with self.assertRaises(ValueError):
                measure(self.root, "p", names, True)
        mixed = measure(self.root, "p", ["a", "e"], True)
        self.assertEqual(mixed["total"], {"total_tokens": 123})
        self.assertTrue(mixed["members"][1]["breakdown_unavailable"])
        self.path.write_text(
            '{"type":"event_msg","payload":{"type":"token_count","total_token_usage":{"total_tokens":24}}}\n'
        )
        self.assertTrue(measure(self.root, "p", ["a"], True)["members"][0]["breakdown_unavailable"])
        self.path.unlink()
        self.path.symlink_to(self.db)
        self.assertTrue(measure(self.root, "p", ["a"], True)["members"][0]["breakdown_unavailable"])


if __name__ == "__main__":
    unittest.main()
