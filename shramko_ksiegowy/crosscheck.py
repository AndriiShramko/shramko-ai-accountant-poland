"""Cross-check of an accounting office's monthly e-mail (PIT advance and ZUS) with the engine.

An office usually reports only: PIT advance, ZUS total, VAT due, income of the month and
income from 1 January. Step 1 reproduces those numbers with the office's own method, which
catches arithmetic and data errors. Step 2 recomputes them with the deductions the law
allows (social ZUS deducted from income, art. 26 ust. 1 pkt 2 PIT; health base reduced by
social contributions paid, art. 81 ust. 2c of the health act), so the owner sees the fork.

  python -m shramko_ksiegowy.crosscheck --month 2026-10 --income-ytd 60000.00 \
      --prior-advances 2500 --health-prev-income 12000.00 --health-loss-carry 1000.00 \
      --social-base 3000.00 --social-paid-ytd 8000.00 --social-paid-prev-month 900.00 \
      --office-pit 1100 --office-zus 1939.20

Every number in the output comes from `pit` and `zus`; nothing here is a new rule.
"""
import argparse
import json
import sys
from datetime import date
from decimal import Decimal

from . import pit, zus
from .money import ZERO, d


def crosscheck(month: str, income_ytd, prior_advances, health_prev_income, social_base,
               health_loss_carry=ZERO, social_paid_ytd=ZERO, social_paid_prev_month=ZERO,
               chorobowe=True, rws=False, office_pit=None, office_zus=None) -> dict:
    """month: YYYY-MM of the period the advance and the contribution are FOR.
    income_ytd: dochód 1 January to the end of the month (as the office reports it).
    prior_advances: advances for earlier months as the office counts them.
    health_prev_income: income of the previous month (base of this month's health).
    health_loss_carry: loss of an earlier month the office subtracts from that base.
    social_paid_ytd: social contributions paid from 1 January to the end of the month.
    social_paid_prev_month: social contributions paid in the previous month.
    rws: the month is a wakacje składkowe month (no social part)."""
    year, mon = map(int, month.split("-"))
    on = date(year, mon, 1)
    soc = zus.social(social_base, on, chorobowe=chorobowe)
    social_due = ZERO if rws else soc.total

    def variant(deduct_social: bool) -> dict:
        advance = pit.advance_skala(income_ytd, social_paid_ytd if deduct_social else ZERO, prior_advances, year)
        base = d(health_prev_income) - d(health_loss_carry) - (d(social_paid_prev_month) if deduct_social else ZERO)
        health = zus.health_from_base(base, on)
        return {
            "pit_tax_base": str(advance.tax_base),
            "pit_cumulative_tax": str(advance.cumulative_tax),
            "pit_advance": str(advance.advance_due),
            "health_base": str(max(base, ZERO)),
            "health": str(health),
            "social": str(social_due),
            "zus_total": str(social_due + health),
        }

    office_method = variant(False)
    lawful = variant(True)
    result = {"month": month, "office_method": office_method, "with_deductions": lawful,
              "difference_pit": str(d(office_method["pit_advance"]) - d(lawful["pit_advance"])),
              "difference_zus": str(d(office_method["zus_total"]) - d(lawful["zus_total"]))}
    if office_pit is not None or office_zus is not None:
        result["office_reported"] = {"pit": None if office_pit is None else str(d(office_pit)),
                                     "zus": None if office_zus is None else str(d(office_zus))}
        result["reproduced"] = {
            "pit": None if office_pit is None else d(office_pit) == d(office_method["pit_advance"]),
            "zus": None if office_zus is None else d(office_zus) == d(office_method["zus_total"]),
        }
    return result


def main(argv=None):
    ap = argparse.ArgumentParser(description="Reproduce an accounting office's PIT/ZUS and show the lawful fork.")
    ap.add_argument("--month", required=True)
    ap.add_argument("--income-ytd", required=True)
    ap.add_argument("--prior-advances", required=True)
    ap.add_argument("--health-prev-income", required=True)
    ap.add_argument("--health-loss-carry", default="0")
    ap.add_argument("--social-base", required=True)
    ap.add_argument("--social-paid-ytd", default="0")
    ap.add_argument("--social-paid-prev-month", default="0")
    ap.add_argument("--no-chorobowe", action="store_true")
    ap.add_argument("--rws", action="store_true")
    ap.add_argument("--office-pit")
    ap.add_argument("--office-zus")
    a = ap.parse_args(argv)
    r = crosscheck(a.month, d(a.income_ytd), d(a.prior_advances), d(a.health_prev_income), d(a.social_base),
                   d(a.health_loss_carry), d(a.social_paid_ytd), d(a.social_paid_prev_month),
                   chorobowe=not a.no_chorobowe, rws=a.rws, office_pit=a.office_pit, office_zus=a.office_zus)
    print(json.dumps(r, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
