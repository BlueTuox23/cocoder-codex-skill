"""Opt-in, read-only counters for nominated direct children of this Codex thread."""
import argparse
from contextlib import closing
import json
import os
from pathlib import Path
import re
import sqlite3

COUNTERS = ("input_tokens", "cached_input_tokens", "output_tokens", "total_tokens")
USAGE = re.compile(rb'"total_token_usage"\s*:\s*(\{[^{}]{1,1024}\})')
EVENT = re.compile(rb'"type"\s*:\s*"event_msg"')
TOKEN = re.compile(rb'"type"\s*:\s*"token_count"')


def breakdown(path, home, total):
    """Read cumulative usage events only. Never add multiple cumulative snapshots."""
    path = Path(path)
    if (
        not path.is_absolute()
        or not path.is_file()
        or path.resolve() != path
        or path.suffix != ".jsonl"
        or not path.is_relative_to(home / "sessions")
    ):
        return None
    last = None
    with path.open("rb") as stream:
        for line in stream:
            if not (EVENT.search(line[:192]) and TOKEN.search(line[:256])):
                continue
            match = USAGE.search(line)
            if not match:
                continue
            data = json.loads(match[1])
            if not all(type(data.get(k)) is int and data[k] >= 0 for k in COUNTERS):
                continue
            if data["input_tokens"] + data["output_tokens"] != data["total_tokens"]:
                continue
            if data["cached_input_tokens"] > data["input_tokens"]:
                continue
            last = {k: data[k] for k in COUNTERS}
    if last is None or last["total_tokens"] != total:
        return None
    last["uncached_input_tokens"] = last["input_tokens"] - last["cached_input_tokens"]
    return last


def measure(home, parent, names, details=False):
    if not parent or not names or len(set(names)) != len(names):
        raise ValueError("Need a Codex thread and distinct child names")
    if any(not re.fullmatch(r"[a-z0-9_]+", n) for n in names):
        raise ValueError("Use local child task names, without path prefixes")
    db = home / "state_5.sqlite"
    if not db.is_file() or db.resolve() != db:
        raise ValueError("This installation has no supported local counter database")
    records = []
    with closing(sqlite3.connect(db.as_uri() + "?mode=ro", uri=True, timeout=1)) as conn:
        conn.execute("pragma query_only=on")
        for name in names:
            # Require exact last path component AND a direct edge from this thread.
            rows = conn.execute(
                """
                SELECT t.tokens_used,t.rollout_path
                FROM thread_spawn_edges e JOIN threads t ON e.child_thread_id=t.id
                WHERE e.parent_thread_id=? AND substr(t.agent_path,-length(?))=?""",
                (parent, "/" + name, "/" + name),
            ).fetchall()
            if len(rows) != 1:
                raise ValueError(f"{name}: missing or ambiguous child, no reliable total")
            total, path = rows[0]
            if not isinstance(total, int) or total <= 0:
                raise ValueError(f"{name}: token counters unavailable")
            rec = dict(member=name, total_tokens=total)
            if details:
                try:
                    detail = breakdown(path, home, total) if path else None
                except (OSError, ValueError, TypeError):
                    detail = None
                if detail:
                    rec.update(detail)
                else:
                    rec["breakdown_unavailable"] = True
            records.append(rec)
    keys = [k for k in (*COUNTERS, "uncached_input_tokens") if all(k in r for r in records)]
    return dict(
        scope="direct children, cumulative, excludes coordinator",
        members=records,
        total={k: sum(r[k] for r in records) for k in keys},
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("members", nargs="+")
    parser.add_argument(
        "--details",
        action="store_true",
        help="Match numeric token_count counters to the database in child usage logs",
    )
    args = parser.parse_args()
    try:
        home = Path(os.environ.get("CODEX_HOME") or Path.home() / ".codex").resolve()
        print(
            json.dumps(
                measure(home, os.environ.get("CODEX_THREAD_ID"), args.members, args.details),
                ensure_ascii=False,
                indent=2,
            )
        )
    except ValueError as e:
        parser.error(str(e))
    except (OSError, sqlite3.Error):
        parser.error("Local counters unavailable or incompatible")
