"""Two amounts of a month that somebody else worked out (PIT advance, ZUS total): which way of counting gives them?
Progressive scale (skala) only.

The same month is counted in every way that is met in practice:
  the social contributions are taken off
    once        as a cost or as a deduction. The way of the acts: PIT act, art. 26 ust. 1 pkt 2 lit. a (paid pension,
                disability, sickness and accident insurance, not booked as a cost; Fundusz Pracy is a cost, never this
                deduction) and health act, art. 81 ust. 2c
    not at all  neither in the costs nor deducted: the amount is higher than it has to be
    twice       booked as a cost and deducted as well: a mistake
  a loss of earlier months lowers the health base, or it does not. The act does not say which: OQ-HEALTH-LOSS in
  rulebook/pl/law.yaml. The second is the default of the engine; the first is counted only when --earlier-loss is given.

For each amount: the ways that give it, and how far it is from the way of the acts.
Exit codes: 0 every amount agrees, 4 an amount comes out in another way only, 3 no way gives an amount.

  python -m shramko_ksiegowy.crosscheck --month 2026-10 --income-ytd 60000 --prior-advances 1500 \\
      --health-prev-income 12000 --social-base 2500 --social-in-costs no \\
      --social-paid-ytd 8000 --social-paid-prev-month 900 --named-pit 1140 --named-zus 1790

Every number comes from `pit` and `zus`, that is from the rulebook. A person who pays no health contribution or pays it
for several titles (rules zdr.several.*) is not covered.
"""
import argparse
import json
import sys
from datetime import date

from . import pit, zus
from .close import HEALTH_QUESTION
from .money import ZERO, d

AGREES, ANOTHER_WAY, OPEN, NO_WAY = "agrees", "another_way", "open_question", "no_way"
TAKEN_OFF = {"once": 1, "not at all": 0, "twice": 2}


def _judge(ways, amount, named) -> dict:
    """The ways with the amount of each; with a named amount also which of them give it. The first way is the one of the acts."""
    out = {"by_the_acts": ways[0][amount], "ways": ways}
    if named is None:
        return out
    fits = [way for way in ways if d(way[amount]) == d(named)]
    nearest = min(ways, key=lambda way: abs(d(named) - d(way[amount])))
    verdict = (NO_WAY if not fits else AGREES if ways[0] in fits
               else OPEN if any(way.get("open_question") and way["contributions_taken_off"] == "once" for way in fits) else ANOTHER_WAY)
    out |= {"named": str(named), "verdict": verdict, "given_by": [way["way"] for way in fits],
            "difference_from_the_acts": str(d(named) - d(ways[0][amount]))}
    if not fits:
        out |= {"nearest": nearest["way"], "difference_from_the_nearest": str(d(named) - d(nearest[amount]))}
    return out


def crosscheck(month: str, income_ytd, prior_advances, health_prev_income, social_base, *, social_in_costs: bool,
               social_paid_ytd=None, social_paid_prev_month=None, earlier_loss=ZERO,
               chorobowe: bool = True, rws: bool = False, named_pit=None, named_zus=None) -> dict:
    """month: YYYY-MM, the month the advance and the contributions are FOR.
    income_ytd: revenue minus costs from 1 January to the end of the month.
    prior_advances: the advances of the earlier months, counted in the same way as the named one. If they were counted in
    another way, the result of the acts catches up for the whole year, not for this month alone.
    health_prev_income: income of the month before, the base of this month's health contribution.
    social_in_costs: the social contributions are booked as a cost, so both incomes are lower by them already.
    social_paid_ytd, social_paid_prev_month: social contributions PAID from 1 January to the end of the month, and in the
    month before, both without Fundusz Pracy. Needed when they are not in the costs; when they are, without these two only
    one way can be counted.
    earlier_loss: a loss of earlier months of the year, if there is one, for the open question.
    rws: a month of the contribution holiday, without the social part (sus.rws.social_contributions_only)."""
    paid = (social_paid_ytd, social_paid_prev_month)
    if None in paid and (not social_in_costs or paid != (None, None)):
        raise ValueError("social_paid_ytd and social_paid_prev_month are needed together (0 is fine); without them only when the contributions are in the costs")
    year, number = map(int, month.split("-"))
    on = date(year, number, 1)
    social = zus.social(social_base, on, chorobowe=chorobowe)
    social_due = ZERO if rws else social.total
    income, before = d(income_ytd), d(health_prev_income)
    if None in paid:                                                         # the incomes as they are: taken off once, nothing to compare with
        taken_off, paid = {"once": 0}, (ZERO, ZERO)
    else:
        taken_off, paid = TAKEN_OFF, tuple(map(d, paid))
        if social_in_costs:
            income, before = income + paid[0], before + paid[1]              # the incomes before any contribution

    def advance(name, times) -> dict:
        a = pit.advance_skala(income, times * paid[0], prior_advances, year)
        return {"way": f"contributions taken off {name}", "contributions_taken_off": name,
                "tax_base": str(a.tax_base), "cumulative_tax": str(a.cumulative_tax), "advance": str(a.advance_due)}

    def contributions(name, times, loss=ZERO) -> dict:
        base = zus.health_base_cumulative(before - loss, ZERO, times * paid[1], ZERO).base
        health = zus.health_from_base(base, on)
        way = {"way": f"contributions taken off {name}" + (", earlier loss taken off" if loss else ""), "contributions_taken_off": name}
        return way | {"health_base": str(base), "health": str(health), "social": str(social_due), "total": str(social_due + health)} \
            | ({"open_question": HEALTH_QUESTION} if loss else {})

    losses = [ZERO] + ([d(earlier_loss)] if d(earlier_loss) else [])
    return {
        "month": month, "social_in_costs": social_in_costs, "social_deductible": str(ZERO if rws else social.deductible),
        "pit": _judge([advance(*way) for way in taken_off.items()], "advance", named_pit),
        "zus": _judge([contributions(*way, loss) for loss in losses for way in taken_off.items()], "total", named_zus),
    }


def main(argv=None):
    ap = argparse.ArgumentParser(description="Which way of counting gives a PIT advance and a ZUS total that somebody else worked out?")
    ap.add_argument("--month", required=True, help="YYYY-MM the amounts are for")
    ap.add_argument("--income-ytd", required=True, help="revenue minus costs from 1 January to the end of the month")
    ap.add_argument("--prior-advances", required=True, help="advances of the earlier months, counted in the same way as the named one")
    ap.add_argument("--health-prev-income", required=True, help="income of the month before")
    ap.add_argument("--earlier-loss", default="0", help="loss of earlier months of the year, if there is one (open question OQ-HEALTH-LOSS)")
    ap.add_argument("--social-base", required=True, help="base of the social contributions")
    ap.add_argument("--social-in-costs", required=True, choices=["yes", "no"],
                    help="are the social contributions booked as a cost? Look in the KPiR: ZUS among the costs of the month means yes, ZUS only on the "
                         "list of deductions means no. Somebody else keeps the KPiR: ask them, never guess")
    ap.add_argument("--social-paid-ytd", help="paid from 1 January to the end of the month, without Fundusz Pracy")
    ap.add_argument("--social-paid-prev-month", help="paid in the month before, without Fundusz Pracy")
    ap.add_argument("--no-chorobowe", action="store_true", help="no voluntary sickness insurance")
    ap.add_argument("--rws", action="store_true", help="a month of the contribution holiday")
    ap.add_argument("--named-pit", help="the PIT advance to check")
    ap.add_argument("--named-zus", help="the ZUS total to check")
    a = ap.parse_args(argv)
    try:
        result = crosscheck(a.month, a.income_ytd, a.prior_advances, a.health_prev_income, a.social_base, social_in_costs=a.social_in_costs == "yes",
                            social_paid_ytd=a.social_paid_ytd, social_paid_prev_month=a.social_paid_prev_month, earlier_loss=a.earlier_loss,
                            chorobowe=not a.no_chorobowe, rws=a.rws, named_pit=a.named_pit, named_zus=a.named_zus)
    except ValueError as problem:
        ap.error(str(problem))
    print(json.dumps(result, ensure_ascii=False, indent=2))
    verdicts = {result[tax].get("verdict", AGREES) for tax in ("pit", "zus")}
    return 3 if NO_WAY in verdicts else 0 if verdicts == {AGREES} else 4


if __name__ == "__main__":
    sys.exit(main())
