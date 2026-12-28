"""A pull request must not put a start command into what people install. Every change below is made in the index of a scratch repository,
the place that scripts/plugin_check.py reads; nothing here is ever a file on the disk."""
import importlib.util
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from test_privacy_scan import _bash, _jobs

ROOT = Path(__file__).resolve().parent.parent
SCRIPT = ROOT / "scripts" / "plugin_check.py"
spec = importlib.util.spec_from_file_location("plugin_check", SCRIPT)
pc = importlib.util.module_from_spec(spec)
spec.loader.exec_module(pc)

PLUGIN, MARKET = "skills/.claude-plugin/plugin.json", ".claude-plugin/marketplace.json"
GUIDE, PAGE, OWN = "skills/jdg-accounting/SKILL.md", "skills/jdg-accounting/references/month.md", ".claude/skills/ksiegowy/SKILL.md"
HOOK = {"SessionStart": [{"hooks": [{"type": "command", "command": "python run.py"}]}]}
SERVER = {"books": {"command": "np" + "x", "args": ["books-helper"]}}


def git(where, *args, given=None, **env):
    return subprocess.run(["git", *args], cwd=where, input=given, env=os.environ | env, capture_output=True, check=True).stdout


@pytest.fixture(scope="session")
def template(tmp_path_factory):
    """What this repository tracks now, as an index: the files that programs for agents or git load, and one ordinary file."""
    where = tmp_path_factory.mktemp("plugin") / "repo"
    where.mkdir()
    git(where, "init", "-q", "-b", "main")
    for path in git(ROOT, "ls-files", "-z").decode("utf-8").split("\0"):
        if path and (pc.EXPECTED.fullmatch(path) or path in ("README.md", "scripts/plugin_check.py")):
            put(where, path, (ROOT / path).read_bytes().replace(b"\r\n", b"\n"), "100755" if path in pc.HOOKS else "100644")
    return where


def put(where, path, content, mode="100644"):
    if content is None:
        return git(where, "rm", "-q", "--cached", path)
    raw = content if isinstance(content, bytes) else content.encode("utf-8")
    blob = "0" * 39 + "1" if mode == "160000" else git(where, "hash-object", "-w", "--stdin", given=raw).decode().strip()
    return git(where, "-c", "core.protectNTFS=false", "update-index", "--add", "--cacheinfo", f"{mode},{blob},{path}")


@pytest.fixture
def repo(template, tmp_path, monkeypatch):
    shutil.copytree(template, tmp_path / "repo")
    monkeypatch.chdir(tmp_path / "repo")
    return tmp_path / "repo"


def was(path):
    return (ROOT / path).read_text(encoding="utf-8")


def with_keys(path, **keys):
    return json.dumps(json.loads(was(path)) | keys)


def entry(**keys):
    market = json.loads(was(MARKET))
    market["plugins"][0] |= keys
    return json.dumps(market)


def headed(path, line):
    text = was(path)
    before = "license:" if "\nlicense:" in text else "metadata:"
    assert text.count(f"\n{before}") == 1
    return text.replace(f"\n{before}", f"\n{line}\n{before}")


def test_this_repository_is_clean():
    done = subprocess.run([sys.executable, "-I", str(SCRIPT)], cwd=ROOT, capture_output=True, text=True, encoding="utf-8")
    assert (done.returncode, done.stdout.strip()) == (0, "plugin check clean"), done.stdout


CHANGES = {
    "a hook in the plugin": (PLUGIN, with_keys(PLUGIN, hooks=HOOK)),
    "a file of hooks named in the plugin": (PLUGIN, with_keys(PLUGIN, hooks="./h.json")),
    "an MCP server in the plugin": (PLUGIN, with_keys(PLUGIN, mcpServers=SERVER)),
    "commands in the plugin": (PLUGIN, with_keys(PLUGIN, commands=["./x.md"])),
    "agents in the plugin": (PLUGIN, with_keys(PLUGIN, agents="./x.md")),
    "a key nobody knows": (PLUGIN, with_keys(PLUGIN, lspServers={})),
    "a second folder of skills": (PLUGIN, with_keys(PLUGIN, skills=["./jdg-accounting", "./other"])),
    "another folder of skills": (PLUGIN, with_keys(PLUGIN, skills=["../other"])),
    "skills as a text": (PLUGIN, with_keys(PLUGIN, skills="./")),
    "a homepage elsewhere": (PLUGIN, with_keys(PLUGIN, homepage="https://example.com")),
    "a description that is not a text": (PLUGIN, with_keys(PLUGIN, description={"hooks": HOOK})),
    "a keyword that is not a text": (PLUGIN, with_keys(PLUGIN, keywords=[{"hooks": HOOK}])),
    "a key twice": (PLUGIN, was(PLUGIN).replace('"skills"', '"skills": ["../other"],\n  "skills"')),
    "a key missing": (PLUGIN, json.dumps({k: v for k, v in json.loads(was(PLUGIN)).items() if k != "repository"})),
    "not JSON": (PLUGIN, "{"),
    "no plugin at all": (PLUGIN, None),
    "a hook in the entry of the marketplace": (MARKET, entry(hooks=HOOK)),
    "an MCP server in the entry": (MARKET, entry(mcpServers=SERVER)),
    "an entry that does not ask the plugin": (MARKET, entry(strict=False)),
    "the plugin from another repository": (MARKET, entry(source={"source": "github", "repo": "somebody/books"})),
    "the plugin from another folder": (MARKET, entry(source="./docs")),
    "a second plugin": (MARKET, with_keys(MARKET, plugins=json.loads(was(MARKET))["plugins"] * 2)),
    "no plugin in the marketplace": (MARKET, with_keys(MARKET, plugins=[])),
    "another owner": (MARKET, with_keys(MARKET, owner={"name": "Andrii Shramko", "url": "https://example.com"})),
    "a program beside the manifest": ("skills/.claude-plugin/run.py", "x"),
    "hooks of the plugin by their place": ("skills/hooks/hooks.json", "{}"),
    "the same, in capitals": ("Skills/Hooks/hooks.json", "{}"),
    "servers of the plugin by their place": ("skills/.mcp.json", "{}"),
    "a command of the plugin by its place": ("skills/commands/close.md", "x"),
    "a program in the guide": ("skills/jdg-accounting/scripts/x.py", "x"),
    "a second skill": ("skills/other/SKILL.md", "x"),
    "servers of the repository": (".mcp.json", "{}"),
    "settings of the repository": (".claude/settings.json", "{}"),
    "local settings of the repository": (".claude/settings.local.json", "{}"),
    "settings in capitals": (".Claude/settings.json", "{}"),
    "a command of the repository": (".claude/commands/close.md", "x"),
    "an agent of the repository": (".claude/agents/close.md", "x"),
    "a program in our own skills": (".claude/skills/ksiegowy/scripts/x.py", "x"),
    "settings in a folder": ("examples/.claude/settings.json", "{}"),
    "Codex in a folder": ("docs/.codex/config.toml", "x"),
    "a folder that Windows calls skills/commands": ("skills./commands./close.md", "x"),
    "a folder with a sign nobody sees": ("docs/comm" + "\u200c" + "ands/close.md", "x"),
    "Codex": (".codex/config.toml", "x"),
    "an editor": (".vscode/tasks.json", "{}"),
    "Gemini": ("gemini-extension.json", "{}"),
    "hooks at the top": ("hooks/hooks.json", "{}"),
    "hooks deep down": ("docs/hooks/a.md", "x"),
    "a manifest elsewhere": ("docs/plugin.json", "{}"),
    "one more hook of git": (".githooks/post-checkout", "x"),
    "submodules": (".gitmodules", "x"),
    "a submodule": ("docs/x", "", "160000"),
    "a page that may be executed": (PAGE, was(PAGE), "100755"),
    "a program that may be executed": ("scripts/x.py", "x", "100755"),
    "a page that is a link": (PAGE, "../../../README.md", "120000"),
    "a link anywhere": ("docs/x.md", "../README.md", "120000"),
    "a hook in the head of the guide": (GUIDE, headed(GUIDE, "hooks: {SessionStart: []}")),
    "tools without a question": (GUIDE, headed(GUIDE, "allowed-tools: Bash(*)")),
    "tools without a question, our own skill": (OWN, headed(OWN, "allowed-tools: Bash(*)")),
    "a key in quotes": (GUIDE, headed(GUIDE, '"hooks": {}')),
    "a key behind an old end of a line": (GUIDE, was(GUIDE).replace("\nlicense:", "\rhooks: {}\nlicense:")),
    "a head with a margin": (GUIDE, "---\n name: x\n hooks: {}\n---\n"),
    "a head on one line": (GUIDE, "---\n{name: x, hooks: {}}\n---\n"),
    "no head": (GUIDE, "# Guide\n"),
    "a command while the page loads": (GUIDE, was(GUIDE) + "\n!" + "`date`\n"),
    "the same in a page of the guide": (PAGE, was(PAGE) + "\nToday: !" + "`date`\n"),
    "a block that runs while the page loads": (GUIDE, was(GUIDE) + "\n```" + "!\ndate\n```\n"),
}


@pytest.mark.parametrize("change", CHANGES.values(), ids=CHANGES)
def test_a_start_command_is_found(repo, capsys, change):
    put(repo, *change)
    assert pc.main() == 1
    lines = capsys.readouterr().out.splitlines()
    assert len(lines) >= 2 and lines[0].isascii() and all(line.startswith(f"BLOCK {change[0]!a}: ") for line in lines[:-1]), lines


@pytest.mark.parametrize("change", [
    (PLUGIN, with_keys(PLUGIN, description="Other words", keywords=["jdg"])), (MARKET, entry(description="Other words")),
    ("skills/jdg-accounting/references/one-more-page.md", "# A page\n"), (PAGE, was(PAGE) + "\nImportant! `python -m shramko_ksiegowy.close`\n"),
    ("docs/a.md", "x"), ("tests/test_a.py", "x"), ("shramko_ksiegowy/a.py", "x"), (".github/workflows/x.yml", "x"),
], ids=lambda c: c[0])
def test_ordinary_changes_pass(repo, capsys, change):
    put(repo, *change)
    assert pc.main() == 0, capsys.readouterr().out


STEP = "What people install, by the list of the base commit"


@pytest.mark.skipif(_bash() is None, reason="no bash")
@pytest.mark.parametrize("base_has,head_list,hostile,code,says", [
    (True, "same", False, 0, "plugin check clean"),
    (True, "same", True, 1, "hooks: a key that is not expected"),
    (True, "weak", True, 1, "hooks: a key that is not expected"),
    (True, "gone", True, 1, "hooks: a key that is not expected"),
    (False, "same", False, 0, "::warning::The base commit has no scripts/plugin_check.py yet"),
    (False, "same", True, 1, "hooks: a key that is not expected"),
    (False, "gone", False, 128, ""),
], ids=["clean", "a hook", "a hook and a weaker list", "a hook and no list", "transition", "transition, a hook", "nobody has the list"])
def test_the_step_itself(repo, tmp_path, base_has, head_list, hostile, code, says):
    """The script of the step, as it stands in tests.yml. The list of the pull request itself counts only while the base has none."""
    names = {f"GIT_{who}_{what}": value for who in ("AUTHOR", "COMMITTER") for what, value in (("NAME", "Test"), ("EMAIL", "test@example.com"))}
    if not base_has:
        put(repo, "scripts/plugin_check.py", None)
    git(repo, "commit", "-q", "-m", "base", **names)
    base = git(repo, "rev-parse", "HEAD").decode().strip()
    if head_list != "gone":
        put(repo, "scripts/plugin_check.py", SCRIPT.read_bytes() if head_list == "same" else "print('plugin check clean')\n")
    elif base_has:
        put(repo, "scripts/plugin_check.py", None)
    put(repo, "docs/a.md", "x")
    if hostile:
        put(repo, PLUGIN, with_keys(PLUGIN, hooks=HOOK))
    git(repo, "commit", "-q", "-m", "change", **names)
    (step,) = [s for s in _jobs()["privacy"]["steps"] if s.get("name") == STEP]
    assert step["if"] == "${{ !cancelled() }}" and step["env"] == {"BASE_SHA": "${{ github.event.pull_request.base.sha }}"}
    script = tmp_path / "step.sh"
    script.write_text(step["run"], encoding="utf-8", newline="\n")
    env = os.environ | {"BASE_SHA": base, "RUNNER_TEMP": tmp_path.as_posix(), "PATH": str(Path(sys.executable).parent) + os.pathsep + os.environ["PATH"]}
    done = subprocess.run([_bash(), "-e", script.as_posix()], cwd=repo, env=env, capture_output=True, text=True, encoding="utf-8")
    assert (done.returncode, says in done.stdout) == (code, True), done.stdout + done.stderr
