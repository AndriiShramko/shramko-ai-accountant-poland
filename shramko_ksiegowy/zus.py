"""ZUS contributions of a JDG owner: social part on a given base, the health
contribution for the progressive scale (skala podatkowa) and the Mały ZUS Plus base.

  python -m shramko_ksiegowy.zus mzp --income 60000 --days 365 --year 2027
"""
import argparse
import sys
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from .money import ZERO, d, grosze
from .rulebook import forecast_average_wage, load, minimum_wage, value_on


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


def health_from_base(base, on: date) -> Decimal:
    """9 % of the base, not less than 9 % of the minimum base. `on` is any day of the
    month the contribution is due FOR. The minimum base changes on 1 February
    (health-contribution year 1.02–31.01, art. 81 ust. 2d)."""
    rules = load(on.year)["zus"]["health"]["skala"]
    rate = d(rules["rate_percent"]) / 100
    minimum = grosze(value_on(rules["minimum_base"], on) * rate)
    return max(grosze(max(d(base), ZERO) * rate), minimum)


def health_skala(previous_month_income, on: date, social_paid_in_previous_month=ZERO) -> Decimal:
    """The monthly method: the previous month's income minus the social contributions
    PAID in that month (when they are deducted from income, not booked as costs)."""
    return health_from_base(d(previous_month_income) - d(social_paid_in_previous_month), on)


@dataclass(frozen=True)
class HealthBase:
    established: Decimal       # income established for the month, before social contributions
    social_deducted: Decimal   # social contributions used up in this month
    base: Decimal              # the health base of the month

    def as_dict(self) -> dict:
        return {"established": str(self.established), "social_deducted": str(self.social_deducted), "base": str(self.base)}


def health_base_cumulative(income_ytd, established_before, social_paid_ytd, social_deducted_before) -> HealthBase:
    """The cumulative method, art. 81 ust. 2c pkt 3-4: income from the start of the year
    minus the income established for earlier months, then minus social contributions
    paid so far and not yet deducted.

    OPEN QUESTION OQ-HEALTH-LOSS (law.yaml): the act does not say whether a loss month
    counts as a negative established income. A negative one would cancel itself and
    give the monthly result, so here a loss month is established at zero and the loss
    lowers later months. Unused social contributions carry forward under either reading.

    income_ytd: revenue minus costs from 1 January to the end of the month.
    established_before: sum of `established` of the earlier months of the year.
    social_paid_ytd: social contributions paid from 1 January, this month included.
    social_deducted_before: sum of `social_deducted` of the earlier months."""
    established = max(d(income_ytd) - d(established_before), ZERO)
    carried = max(d(social_paid_ytd) - d(social_deducted_before), ZERO)
    deducted = min(carried, established)
    return HealthBase(established, deducted, established - deducted)


def mzp_base(annual_income, days_in_business: int, year: int, social_in_costs=ZERO) -> Decimal:
    """Mały ZUS Plus base for `year` from the income of `year - 1` (SUS art. 18c ust. 2-4a):
    0.5 x (income / days in business x 30), each step rounded to the grosz; social
    contributions booked as costs are added back; floor 30 % of the January minimum
    wage, ceiling 60 % of the forecast average wage."""
    rules = load(year)["zus"]
    plus = rules["maly_zus_plus"]
    january = date(year, 1, 1)
    income = d(annual_income) + d(social_in_costs)
    average = grosze(income / d(days_in_business) * plus["days_in_month"])
    base = grosze(average * d(plus["income_share"]))
    floor = grosze(minimum_wage(january) * d(rules["preferential_base_share_of_minimum_wage"]))
    ceiling = grosze(forecast_average_wage(january) * d(rules["standard_base_share_of_forecast_wage"]))
    return min(max(base, floor), ceiling)


def main(argv=None):
    ap = argparse.ArgumentParser(description="ZUS calculations.")
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("mzp", help="Mały ZUS Plus base for a year from the income of the previous year")
    s.add_argument("--income", required=True, help="annual income of the previous year")
    s.add_argument("--days", type=int, required=True, help="calendar days in business in the previous year")
    s.add_argument("--year", type=int, required=True)
    s.add_argument("--social-in-costs", default="0", help="social contributions booked as costs in the previous year")
    a = ap.parse_args(argv)
    print(mzp_base(a.income, a.days, a.year, a.social_in_costs))
    return 0


if __name__ == "__main__":
    sys.exit(main())
