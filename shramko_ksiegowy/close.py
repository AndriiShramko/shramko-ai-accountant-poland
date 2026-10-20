"""Monthly close: one register of documents + the year state -> PIT advance,
next month's health contribution, VAT declaration fields and the JPK input.

All amounts are converted to PLN here (NBP table A, last working day before the
rate date) and every number in the report comes from code, never from a model.

Register entry (one document), JSON:
  number, issue_date, currency, net, vat            (amounts as strings, document currency)
  rate_date      optional: date whose preceding NBP rate applies (corrections use the original invoice's date)
  pit            revenue | cost | cost_gross | exclude
  vat_treatment  a key of rulebook/pl/jpk_v7m_fields.yaml, or no_deduction / not_vat
  deductible     purchases: input VAT may be deducted (default true)
  counterparty_name, counterparty_vat_id, counterparty_country, ksef_number, ksef_marker   (passed to JPK)

Year state, YAML:
  period: "2026-09"
  cumulative_income_before: income from 1 January to the end of the previous month
  advances_due_before: sum of PIT advances due for earlier months of the year
  social_deduction: social ZUS contributions paid this year and deductible from income (confirmed only)
  depreciation_month: monthly depreciation write-off (from the fixed-asset register)
  vat_carryover: P_62 of the previous JPK_V7M
  social_paid_this_month: social contributions paid in this month (for next month's health base)
  optional, for the ZUS due for THIS month (paid by the 20th of the next one):
  zus_social_base: base of the social contributions (e.g. the Mały ZUS Plus base); zus_chorobowe: true/false
  previous_month_income, social_paid_previous_month: the health base of this month (art. 81 ust. 2c)
"""
import argparse
import json
import sys
from datetime import date
from decimal import Decimal
from pathlib import Path

import yaml

from . import calendar_pl, money, nbp, pit, vat, zus
from .money import ZERO, d

SALES_TREATMENTS = set(vat.FIELDS["sales"])


def to_pln(entry, field):
    amount = d(entry.get(field) or "0")
    currency = entry.get("currency", "PLN")
    if currency.upper() == "PLN":
        return money.grosze(amount), Decimal("1"), "-"
    rate_day = date.fromisoformat(entry.get("rate_date") or entry["issue_date"])
    rate, table, _ = nbp.rate_for(currency, rate_day)
    return money.grosze(amount * rate), rate, table


def close_month(register: list[dict], state: dict) -> dict:
    year, month = map(int, state["period"].split("-"))
    revenue = cost = ZERO
    sales, purchases, lines = [], [], []
    for e in register:
        net, rate, table = to_pln(e, "net")
        vat_amt, _, _ = to_pln(e, "vat")
        gross = net + vat_amt
        mode = e.get("pit", "exclude")
        if mode == "revenue":
            revenue += net
        elif mode == "cost":
            cost += net if e.get("deductible", True) else gross
        elif mode == "cost_gross":
            cost += gross
        lines.append({"number": e["number"], "pit": mode, "currency": e.get("currency", "PLN"),
                      "rate": str(rate), "table": table, "net_pln": str(net), "vat_pln": str(vat_amt)})
        t = e.get("vat_treatment")
        if not t or t == "not_vat":
            continue
        jpk = {k: e[k] for k in ("number", "issue_date", "counterparty_name", "counterparty_vat_id",
                                 "counterparty_country", "ksef_number", "ksef_marker", "sale_date",
                                 "receipt_date", "doc_type", "gtu", "procedures", "document_kind") if e.get(k)}
        jpk.update(vat_treatment=t, net_pln=str(net), vat_pln=str(vat_amt))
        if t == "no_deduction":
            continue
        if t in SALES_TREATMENTS:
            sales.append(jpk)
        else:
            jpk["deductible"] = e.get("deductible", True)
            if t.startswith(("import_", "wnt")) and vat_amt == ZERO:     # reverse charge: invoice shows no VAT
                jpk["vat_pln"] = str(money.grosze(net * Decimal("0.23")))
            purchases.append(jpk)

    depreciation = d(state.get("depreciation_month", "0"))
    income = revenue - cost - depreciation
    cumulative = d(state["cumulative_income_before"]) + income
    paid_before = d(state.get("advances_due_before", "0"))
    without = pit.advance_skala(cumulative, 0, paid_before, year)
    with_social = pit.advance_skala(cumulative, d(state.get("social_deduction", "0")), paid_before, year)
    next_month = date(year + (month == 12), month % 12 + 1, 1)
    health_next = zus.health_skala(income, next_month, d(state.get("social_paid_this_month", "0")))
    declaration = vat.declaration(sales + purchases, carryover_from_previous=d(state.get("vat_carryover", "0")))
    zus_this_month = None
    if state.get("zus_social_base") is not None or state.get("previous_month_income") is not None:
        first_day = date(year, month, 1)
        zus_this_month = {}
        if state.get("zus_social_base") is not None:
            soc = zus.social(state["zus_social_base"], first_day, chorobowe=state.get("zus_chorobowe", True))
            zus_this_month.update(social=str(soc.total), social_deductible=str(soc.deductible))
        if state.get("previous_month_income") is not None:
            zus_this_month["health"] = str(zus.health_skala(state["previous_month_income"], first_day,
                                                            d(state.get("social_paid_previous_month", "0"))))
        if "social" in zus_this_month and "health" in zus_this_month:
            zus_this_month["total"] = str(d(zus_this_month["social"]) + d(zus_this_month["health"]))
    deadlines = {
        "pit_and_zus": calendar_pl.monthly_deadline(next_month.year, next_month.month, 20).isoformat(),
        "jpk_vat_ue": calendar_pl.monthly_deadline(next_month.year, next_month.month, 25).isoformat(),
    }
    return {
        "period": state["period"],
        "revenue": str(revenue), "costs": str(cost), "depreciation": str(depreciation),
        "income": str(income), "cumulative_income": str(cumulative),
        "pit_advance_without_social_deduction": str(without.advance_due),
        "pit_advance_with_social_deduction": str(with_social.advance_due),
        "health_contribution_next_month": str(health_next),
        "vat": {k: str(v) for k, v in sorted(declaration.fields.items())},
        "vat_to_pay": str(declaration.to_pay), "vat_carry_forward": str(declaration.carry_forward),
        "vat_ue": [{**x, "net_pln": str(x["net_pln"])} for x in declaration.vat_ue],
        "deadlines": deadlines,
        **({"zus_this_month": zus_this_month} if zus_this_month is not None else {}),
        "lines": lines,
        "jpk_input": {"period": state["period"], "carryover_from_previous": str(d(state.get("vat_carryover", "0"))),
                      "sales": sales, "purchases": purchases},
    }


def main(argv=None):
    ap = argparse.ArgumentParser(description="Close a month: PIT advance, health contribution, VAT, JPK input.")
    ap.add_argument("--register", required=True, help="JSON list of documents of the month (private)")
    ap.add_argument("--state", required=True, help="YAML year state (private)")
    ap.add_argument("--out", help="write the full result JSON here (private location)")
    ap.add_argument("--jpk-input", help="also write the JPK_V7M month.json here")
    a = ap.parse_args(argv)
    register = json.loads(Path(a.register).read_text(encoding="utf-8"))
    state = yaml.safe_load(Path(a.state).read_text(encoding="utf-8"))
    result = close_month(register, state)
    if a.out:
        Path(a.out).write_text(json.dumps(result, ensure_ascii=False, indent=1), encoding="utf-8")
    if a.jpk_input:
        Path(a.jpk_input).write_text(json.dumps(result["jpk_input"], ensure_ascii=False, indent=1), encoding="utf-8")
    keys = ("period", "income", "cumulative_income", "pit_advance_without_social_deduction",
            "pit_advance_with_social_deduction", "health_contribution_next_month", "vat_to_pay", "vat_carry_forward")
    sys.stdout.reconfigure(encoding="utf-8")
    for k in keys:
        print(f"{k}: {result[k]}")
    print("deadlines:", result["deadlines"])
    return 0


if __name__ == "__main__":
    sys.exit(main())
