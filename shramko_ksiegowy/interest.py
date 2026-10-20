"""Late-payment interest on tax arrears (odsetki za zwłokę, Ordynacja art. 56).

Interest runs from the day after the deadline up to and including the payment
day, at the rate in force on each day, over a 365-day year. The result is
rounded to full złoty and not charged at all when it does not exceed the
statutory threshold (art. 54 §1 pkt 5).
"""
from datetime import date, timedelta
from decimal import Decimal

from .money import ZERO, d, full_zloty
from .rulebook import load, value_on


def late_interest(amount, deadline: date, paid_on: date) -> Decimal:
    if paid_on <= deadline:
        return ZERO
    rules = load(paid_on.year)["late_payment_interest"]
    total = ZERO
    day = deadline + timedelta(days=1)
    while day <= paid_on:
        rate = value_on(rules["rates_percent"], day) / 100
        total += d(amount) * rate / rules["day_count"]
        day += timedelta(days=1)
    result = full_zloty(total)
    return ZERO if result <= d(rules["not_charged_up_to"]) else result
