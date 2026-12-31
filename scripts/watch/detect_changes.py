"""Regulation watcher — change detector (no language model, zero tokens).

Reads rulebook/pl/watch_sources.yaml, fetches the sources due today, reduces each
to a stable fingerprint (feed entry titles / JSON act titles / page text), and
compares with the previous run. New or changed items are written to
<ledger>/watch/changes-YYYY-MM-DD.json for /ksiegowy-przepisy to triage.
An item of watch_items.yaml whose `due` day has come is reported the same way, once.
A heartbeat file proves the detector ran (the /ksiegowy router raises a flag
when it is older than 36 hours).

Usage: python scripts/watch/detect_changes.py [--all] [--ledger PATH]
Schedule: Windows Task Scheduler daily in the early morning, "run as soon as possible after a missed start".
"""
import argparse
import hashlib
import html
import json
import os
import re
import sys
import urllib.request
import xml.etree.ElementTree as ET
from datetime import date, datetime, timezone
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
SOURCES = ROOT / "rulebook" / "pl" / "watch_sources.yaml"
ITEMS = ROOT / "rulebook" / "pl" / "watch_items.yaml"
UA = "ShramkoAIAccountant-watch/0.1 (+https://github.com/AndriiShramko)"


def ledger_home(arg):
    return Path(arg or os.environ.get("SHRAMKO_LEDGER_HOME") or Path.home() / "ShramkoLedger")


def due(freq, today, force):
    return force or freq == "daily" or (freq == "weekly" and today.weekday() == 0) or (freq == "monthly" and today.day == 1)


def resolve_url(url, today):
    """Sources by year carry {year} in the URL, so the detector follows the calendar."""
    return url.replace("{year}", str(today.year))


def urls_of(url, today):
    """In January also the list of the past year: an act published on 31 December comes after the last run of that year."""
    past = [url.replace("{year}", str(today.year - 1))] if "{year}" in url and today.month == 1 else []
    return [*past, resolve_url(url, today)]


def fetch(url):
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "*/*"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return r.read().decode("utf-8", errors="replace")


def squeeze(line):
    return re.sub(r"[\s\u200b]+", " ", line).strip()


def items_of(kind, body, start=None):
    """Return a list of human-readable items whose set defines the fingerprint. `start` cuts the menus of an HTML page:
    the ZUS page has 600 lines of them, more than the 400 kept here, so its table was never read."""
    if kind == "json":
        data = json.loads(body)
        rows = data.get("items", data) if isinstance(data, dict) else data
        out = []
        for row in rows if isinstance(rows, list) else []:
            if isinstance(row, dict):
                out.append(" | ".join(str(row.get(k, "")) for k in ("ELI", "address", "number", "title", "announcementDate", "entryIntoForce")))
        return out
    if kind in ("rss", "atom"):
        root = ET.fromstring(body)
        titles = []
        for el in root.iter():
            tag = el.tag.rsplit("}", 1)[-1]
            if tag in ("item", "entry"):
                t = next((c.text for c in el if c.tag.rsplit("}", 1)[-1] == "title"), "")
                u = next((c.text or c.get("href", "") for c in el if c.tag.rsplit("}", 1)[-1] in ("link", "id")), "")
                titles.append(f"{(t or '').strip()} | {(u or '').strip()}")
        return titles
    if start:
        if start not in body:
            raise ValueError(f"the page has no {start}")
        body = body[body.index(start) + len(start):].partition(">")[2]
    text = re.sub(r"(?is)<(script|style|nav|footer|header)\b.*?</\1>", " ", body)
    text = html.unescape(re.sub(r"<[^>]+>", " ", text))
    lines = [squeeze(ln) for ln in text.splitlines()]
    return [ln for ln in lines if len(ln) > 30 or start and re.search(r"\d,\d\d", ln)][:400]


def due_items(today, told):
    """(id/day, item) of the watched items whose day has come and that were neither checked since nor reported."""
    for item in yaml.safe_load(ITEMS.read_text(encoding="utf-8"))["items"]:
        for day in item.get("due", []):
            if item["checked"] < day <= today and f"{item['id']}/{day}" not in told:
                yield f"{item['id']}/{day}", item


def main(argv=None):
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser()
    ap.add_argument("--all", action="store_true", help="check every source regardless of frequency")
    ap.add_argument("--ledger")
    a = ap.parse_args(argv)
    home = ledger_home(a.ledger) / "watch"
    home.mkdir(parents=True, exist_ok=True)
    state_path = home / "state.json"
    state = json.loads(state_path.read_text(encoding="utf-8")) if state_path.exists() else {}
    today = date.today()
    changes, errors = [], []
    for src in yaml.safe_load(SOURCES.read_text(encoding="utf-8"))["sources"]:
        if not due(src["frequency"], today, a.all):
            continue
        try:
            url = resolve_url(src["url"], today)
            items = [i for u in urls_of(src["url"], today) for i in items_of(src["kind"], fetch(u), src.get("start"))]
        except Exception as e:                                    # network, parse — record, never crash the run
            errors.append({"id": src["id"], "error": f"{type(e).__name__}: {e}"[:300]})
            continue
        kw = [k.lower() for k in src.get("keywords", [])]
        relevant = [i for i in items if not kw or any(k in i.lower() for k in kw)]
        kept = state.get(src["id"], {}).get("items", [])
        prev = {*kept, *(squeeze(i) for i in kept)}               # a state of an older version kept the lines of a page with zero-width spaces
        new = [i for i in relevant if i not in prev]
        digest = hashlib.sha256("\n".join(sorted(relevant)).encode()).hexdigest()
        first_run = src["id"] not in state
        if new and not first_run:
            changes.append({"id": src["id"], "url": url, "signal": src["signal"], "new_items": new[:50]})
        state[src["id"]] = {"items": sorted(relevant)[-1000:], "sha256": digest, "checked": today.isoformat()}
    told = state.get("watch-items", {}).get("items", [])
    for key, item in list(due_items(today, told)):
        changes.append({"id": "watch-items", "url": item.get("check", ""), "signal": item["what"], "new_items": [f"{key}: the check is due"]})
        told = [*told, key]
    state["watch-items"] = {"items": told, "checked": today.isoformat()}
    state_path.write_text(json.dumps(state, ensure_ascii=False, indent=1), encoding="utf-8")
    if changes or errors:
        (home / f"changes-{today.isoformat()}.json").write_text(
            json.dumps({"date": today.isoformat(), "changes": changes, "errors": errors}, ensure_ascii=False, indent=1),
            encoding="utf-8")
    (home / "heartbeat.json").write_text(json.dumps({"last_run": datetime.now(timezone.utc).isoformat(),
                                                     "changes": len(changes), "errors": len(errors)}), encoding="utf-8")
    print(f"watch: {len(changes)} source(s) changed, {len(errors)} error(s)")
    for c in changes:
        print(f"- {c['id']}: {len(c['new_items'])} new item(s)")
    for e in errors:
        print(f"! {e['id']}: {e['error']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
