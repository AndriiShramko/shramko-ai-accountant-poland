"""Read-only view of the rulebook for skills and scripts: a law rule by id, the rules
of a period with their status, and what has gone stale.

  python -m shramko_ksiegowy.rules show vat.jpk.correction_14d
  python -m shramko_ksiegowy.rules period 2026-10
  python -m shramko_ksiegowy.rules stale
"""
import argparse
import json
import sys
from datetime import date

from .rulebook import close_rules, load_file, not_verified

MAX_AGE_DAYS = 365


def law() -> dict:
    return load_file("law.yaml")


def law_rules() -> list[dict]:
    """Every rule of law.yaml with the file defaults applied."""
    book = law()
    return [{**book["defaults"], **r} for r in book["rules"]]


def rule(rule_id: str) -> dict:
    for r in law_rules():
        if r["rule_id"] == rule_id:
            return r
    raise KeyError(f"no rule {rule_id!r} in rulebook/pl/law.yaml")


def stale(today: date, max_age_days: int = MAX_AGE_DAYS) -> list[str]:
    """Law rules last checked more than a year ago."""
    return [r["rule_id"] for r in law_rules() if (today - r["checked"]).days > max_age_days]


def _plain(value):
    return value.isoformat() if isinstance(value, date) else value


def main(argv=None):
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(description="Read the rulebook.")
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("show", help="one law rule with its quote and source")
    s.add_argument("rule_id")
    s = sub.add_parser("period", help="the rules a close of YYYY-MM reads, and those not verified")
    s.add_argument("period")
    sub.add_parser("stale", help="law rules checked more than a year ago")
    a = ap.parse_args(argv)
    if a.cmd == "show":
        print(json.dumps({k: _plain(v) for k, v in rule(a.rule_id).items()}, ensure_ascii=False, indent=1))
    elif a.cmd == "period":
        year, month = map(int, a.period.split("-"))
        rules = close_rules(year, month)
        print(json.dumps({"rules": rules, "not_verified": not_verified(rules)}, ensure_ascii=False, indent=1))
    else:
        print(json.dumps(stale(date.today()), ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
