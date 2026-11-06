"""Late-payment interest (odsetki za zwłokę, Ordynacja art. 56) on tax arrears and
ZUS contributions.

Interest runs from the day after the deadline up to and including the payment
day, at the rate in force on each day, over a 365-day year, and is rounded to
full złoty (art. 63 §1). It is not charged when it does not exceed a threshold,
and the thresholds differ:
  tax  Ordynacja art. 54 §1 pkt 5: 3 x the registered-letter fee;
  zus  SUS art. 23 ust. 1a: 1 % of the minimum wage.
SUS art. 23 ust. 1 applies the Ordynacja to contributions except art. 56a, so the
50 % rate of art. 56a exists only for taxes.

  python -m shramko_ksiegowy.interest --amount 1000 --deadline 2026-10-20 --paid 2026-10-26 --kind zus
"""
import argparse
import sys
from datetime import date, timedelta
from decimal import Decimal

from .money import ZERO, d, full_zloty, grosze
from .rulebook import interest_rate, load, load_file, minimum_wage

KINDS = ("tax", "zus")


def not_charged_up_to(kind: str, on: date) -> Decimal:
    """The amount of interest that is not charged, for a payment made on `on`.
    The ZUS threshold takes the minimum wage in force on that day: the act names
    no day, so this is an interpretation."""
    if kind not in KINDS:
        raise ValueError(f"kind must be one of {KINDS}, got {kind!r}")
    rules = load(on.year)["late_payment_interest"]
    if kind == "tax":
        return d(rules["not_charged_up_to"])
    return grosze(minimum_wage(on) * d(rules["zus_not_charged_share_of_minimum_wage"]))


def late_interest(amount, deadline: date, paid_on: date, kind: str = "tax") -> Decimal:
    if kind not in KINDS:
        raise ValueError(f"kind must be one of {KINDS}, got {kind!r}")
    if paid_on <= deadline:
        return ZERO
    day_count = load_file("interest_rates.yaml")["day_count"]
    total = ZERO
    day = deadline + timedelta(days=1)
    while day <= paid_on:
        total += d(amount) * interest_rate(day) / 100 / day_count
        day += timedelta(days=1)
    result = full_zloty(total)
    return ZERO if result <= not_charged_up_to(kind, paid_on) else result


def main(argv=None):
    ap = argparse.ArgumentParser(description="Late-payment interest.")
    ap.add_argument("--amount", required=True)
    ap.add_argument("--deadline", required=True, help="YYYY-MM-DD, after the working-day shift")
    ap.add_argument("--paid", required=True, help="YYYY-MM-DD, the day the bank executed the payment")
    ap.add_argument("--kind", choices=KINDS, default="tax")
    a = ap.parse_args(argv)
    print(late_interest(a.amount, date.fromisoformat(a.deadline), date.fromisoformat(a.paid), a.kind))
    return 0


if __name__ == "__main__":
    sys.exit(main())
