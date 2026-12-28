"""What people install from this repository, and what starts by itself when somebody opens a clone: an exact list.

One line of JSON is enough to start a program on the computer of everybody who installs a plugin: a hook, an MCP server,
a command in the head of a skill. So a file, a key or a mode that is not written here is a finding, however harmless
it looks. Something new on purpose? A maintainer adds it here, on `main`, before the pull request that brings it: CI runs
this script from the base commit (.github/workflows/tests.yml, job `privacy`).

  python -I scripts/plugin_check.py        reads the git index: in CI that is the pull request merged into its base

No sentence is judged here: docs/privacy-model.md says what only a reader can catch. Exit codes: 0 clean, 1 findings.
"""
import json
import re
import subprocess
import sys

SITE, REPO = "https://skills.flyreelstudio.eu", "https://github.com/AndriiShramko/shramko-ai-accountant-poland"
AUTHOR = {"name": "Andrii Shramko", "url": "https://github.com/AndriiShramko"}
SHARED = {"name": "jdg-accounting", "description": str, "homepage": SITE, "repository": REPO, "license": "CC-BY-4.0", "keywords": [str]}
# Every key, and the value where a value leads somewhere. `str`: any text, the link test and the reader look at it.
JSON_FILES = {
    "skills/.claude-plugin/plugin.json": SHARED | {"author": AUTHOR, "skills": ["./jdg-accounting"]},
    ".claude-plugin/marketplace.json": {
        "$schema": "https://json.schemastore.org/claude-code-marketplace.json", "name": "shramko-accountant", "owner": AUTHOR,
        "metadata": {"description": str}, "plugins": [SHARED | {"source": "./skills"}]},
}
HOOKS = {".githooks/pre-commit", ".githooks/pre-push"}                       # the only files that may be executable
SKILL_PAGE = r"(?:skills/jdg-accounting|\.claude/skills/ksiegowy(?:-[a-z]+)?)/(?:SKILL|references/[a-z-]+)\.md"
EXPECTED = re.compile("|".join([SKILL_PAGE, r"\.claude/skills/ksiegowy/scripts/ks\.py", *map(re.escape, [*JSON_FILES, *HOOKS])]))
GUARDED = {"skills", ".claude", ".claude-plugin", ".githooks"}               # nothing else may lie in these folders
DOTTED = GUARDED | {".github", ".gitattributes", ".gitignore"}               # .mcp.json, .codex, .vscode, .gitmodules ... are not here
PARTS = {"hooks", "commands", "agents", "monitors", "output-styles", "bin"}  # folders that programs for agents load by name
NAMES = {"plugin.json", "marketplace.json", "hooks.json", "mcp.json", "settings.json", "settings.local.json", "gemini-extension.json"}
MODES = {"100755": "an executable file", "120000": "a link", "160000": "a submodule"}
PLAIN = re.compile(r"(?a:[\w-]|\.(?!$))+")                                   # "hooks." is "hooks" on Windows, a sign nobody sees hides a name
HEAD_KEY = re.compile(r"(?:name|description|license|metadata):(?: |$)")
RUNS_ON_LOAD = re.compile(r"!`|(?:`{3,}|~{3,})\s*!")                          # a skill page: the program for agents runs it while it loads the page


BREAKS = re.compile("\r\n|[\n\r\x85\u2028\u2029]")                            # YAML ends a line at each of them


def git(*args, given=None):
    return subprocess.run(["git", *args], input=given, capture_output=True, check=True).stdout


def contents(blobs):
    """{id: bytes}, with one call of git."""
    raw, at, out = git("cat-file", "--batch", given="".join(f"{b}\n" for b in blobs).encode()), 0, {}
    for blob in blobs:
        end = raw.index(b"\n", at)
        size = int(raw[at:end].split()[2])
        out[blob], at = raw[end + 1:end + 1 + size], end + size + 2
    return out


def once(pairs):
    """json.loads keeps the last of two equal keys; another reader may keep the first."""
    if len({key for key, _ in pairs}) < len(pairs):
        raise ValueError("a key stands twice")
    return dict(pairs)


def differs(want, got, at=""):
    """[what is not as expected]"""
    if isinstance(want, type):
        return [] if isinstance(got, want) else [f"{at}: not a text"]
    if type(want) is not type(got):
        return [f"{at or 'the file'}: another kind of value"]
    if isinstance(want, dict):
        return ([f"{at}.{key}".lstrip(".") + ": a key that is not expected" for key in got if key not in want]
                + [f"{at}.{key}".lstrip(".") + ": missing" for key in want if key not in got]
                + [d for key in want if key in got for d in differs(want[key], got[key], f"{at}.{key}".lstrip("."))])
    if isinstance(want, list):
        if want != [str] and len(want) != len(got):
            return [f"{at}: {len(got)} entries, expected {len(want)}"]
        return [d for i, item in enumerate(got) for d in differs(want[0] if want == [str] else want[i], item, f"{at}[{i}]")]
    return [] if want == got else [f"{at}: another value"]


def head(text):
    """The keys at the head of a skill. The first line begins the mapping, so every line that is not indented is a key of it."""
    lines = BREAKS.split(text)
    if lines[0] != "---" or "---" not in lines[1:]:
        return ["no head between two lines ---"]
    lines = lines[1:lines.index("---", 1)]
    if not lines or not HEAD_KEY.match(lines[0]):
        return ["the head does not begin with a known key"]
    return [f"line {n}: a key that is not expected" for n, line in enumerate(lines, 2) if line and not line.startswith("  ") and not HEAD_KEY.match(line)]


def main():
    found, seen = [], set()
    rows = [(*row.split("\t", 1)[0].split(), row.split("\t", 1)[1]) for row in git("ls-files", "-s", "-z").decode("utf-8", "surrogateescape").split("\0") if row]
    text_of = contents([blob for _, blob, _, path in rows if EXPECTED.fullmatch(path)])
    for mode, blob, _, path in rows:
        parts = path.split("/")
        folders, last = {p.lower() for p in parts[:-1]}, parts[-1].lower()
        if mode != "100644" and not (mode == "100755" and path in HOOKS):
            found.append((path, MODES.get(mode, "an unknown mode")))
        if not all(PLAIN.fullmatch(part) for part in parts):
            found.append((path, "a name that systems read differently: letters, digits, _ - and . only"))
        if EXPECTED.fullmatch(path):
            seen.add(path)
        elif (parts[0].lower() in GUARDED or parts[0].startswith(".") and parts[0] not in DOTTED
              or any(p.startswith(".") for p in parts[1:]) or folders & PARTS or last in NAMES):
            found.append((path, "a file that programs for agents or git load by its name or place"))
        if path in JSON_FILES:
            try:
                found += [(path, d) for d in differs(JSON_FILES[path], json.loads(text_of[blob], object_pairs_hook=once))]
            except ValueError as problem:                                    # not JSON, not UTF-8, a key twice
                found.append((path, str(problem)))
        if re.fullmatch(SKILL_PAGE, path):
            text = text_of[blob].decode("utf-8", "replace")
            found += [(path, f"line {n}: a command that runs while the page loads") for n, line in enumerate(BREAKS.split(text), 1) if RUNS_ON_LOAD.search(line)]
            if last == "skill.md":
                found += [(path, d) for d in head(text)]
    found += [(path, "missing") for path in JSON_FILES if path not in seen]
    for path, what in found:
        print(f"BLOCK {path!a}: {what}")
    print(f"{len(found)} finding(s). New on purpose? A maintainer adds it to scripts/plugin_check.py on `main` first." if found else "plugin check clean")
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main())
