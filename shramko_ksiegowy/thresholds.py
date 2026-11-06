"""Yearly threshold counters. Revenue (przychód) of a calendar year decides whether
the Mały ZUS Plus base is available in the next year (SUS art. 18c ust. 1): the
limit is not exceeded at exactly the limit, and it shrinks in proportion to the
days in business when the business did not run the whole year (ust. 7)."""
from calendar import isleap

from .money import d, grosze
from .rulebook import load


def _prorated(amount, year: int, days_in_business: int = None):
    if days_in_business is None:
        return d(amount)
    return grosze(d(amount) / (366 if isleap(year) else 365) * days_in_business)


def revenue_limit(year: int, days_in_business: int = None):
    return _prorated(load(year)["zus"]["maly_zus_plus"]["revenue_limit"], year, days_in_business)


def revenue_status(revenue_ytd, year: int, days_in_business: int = None) -> dict:
    """level: ok | warn (early warning reached) | limit (limit reached); `over` is true
    above the limit, which is when next year's Mały ZUS Plus is lost."""
    rules = load(year)["zus"]["maly_zus_plus"]
    revenue = d(revenue_ytd)
    limit = _prorated(rules["revenue_limit"], year, days_in_business)
    warn_at = _prorated(rules["warn_at"], year, days_in_business)
    level = "limit" if revenue >= limit else "warn" if revenue >= warn_at else "ok"
    return {"revenue_ytd": str(revenue), "limit": str(limit), "warn_at": str(warn_at),
            "left": str(limit - revenue), "level": level, "over": revenue > limit}
