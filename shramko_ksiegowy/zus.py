"""ZUS contributions of a JDG owner: social part on a given base and the health
contribution for the progressive scale (skala podatkowa)."""
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from .money import ZERO, d, grosze
from .rulebook import load, minimum_wage, value_on


@dataclass(frozen=True)
class Social:
    base: Decimal
    emerytalne: Decimal
    rentowe: Decimal
    chorobowe: Decimal
    wypadkowe: Decimal
    fundusz_pracy: Decimal

    @property
    def total(self) -> Decimal:
        return self.emerytalne + self.rentowe + self.chorobowe + self.wypadkowe + self.fundusz_pracy

    @property
    def deductible(self) -> Decimal:
        """Social insurance part deductible in PIT (Fundusz Pracy is a cost, not a deduction)."""
        return self.emerytalne + self.rentowe + self.chorobowe + self.wypadkowe


def social(base, on: date, chorobowe: bool = True) -> Social:
    rules = load(on.year)["zus"]["social_rates_percent"]
    base = d(base)

    def part(name):
        return grosze(base * d(rules[name]) / 100)

    fp_due = base >= minimum_wage(on)
    return Social(
        base=base,
        emerytalne=part("emerytalne"),
        rentowe=part("rentowe"),
        chorobowe=part("chorobowe") if chorobowe else ZERO,
        wypadkowe=part("wypadkowe"),
        fundusz_pracy=part("fundusz_pracy") if fp_due else ZERO,
    )


def health_skala(previous_month_income, on: date, social_paid_in_previous_month=ZERO) -> Decimal:
    """9% of the base, not less than 9% of the minimum base.
    Base (ustawa o świadczeniach art. 81 ust. 2c): the previous month's income
    minus the social contributions PAID in that month (when they are deducted
    from income, not booked as costs).
    `on` is any day of the month the contribution is due FOR. The minimum base
    changes on 1 February (health-contribution year 1.02–31.01)."""
    rules = load(on.year)["zus"]["health"]["skala"]
    rate = d(rules["rate_percent"]) / 100
    minimum = grosze(value_on(rules["minimum_base"], on) * rate)
    base = max(d(previous_month_income) - d(social_paid_in_previous_month), ZERO)
    return max(grosze(base * rate), minimum)
