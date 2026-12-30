"""Return only the current root thread's configured effort. No history or saved prompts."""
import json
import os
from pathlib import Path
import signal
import subprocess
import uuid


def query(binary, thread_id):
    with subprocess.Popen([binary, "app-server", "--stdio"], cwd=Path.home(),
                          stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                          stderr=subprocess.DEVNULL, text=True) as proc:
        def send(method, params, rid=None):
            msg = dict(method=method, params=params)
            if rid is not None:
                msg["id"] = rid
            proc.stdin.write(json.dumps(msg) + "\n")
            proc.stdin.flush()
            if rid is None:
                return
            for line in proc.stdout:
                reply = json.loads(line)
                if reply.get("id") == rid:
                    return reply["result"]
            raise EOFError

        try:
            send("initialize", {"clientInfo": {"name": "cocoder_mode", "version": "1.0"}}, 1)
            send("initialized", {})
            result = send("thread/read", {"threadId": thread_id, "includeTurns": False}, 2)
            meta = result["thread"]
            if meta["id"] != thread_id:
                return "unknown"
            if meta.get("parentThreadId") or meta.get("agentRole"):
                return "child"
            effort = meta.get("reasoningEffort")
            return effort if effort in ("low", "medium", "high", "xhigh", "max", "ultra", "persistent") else "unknown"
        finally:
            proc.stdin.close()
            try:
                proc.wait(timeout=0.45)
            except subprocess.TimeoutExpired:
                proc.kill()


def timeout(*_):
    raise TimeoutError


def current():
    tid = os.getenv("CODEX_THREAD_ID", "")
    # Never guess a client binary from the repository or search PATH.
    binary = os.getenv("COCODER_CODEX_BIN", "")
    if not tid or not Path(binary).is_absolute():
        return "unknown"
    try:
        uuid.UUID(tid)
        signal.signal(signal.SIGALRM, timeout)
        signal.alarm(5)
        return query(binary, tid)
    except (OSError, ValueError, KeyError, TypeError, AttributeError, EOFError, subprocess.SubprocessError):
        return "unknown"
    finally:
        signal.alarm(0)


if __name__ == "__main__":
    print(current())
