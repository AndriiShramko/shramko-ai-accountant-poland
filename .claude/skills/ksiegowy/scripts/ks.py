"""Run an engine module from any folder, so a skill works from the vault as well as from the repo.

  python ks.py ledger status
  python ks.py calendar_pl --days 30
  python ks.py crosscheck --help
  python ks.py test -m regression

The repository is found through this file (a junction in ~/.claude/skills resolves to it)
or through SHRAMKO_KSIEGOWY_REPO when the skills were copied elsewhere.
"""
import os
import runpy
import subprocess
import sys
from pathlib import Path


def repo_root() -> Path:
    env = os.environ.get("SHRAMKO_KSIEGOWY_REPO")
    for root in ([Path(env)] if env else []) + [Path(__file__).resolve().parents[4]]:
        if (root / "shramko_ksiegowy").is_dir():
            return root
    sys.exit("engine not found: set SHRAMKO_KSIEGOWY_REPO to the shramko-ai-accountant-poland folder")


def main():
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    root = repo_root()
    command, rest = sys.argv[1], sys.argv[2:]
    if command == "test":
        sys.exit(subprocess.run([sys.executable, "-X", "utf8", "-m", "pytest", "-q", *rest], cwd=root).returncode)
    sys.stdout.reconfigure(encoding="utf-8")
    sys.path.insert(0, str(root))
    module = f"shramko_ksiegowy.{command}"
    sys.argv = [module, *rest]
    runpy.run_module(module, run_name="__main__", alter_sys=True)


if __name__ == "__main__":
    main()
