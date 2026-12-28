"""Load the versioned rulebook (rulebook/<country>/<year>.yaml) and report which
rules a calculation depends on, so a final close can refuse anything unverified."""
from datetime import date
from decimal import Decimal
from functools import lru_cache
from pathlib import Path

import yaml

from .money import d

RULEBOOK_DIR = Path(__file__).resolve().parent.parent / "rulebook"
STATUSES = ("verified", "observed", "unverified", "proposed", "pending", "stale")


@lru_cache(maxsize=None)
def load(year: int, country: str = "pl") -> dict:
    path = RULEBOOK_DIR / country / f"{year}.yaml"
    with path.open(encoding="utf-8") as fh:
        return yaml.safe_load(fh)


@lru_cache(maxsize=None)
def load_file(name: str, country: str = "pl") -> dict:
    with (RULEBOOK_DIR / country / name).open(encoding="utf-8") as fh:
        return yaml.safe_load(fh)


def entry_on(entries: list[dict], on: date) -> dict:
    """The entry effective on a given date from a list of {value, effective_from} records."""
    best = None
    for entry in entries:
        start = entry["effective_from"]
        if isinstance(start, str):
            start = date.fromisoformat(start)
        if start <= on and (best is None or start >= best[0]):
            best = (start, entry)
    if best is None:
        raise LookupError(f"no rulebook value effective on {on}")
    return best[1]


def value_on(entries: list[dict], on: date):
    return d(entry_on(entries, on)["value"])


def minimum_wage(on: date) -> Decimal:
    return value_on(load(on.year)["minimum_wage"], on)


def forecast_average_wage(on: date) -> Decimal:
    return value_on(load(on.year)["forecast_average_wage"], on)


def interest_rate(on: date) -> Decimal:
    """Annual late-payment interest rate in percent."""
    return value_on(load_file("interest_rates.yaml")["rates_percent"], on)


def standard_vat_rate(on: date) -> Decimal:
    """The basic VAT rate as a fraction (0.23)."""
    return d(load(on.year)["vat"]["standard_rate_percent"]) / 100


def close_rules(year: int, month: int) -> list[dict]:
    """Every rulebook group a monthly close of this period reads, with its status.
    The health contribution for next month reads next month's file: the close of
    December depends on the rules of the following year."""
    first = date(year, month, 1)
    nxt = date(year + (month == 12), month % 12 + 1, 1)
    rules = []

    def add(name, on, entry):
        rules.append({"rule": name, "year": on.year, "status": entry.get("status", "unverified"),
                      "source": entry.get("source", "")})

    book = load(year)
    add("pit.skala", first, book["pit"]["skala"])
    add("vat", first, book["vat"])
    add("zus", first, book["zus"])
    for name in ("wypadkowe", "fundusz_pracy"):          # rows with a period of their own; a row without a status has that of the group
        add(f"zus.social_rates_percent.{name}", first, book["zus"] | entry_on(book["zus"]["social_rates_percent"][name], first))
    add("minimum_wage", first, entry_on(book["minimum_wage"], first))
    for on in dict.fromkeys((first, nxt)):
        skala = load(on.year)["zus"]["health"]["skala"]
        add("zus.health.skala", on, skala)
        add("zus.health.skala.minimum_base", on, entry_on(skala["minimum_base"], on))
    return rules


def not_verified(rules: list[dict]) -> list[dict]:
    return [r for r in rules if r["status"] != "verified"]
