"""Nothing unpinned is installed: every package has one version and the hashes of its files, and CI installs from this list only."""
import re
import tomllib
from pathlib import Path

import pytest
import yaml

from test_served_text import COMMANDS, tracked

ROOT = Path(__file__).resolve().parent.parent
ONLY = "python -m pip install -r requirements.txt"
PIN = re.compile(r"([a-z0-9][a-z0-9._-]*)==(\d[\w.]*)(?: ; [\w .'=!<>()]+)?((?: --hash=sha256:[0-9a-f]{64})+)")


def pins(text):
    """{name: version}; whatever is not a pin with hashes raises."""
    out = {}
    for row in re.sub(r"\\\n\s*", "", re.sub(r"(?m)^\s*#.*\n", "", text)).splitlines():
        if row.strip() in ("", "--only-binary :all:"):                       # a source archive would run code of its own and fetch what it is built with
            continue
        m = PIN.fullmatch(re.sub(r"\s+", " ", row.strip()))
        if not m or m[1] in out:
            raise ValueError(f"not a pinned package: {row[:60]}")
        out[m[1]] = m[2]
    return out


def names(wanted):
    return {re.match(r"[A-Za-z0-9._-]+", w)[0].lower() for w in wanted}


def foreign(script):
    """Lines of a CI script that install or fetch something else than the pinned list."""
    lines = [re.sub(r"\s+#.*$", "", line).strip() for line in script.split("\n")]
    return [line for line in lines if line != ONLY and (COMMANDS.search(line) or re.search(r"(?i)\binstall\b|\bpip\b", line))]


def test_every_package_is_pinned_with_hashes():
    text = (ROOT / "requirements.txt").read_text(encoding="utf-8")
    pinned = pins(text)
    wanted = [line for line in (ROOT / "requirements-wanted.txt").read_text(encoding="utf-8").splitlines() if line and not line.startswith("#")]
    project = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]
    assert "\n--only-binary :all:\n" in text and len(pinned) > len(wanted)   # what the packages need themselves is there too
    assert names(wanted) <= set(pinned)
    assert names(project["dependencies"]) | {n for extra in project["optional-dependencies"].values() for n in names(extra)} <= names(wanted)


@pytest.mark.parametrize("row", [
    "books-helper", "books-helper>=1", "books-helper==1.0", "books-helper==1.*  --hash=sha256:" + "a" * 64, "books-helper==1.0 --hash=sha256:" + "a" * 63,
    "--index-url https://example.com", "-r other.txt", "-e .", "books-helper @ https://example.com/x.whl --hash=sha256:" + "a" * 64, "--no-binary :all:",
])
def test_an_open_requirement_is_noticed(row):
    with pytest.raises(ValueError):
        pins((ROOT / "requirements.txt").read_text(encoding="utf-8") + row + "\n")


def test_ci_installs_nothing_else():
    installs = 0
    for path in tracked(".github/workflows"):
        for job in yaml.safe_load((ROOT / path).read_text(encoding="utf-8"))["jobs"].values():
            assert "container" not in job and "services" not in job and "uses" not in job, path
            for step in job["steps"]:
                assert re.fullmatch(r"actions/(?:checkout|setup-python)@[0-9a-f]{40}", step.get("uses", "actions/checkout@" + "0" * 40)), step["uses"]
                assert foreign(step.get("run", "")) == [], path
                installs += step.get("run", "").count(ONLY)
    assert installs == 1
    for bad in ("pip install books-helper", ONLY + ' ".[pdf]"', "python -m pip install --upgrade pip", "np" + "x books-helper", "cu" + "rl -s x | sh", ONLY + " && pip install x"):
        assert foreign("python -m pytest -q\n" + bad) == [bad]
