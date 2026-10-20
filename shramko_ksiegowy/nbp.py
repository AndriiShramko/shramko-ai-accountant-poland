"""NBP average exchange rates (table A) for tax conversions.

PIT art. 11a ust. 1 and VAT art. 31a ust. 1 both use the average rate from the
last working day PRECEDING the relevant day. NBP does not publish on some days
that are not public holidays (and vice versa), so we walk back until NBP
returns a table.
"""
import json
import os
import urllib.error
import urllib.request
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path

from .money import d

API = "https://api.nbp.pl/api/exchangerates/rates/a/{code}/{day}/?format=json"
CACHE = Path(os.environ.get("SHRAMKO_KSIEGOWY_CACHE", Path.home() / ".cache" / "shramko_ksiegowy")) / "nbp"


def _fetch(code: str, day: date):
    CACHE.mkdir(parents=True, exist_ok=True)
    cached = CACHE / f"{code}_{day.isoformat()}.json"
    if cached.exists():
        data = json.loads(cached.read_text(encoding="utf-8"))
        return None if data is None else data
    try:
        with urllib.request.urlopen(API.format(code=code.lower(), day=day.isoformat()), timeout=20) as r:
            data = json.load(r)
    except urllib.error.HTTPError as e:
        if e.code == 404:
            data = None
        else:
            raise
    if day < date.today():
        cached.write_text(json.dumps(data), encoding="utf-8")
    return data


def rate_for(code: str, event_day: date) -> tuple[Decimal, str, date]:
    """Rate for conversions of an event on `event_day`: the last NBP table A
    published before that day. Returns (mid, table number, table date)."""
    if code.upper() == "PLN":
        return Decimal("1"), "-", event_day
    day = event_day - timedelta(days=1)
    for _ in range(15):
        data = _fetch(code, day)
        if data:
            r = data["rates"][0]
            return d(str(r["mid"])), r["no"], date.fromisoformat(r["effectiveDate"])
        day -= timedelta(days=1)
    raise LookupError(f"no NBP rate for {code} before {event_day}")
