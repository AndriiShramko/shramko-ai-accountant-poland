"""Load the versioned rulebook (rulebook/<country>/<year>.yaml)."""
from datetime import date
from functools import lru_cache
from pathlib import Path

import yaml

from .money import d

RULEBOOK_DIR = Path(__file__).resolve().parent.parent / "rulebook"


@lru_cache(maxsize=None)
def load(year: int, country: str = "pl") -> dict:
    path = RULEBOOK_DIR / country / f"{year}.yaml"
    with path.open(encoding="utf-8") as fh:
        return yaml.safe_load(fh)


def value_on(entries: list[dict], on: date):
    """Pick the entry effective on a given date from a list of
    {value, effective_from} records."""
    best = None
    for entry in entries:
        start = entry["effective_from"]
        if isinstance(start, str):
            start = date.fromisoformat(start)
        if start <= on and (best is None or start >= best[0]):
            best = (start, entry)
    if best is None:
        raise LookupError(f"no rulebook value effective on {on}")
    return d(best[1]["value"])


def minimum_wage(on: date) -> "Decimal":
    return value_on(load(on.year)["minimum_wage"], on)


def forecast_average_wage(on: date) -> "Decimal":
    return value_on(load(on.year)["forecast_average_wage"], on)
