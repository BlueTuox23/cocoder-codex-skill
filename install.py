"""Install a fresh, self-contained copy of the skill without editing Codex settings."""
import argparse
from pathlib import Path
import subprocess
import sys
import venv

SOURCE = Path(__file__).resolve().parent / "skills" / "cocoder"
FILES = (
    "LICENSE", "NOTICE", "SKILL.md", "requirements.txt", "agents/openai.yaml",
    "references/review.md", "references/usage.md", "scripts/plan",
    "scripts/dispatch.py", "scripts/inventory.py", "scripts/partition.py",
    "scripts/plan.py", "scripts/mode.py", "scripts/usage.py",
)


def install(target: Path) -> None:
    # Claim a new directory before writing. This also rejects dangling symlinks.
    target.mkdir(mode=0o700, parents=True, exist_ok=False)
    for name in FILES:
        if name == "SKILL.md":
            continue
        out = target / name
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_bytes((SOURCE / name).read_bytes())
    (target / "scripts" / "plan").chmod(0o755)
    env = target / ".venv"
    venv.create(env, with_pip=True)
    python = env / "bin" / "python"
    subprocess.run([
        str(python), "-I", "-B", "-m", "pip", "--disable-pip-version-check",
        "install", "--only-binary=:all:", "--require-hashes", "--no-deps",
        "-r", str(target / "requirements.txt"),
    ], check=True)
    subprocess.run([
        str(python), "-I", "-B", "-c",
        "from importlib.metadata import version\n"
        "from infomap import Infomap\n"
        "if version('infomap') != '2.16.1': raise SystemExit('Unexpected Infomap version')",
    ], check=True)
    # Publish the entry point last so incomplete installs are not discoverable.
    (target / "SKILL.md").write_bytes((SOURCE / "SKILL.md").read_bytes())


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dest", type=Path, default=Path.home() / ".agents" / "skills" / "cocoder",
                        help="a new skill directory, defaults to ~/.agents/skills/cocoder")
    args = parser.parse_args()
    if sys.version_info < (3, 11) or sys.platform not in ("linux", "darwin"):
        parser.error("Use CPython 3.11+ with venv on Linux or macOS")
    target = args.dest.expanduser().absolute()
    try:
        install(target)
    except FileExistsError:
        parser.error("Destination already exists. Choose a fresh --dest to preserve existing files.")
    except (OSError, subprocess.CalledProcessError) as exc:
        parser.error(f"Setup failed. Inspect the incomplete directory before retrying. {exc}")
    print(f"Installed {target}. Start a new Codex session to load the skill.")


if __name__ == "__main__":
    main()
