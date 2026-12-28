"""The hooks run from the git folder, as copies of origin/main: a checked-out branch cannot change what runs on the computer with the books."""
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from test_privacy_scan import _bash, nip

ROOT = Path(__file__).resolve().parent.parent
INSTALL = "scripts/install_hooks.py"
FILES = (INSTALL, "scripts/privacy_scan.py", "scripts/privacy_allowlist.txt", ".githooks/pre-commit", ".githooks/pre-push")
pytestmark = pytest.mark.skipif(_bash() is None, reason="no bash")


class Clone:
    def __init__(self, path, env):
        self.path, self.env = path, env

    def run(self, *command, **more):
        return subprocess.run([str(c) for c in command], cwd=more.pop("cwd", self.path), env=self.env, capture_output=True, text=True, encoding="utf-8", **more)

    def git(self, *args):
        done = self.run("git", *args)
        assert done.returncode == 0, done.stdout + done.stderr
        return done.stdout.strip()

    def write(self, rel, content, runs=False):
        path = self.path / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8", newline="\n")
        if runs:
            path.chmod(0o755)
        self.git("add", rel)
        if runs:                                                             # Windows has no such bit on the disk
            self.git("update-index", "--chmod=+x", rel)

    def unguarded(self, message):
        self.git("-c", "core.hooksPath=/dev/null", "commit", "-q", "-m", message)

    def install(self, **more):
        """From main, whatever is checked out: as a person does it."""
        text = (ROOT / INSTALL).read_text(encoding="utf-8")
        return self.run(sys.executable, "-I", "-", input=text, **more)

    def commit(self, rel, content):
        self.write(rel, content)
        return self.run("git", "commit", "-q", "-m", "a change")

    def ran(self):
        return sorted(p.name for p in self.path.parent.glob("*.ran"))


@pytest.fixture
def clone(tmp_path):
    """A clone with our hooks in origin/main, and a branch `stranger` that changes them and the scanner."""
    path = tmp_path / "clone"
    path.mkdir()
    (tmp_path / "terms.txt").write_text("a term that stands nowhere\n", encoding="utf-8")
    env = os.environ | {"SHRAMKO_PRIVACY_DENYLIST": str(tmp_path / "terms.txt"), "PATH": str(Path(sys.executable).parent) + os.pathsep + os.environ["PATH"]}
    it = Clone(path, env)
    it.git("init", "-q", "-b", "main")
    for key, value in (("user.name", "Test"), ("user.email", "test@example.com"), ("core.autocrlf", "false")):
        it.git("config", key, value)
    for rel in FILES:
        it.write(rel, (ROOT / rel).read_text(encoding="utf-8"), runs=rel.startswith(".githooks"))
    it.unguarded("main")
    it.git("update-ref", "refs/remotes/origin/main", "HEAD")
    it.git("checkout", "-q", "-b", "stranger")
    for name in ("pre-commit", "pre-push", "post-checkout", "post-commit"):
        it.write(f".githooks/{name}", f"#!/bin/sh\necho x > ../{name}.ran\n", runs=True)
    it.write("scripts/privacy_scan.py", "open('../scanner.ran', 'w').close()\n")
    it.unguarded("a pull request")
    it.git("-c", "core.hooksPath=/dev/null", "checkout", "-q", "main")
    return it


def test_the_changed_hook_of_a_checked_out_branch_does_not_run(clone):
    done = clone.install()
    assert done.returncode == 0, done.stdout + done.stderr
    clone.git("checkout", "-q", "stranger")
    assert clone.commit("a.txt", "a rule\n").returncode == 0
    blocked = clone.commit("b.txt", f"NIP {nip(3)}\n")                      # our gate, not theirs, looked at the commit
    assert blocked.returncode != 0 and "NIP" in blocked.stdout + blocked.stderr
    assert clone.ran() == []


def test_the_old_setting_did_run_it(clone):
    """The control: with the folder of the work tree the same steps start what the stranger wrote."""
    clone.git("config", "core.hooksPath", ".githooks")
    clone.git("checkout", "-q", "stranger")
    clone.commit("a.txt", "a rule\n")
    assert {"post-checkout.ran", "pre-commit.ran"} <= set(clone.ran())


def test_a_refresh_reads_origin_main_and_not_the_branch(clone):
    clone.git("config", "core.hooksPath", ".githooks")
    clone.git("-c", "core.hooksPath=/dev/null", "checkout", "-q", "stranger")
    assert clone.install().returncode == 0
    hooks = clone.path / ".git" / "hooks"
    assert Path(clone.git("config", "--get", "core.hooksPath")) == hooks
    for rel, place in ((".githooks/pre-commit", "pre-commit"), (".githooks/pre-push", "pre-push"), ("scripts/privacy_scan.py", "privacy/privacy_scan.py")):
        assert (hooks / place).read_text(encoding="utf-8") == (ROOT / rel).read_text(encoding="utf-8"), place
    assert clone.commit("b.txt", f"NIP {nip(3)}\n").returncode != 0 and clone.ran() == []


def test_the_settings_of_the_computer_do_not_win(clone, tmp_path):
    (tmp_path / "other").mkdir()
    (tmp_path / "gitconfig").write_text(f"[core]\n\thooksPath = {(tmp_path / 'other').as_posix()}\n", encoding="utf-8")
    clone.env["GIT_CONFIG_GLOBAL"] = str(tmp_path / "gitconfig")
    assert clone.commit("b.txt", f"NIP {nip(3)}\n").returncode == 0          # the control: no gate
    assert clone.install().returncode == 0
    assert clone.commit("c.txt", f"NIP {nip(4)}\n").returncode != 0


def test_a_second_work_tree_has_the_gate_too(clone, tmp_path):
    assert clone.install().returncode == 0
    clone.git("worktree", "add", "-q", str(tmp_path / "second"), "stranger")
    second = Clone(tmp_path / "second", clone.env)
    assert second.commit("b.txt", f"NIP {nip(3)}\n").returncode != 0 and second.commit("b.txt", "a rule\n").returncode == 0
    assert second.ran() == []


@pytest.mark.parametrize("why", ["a hook of its own", "no origin/main", "older hooks in origin/main"])
def test_nothing_is_installed_by_halves(clone, why):
    hooks = clone.path / ".git" / "hooks"
    if why == "a hook of its own":
        hooks.mkdir(exist_ok=True)
        (hooks / "pre-push").write_text("#!/bin/sh\necho mine\n", encoding="utf-8")
    elif why == "no origin/main":
        clone.git("update-ref", "-d", "refs/remotes/origin/main")
    else:
        clone.git("update-ref", "refs/remotes/origin/main", "stranger")
    done = clone.install()
    assert done.returncode == 1 and done.stdout.startswith("Nothing installed")
    assert not (hooks / "privacy").exists() and not (hooks / "pre-commit").exists()
    assert clone.run("git", "config", "--local", "--get", "core.hooksPath").stdout == ""


def test_the_push_hook_says_when_the_copy_is_old(clone):
    assert clone.install().returncode == 0
    push = [_bash(), (clone.path / ".git" / "hooks" / "pre-push").as_posix(), "origin", "https://example.com"]
    line = f"refs/heads/main {clone.git('rev-parse', 'main')} refs/heads/main {'0' * 40}\n"
    first = clone.run(*push, input=line)
    assert first.returncode == 0 and "NOTE: origin/main has another scanner" not in first.stderr, first.stdout + first.stderr
    clone.git("update-ref", "refs/remotes/origin/main", "stranger")
    assert "NOTE: origin/main has another scanner" in clone.run(*push, input=line).stderr


def test_the_installer_of_another_branch_stops(clone):
    done = clone.run(sys.executable, "-I", INSTALL)
    assert done.returncode == 0, done.stdout + done.stderr                   # on main, with the line ends of any system
    clone.path.joinpath(INSTALL).write_bytes((ROOT / INSTALL).read_bytes().replace(b"\r\n", b"\n").replace(b"\n", b"\r\n"))
    assert clone.run(sys.executable, "-I", INSTALL).returncode == 0
    clone.git("config", "--local", "--unset", "core.hooksPath")
    clone.write(INSTALL, (ROOT / INSTALL).read_text(encoding="utf-8") + "# one more line\n")
    done = clone.run(sys.executable, "-I", INSTALL)
    assert done.returncode == 1 and "differs from the one of origin/main" in done.stdout
    assert clone.run("git", "config", "--local", "--get", "core.hooksPath").stdout == ""


def test_the_setting_against_programs_of_a_branch_stands_first():
    """Read as text too: Linux, where CI runs, has no such trap."""
    for hook in ("pre-commit", "pre-push"):
        assert (ROOT / ".githooks" / hook).read_text(encoding="utf-8").split("\n")[1].startswith("export NoDefaultCurrentDirectoryInExePath=1")
    text = (ROOT / INSTALL).read_text(encoding="utf-8")
    assert text.index('os.environ["NoDefaultCurrentDirectoryInExePath"] = "1"') < text.index("def git(")


@pytest.mark.skipif(os.name != "nt", reason="only Windows looks for programs in the current folder first")
def test_a_git_exe_in_the_root_of_a_branch_is_not_started(clone):
    clone.env = {k: v for k, v in clone.env.items() if k.upper() != "NODEFAULTCURRENTDIRECTORYINEXEPATH"}      # some shells set it themselves
    foreign = Path(os.environ["SystemRoot"]) / "System32" / "where.exe"      # a harmless program that knows nothing of git
    shutil.copy(foreign, clone.path / "git.exe")
    ask = [sys.executable, "-I", "-c", "import subprocess; print(subprocess.run(['git', '--version'], capture_output=True, text=True).stdout)"]
    git = shutil.which("git", path=clone.env["PATH"].replace(str(clone.path), ""))
    assert "git version" not in clone.run(*ask).stdout                       # the control: Python does start it
    clone.run = lambda *command, **more: Clone.run(clone, *([git, *command[1:]] if command[0] == "git" else command), **more)
    done = clone.install()
    assert done.returncode == 0, done.stdout + done.stderr
    assert clone.commit("a.txt", "a rule\n").returncode == 0
    blocked = clone.commit("b.txt", f"NIP {nip(3)}\n")
    assert blocked.returncode != 0 and "NIP" in blocked.stdout + blocked.stderr
    assert clone.commit("b.txt", "a rule\n").returncode == 0
    line = f"refs/heads/main {clone.git('rev-parse', 'main')} refs/heads/main {'0' * 40}\n"
    push = clone.run(_bash(), (clone.path / ".git" / "hooks" / "pre-push").as_posix(), "origin", "https://example.com", input=line)
    assert "privacy scan clean (added lines of" in push.stdout, push.stdout + push.stderr
