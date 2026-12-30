"""Public interface checks using synthetic data, with no live Codex session."""
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

REPO = Path(__file__).resolve().parents[1]
SKILL = REPO / "skills" / "cocoder"
SCRIPTS = SKILL / "scripts"
GRAPH = REPO / "examples" / "graph.json"


class DistributionTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory(prefix="example project ")
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.env = {
            "PATH": os.defpath, "HOME": str(self.root), "COCODER_PYTHON": sys.executable,
            "CODEX_HOME": str(self.root / "unused"),
        }

    def command(self, *cmd, check=True):
        return subprocess.run(cmd, cwd=self.root, env=self.env, text=True,
                              capture_output=True, check=check, timeout=30)

    def demo(self, *args):
        result = self.command(SCRIPTS / "plan", ".", "--only-graph", "--graph",
                              GRAPH, "--dispatch", *args)
        self.assertEqual(result.stderr, "")
        return json.loads(result.stdout)

    def test_example_and_dependencies(self):
        val = self.demo()
        self.assertEqual((val["mode"], val["indexed"], val["targets"]), ("team", 3, 3))
        self.assertEqual(val["work_lines"], {"serial": 3, "parallel": 2})
        steps = {f: s for w in val["writers"] for s in w["steps"] for f in s["write"]}
        ready = [steps[f"src/{name}.py"] for name in ("reader", "metrics")]
        summary = steps["src/summary.py"]
        self.assertEqual([s["phase"] for s in ready], [0, 0])
        self.assertEqual(summary["phase"], 1)
        self.assertEqual(set(summary["after"]), {s["id"] for s in ready})
        self.assertEqual(self.demo("--jobs", "1")["mode"], "solo")
        self.assertEqual(list(self.root.iterdir()), [])

    def test_focus_keeps_read_only_consumer(self):
        z = self.demo("--focus", "src/reader.py", "--focus", "src/metrics.py")
        self.assertEqual((z["indexed"], z["targets"]), (3, 2))
        self.assertEqual(len(z["writers"]), 2)
        for writer in z["writers"]:
            self.assertEqual(writer["consumers"], ["src/summary.py"])
            self.assertNotIn("src/summary.py", writer["steps"][0]["write"])

    def test_cli_scans_without_import_or_diagnostics(self):
        (self.root / "client.py").write_text("import api\nraise RuntimeError('never execute')\n")
        (self.root / "api.py").write_text("def update_pose(timestamp): pass\n")
        before = {p.name: p.read_bytes() for p in self.root.iterdir()}
        result = self.command(SCRIPTS / "plan", ".", "--dispatch", "--focus", "api.py")
        writer = json.loads(result.stdout)["writers"][0]
        self.assertEqual(writer["checks"], ["geometry", "state", "time"])
        self.assertEqual(writer["consumers"], ["client.py"])
        self.assertNotIn(str(self.root), result.stdout)
        self.assertEqual(before, {p.name: p.read_bytes() for p in self.root.iterdir()})

    def test_only_explicit_absolute_interpreter(self):
        self.env["COCODER_PYTHON"] = "python"
        result = self.command(SCRIPTS / "plan", ".", check=False)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("absolute", result.stderr)

    def test_refuse_existing_destination(self):
        sentinel = self.root / "SKILL.md"
        sentinel.write_text("preserve me")
        result = self.command(sys.executable, "-I", "-B", REPO / "install.py",
                              "--dest", self.root, check=False)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("already exists", result.stderr)
        self.assertEqual(sentinel.read_text(), "preserve me")
        self.assertEqual(list(self.root.iterdir()), [sentinel])

    def test_disabled_diagnostics_fail_closed(self):
        args = (sys.executable, "-I", "-B")
        result = self.command(*args, SCRIPTS / "mode.py")
        self.assertEqual(result.stdout.strip(), "unknown")
        result = self.command(*args, SCRIPTS / "usage.py", "task", check=False)
        self.assertNotEqual(result.returncode, 0)
        self.assertNotIn(str(self.root), result.stderr)
        self.assertEqual(list(self.root.iterdir()), [])

    def test_optional_mode_with_synthetic_app_server(self):
        client = self.root / "client"
        client.write_text(
            "#!/usr/bin/env python3\n"
            "import json, sys\n"
            "for line in sys.stdin:\n"
            "    req = json.loads(line)\n"
            "    if 'id' not in req: continue\n"
            "    result = {}\n"
            "    if req['method'] == 'thread/read':\n"
            "        args = req['params']\n"
            "        assert args['includeTurns'] is False\n"
            "        result = {'thread': {'id': args['threadId'], 'reasoningEffort': 'ultra'}}\n"
            "    print(json.dumps({'id': req['id'], 'result': result}), flush=True)\n"
        )
        client.chmod(0o700)
        self.env.update(CODEX_THREAD_ID="0" * 32, COCODER_CODEX_BIN=str(client))
        args = (sys.executable, "-I", "-B", SCRIPTS / "mode.py")
        self.assertEqual(self.command(*args).stdout.strip(), "ultra")
        self.env["COCODER_CODEX_BIN"] = "./client"
        self.assertEqual(self.command(*args).stdout.strip(), "unknown")

    def test_notices_in_standalone_skill(self):
        for name in ("LICENSE", "NOTICE"):
            self.assertEqual((REPO / name).read_bytes(), (SKILL / name).read_bytes())


if __name__ == "__main__":
    unittest.main()
