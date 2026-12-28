"""tests/conftest.py keeps git from leaving a process behind in every repository of the tests. The setting is read before anything
that would start a watcher, so these tests start none even when conftest.py is lost."""
import os
import subprocess
import sys
from pathlib import Path

import pytest

from test_privacy_scan import _bash, ps

ASK = ["git", "config", "--get", "core.fsmonitor"]


def git(where, *args):
    return subprocess.run(["git", *args], cwd=where, capture_output=True, text=True, encoding="utf-8", check=True).stdout.strip()


@pytest.fixture
def repo(tmp_path):
    path = tmp_path / "repo"
    path.mkdir()
    git(path, "init", "-q", "-b", "main")
    assert git(path, *ASK[1:]) == "false"
    for key, value in (("user.name", "Test"), ("user.email", "test@example.com"), ("core.hooksPath", "hooks")):
        git(path, "config", key, value)
    return path


def test_a_fresh_repository_has_no_watcher(repo):
    (repo / "a.txt").write_text("x\n", encoding="utf-8")
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", "start")
    assert git(repo, "status", "--short") == ""
    state = subprocess.run(["git", "fsmonitor--daemon", "status"], cwd=repo, capture_output=True, text=True, encoding="utf-8")
    assert state.returncode and "is watching" not in state.stdout + state.stderr


def test_what_the_tests_start_inherits_it(repo, monkeypatch):
    monkeypatch.setattr(ps, "ROOT", repo)
    assert ps.git(*ASK[1:]).decode().strip() == "false"                      # the scanner
    child = f"import subprocess; print(subprocess.run({ASK!r}, capture_output=True, text=True).stdout.strip())"
    assert subprocess.run([sys.executable, "-I", "-c", child], cwd=repo, capture_output=True, text=True).stdout.strip() == "false"
    if _bash():
        assert subprocess.run([_bash(), "-c", " ".join(ASK)], cwd=repo, capture_output=True, text=True).stdout.strip() == "false"
    hook = repo / "hooks" / "pre-commit"                                     # git runs it, as it runs .githooks/
    hook.parent.mkdir()
    hook.write_text("#!/bin/sh\n" + " ".join(ASK) + " > seen.txt\n", encoding="utf-8", newline="\n")
    hook.chmod(0o755)
    git(repo, "commit", "-q", "--allow-empty", "-m", "start")
    assert (repo / "seen.txt").read_text(encoding="utf-8").strip() == "false"


def test_settings_that_were_there_already_stay():
    source = (Path(__file__).parent / "conftest.py").read_text(encoding="utf-8")
    code = source + "\nimport subprocess\nprint(subprocess.run(['git', 'config', '--get', 'user.name'], capture_output=True, text=True).stdout.strip(), os.environ['GIT_CONFIG_COUNT'])\n"
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_CONFIG_")} | {"GIT_CONFIG_COUNT": "1", "GIT_CONFIG_KEY_0": "user.name", "GIT_CONFIG_VALUE_0": "Somebody"}
    done = subprocess.run([sys.executable, "-I", "-c", code], env=env, capture_output=True, text=True, encoding="utf-8")
    assert done.stdout.split() == ["Somebody", "2"], done.stderr
