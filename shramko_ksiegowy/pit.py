"""PIT advances for a JDG taxed on the progressive scale (skala podatkowa).

Cumulative method (art. 44 ust. 3 PIT): the advance for month N equals the tax on
income from the start of the year to the end of month N, computed on the scale
and reduced by the tax-reducing amount, minus advances already due for earlier
months. No in-year refunds: a negative result means 0 due.
"""
from dataclasses import dataclass
from decimal import Decimal

from .money import ZERO, d, full_zloty
from .rulebook import load


@dataclass(frozen=True)
class AdvanceResult:
    tax_base: Decimal          # rounded cumulative base
    cumulative_tax: Decimal    # tax on the cumulative base after the reducing amount
    already_due: Decimal       # advances for earlier months of the year
    advance_due: Decimal       # amount to pay for this month


def tax_on_scale(base: Decimal, year: int) -> Decimal:
    rules = load(year)["pit"]["skala"]
    tax = ZERO
    lower = ZERO
    for bracket in rules["brackets"]:
        upper = d(bracket["up_to"]) if bracket["up_to"] is not None else None
        rate = d(bracket["rate_percent"]) / 100
        if upper is None or base <= upper:
            tax += (base - lower) * rate
            break
        tax += (upper - lower) * rate
        lower = upper
    tax -= d(rules["tax_reducing_amount"])
    return max(tax, ZERO)


def advance_skala(cumulative_income, cumulative_deductions, advances_already_due, year: int) -> AdvanceResult:
    """cumulative_income: dochód from 1 January to the end of the month
    (przychód − koszty from KPiR, losses included).
    cumulative_deductions: amounts deducted from income in the advance
    (e.g. social ZUS contributions paid, if deducted from income and not booked as costs).
    advances_already_due: sum of advances for earlier months of the same year."""
    base = full_zloty(max(d(cumulative_income) - d(cumulative_deductions), ZERO))
    cumulative_tax = full_zloty(tax_on_scale(base, year))
    paid = d(advances_already_due)
    due = max(cumulative_tax - paid, ZERO)
    return AdvanceResult(base, cumulative_tax, paid, full_zloty(due))
