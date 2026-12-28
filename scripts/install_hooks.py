"""Install the privacy hooks as copies inside the git folder, taken from origin/main.

Why copies: with `core.hooksPath .githooks` git runs what the checked-out branch holds. Whoever checks out the pull request
of a stranger would then run the stranger's hooks, on the computer that holds the books. A copy in the git folder does not
change with the branch; only this script changes it, and it reads origin/main whatever is checked out.

  python -I scripts/install_hooks.py      once after `git clone`, again after `git pull` on main or when the clone was moved

Run it on `main`: like every other file, the script itself is the one of the checked-out branch. It stops when it differs from
the one of origin/main. A hostile one would not say so; from any other branch the safe way is
  git show origin/main:scripts/install_hooks.py | python -I -
Exit codes: 0 installed, 1 nothing was installed (the reason is printed).
"""
import os
import subprocess
import sys
from pathlib import Path

os.environ["NoDefaultCurrentDirectoryInExePath"] = "1"      # Windows: a program `git.exe` in the root of a branch is not git

SOURCE = "refs/remotes/origin/main"
SELF = "scripts/install_hooks.py"
OWN = "privacy/privacy_scan.py"                      # the hooks look for the scanner here, next to themselves
FILES = {"scripts/privacy_scan.py": OWN, "scripts/privacy_allowlist.txt": "privacy/privacy_allowlist.txt",
         ".githooks/pre-commit": "pre-commit", ".githooks/pre-push": "pre-push"}


def git(*args):
    return subprocess.run(["git", *args], capture_output=True, check=True).stdout


def main():
    try:
        folder = Path(git("rev-parse", "--path-format=absolute", "--git-common-dir").decode("utf-8").strip()) / "hooks"
        published = git("show", f"{SOURCE}:{SELF}")
        contents = {place: git("show", f"{SOURCE}:{path}") for path, place in FILES.items()}
    except subprocess.CalledProcessError:
        print("Nothing installed: origin/main is not here or has no hooks. `git fetch origin main` brings it.")
        return 1
    piped = sys.argv[0] == "-"                       # `git show origin/main:... | python -I -`: it is that one
    if not piped and Path(__file__).read_bytes().replace(b"\r\n", b"\n") != published.replace(b"\r\n", b"\n"):
        print("Nothing installed: this script differs from the one of origin/main. Check out main, `git pull`, and run it there.")
        return 1
    hooks = [place for place in FILES.values() if "/" not in place]
    if any(OWN.encode() not in contents[hook] for hook in hooks):
        print("Nothing installed: the hooks of origin/main are of an older kind that runs from the work tree.")
        return 1
    foreign = [hook for hook in hooks if (folder / hook).exists() and OWN.encode() not in (folder / hook).read_bytes()]
    if foreign:
        print(f"Nothing installed: {folder} has a {' and a '.join(foreign)} of its own. Move it away first.")
        return 1
    for place, content in contents.items():
        path = folder / place
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content)
        if place in hooks:
            path.chmod(0o755)
    # Written out in full: the settings of the computer may name another folder, and a linked work tree has no .git folder.
    git("config", "--local", "core.hooksPath", folder.as_posix())
    print(f"Hooks of origin/main installed in {folder}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
