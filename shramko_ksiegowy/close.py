"""Monthly close: one register of documents + the year state -> PIT advance,
next month's health contribution, VAT declaration fields and the JPK input.

All amounts are converted to PLN here (NBP table A, last working day before the
rate date) and every number in the report comes from code, never from a model.

Register entry (one document), JSON:
  number, issue_date, currency, net, vat            (amounts as strings, document currency)
  rate_date      optional: date whose preceding NBP rate applies (corrections use the original invoice's date)
  pit            revenue | cost | cost_gross | exclude
  vat_treatment  a key of rulebook/pl/jpk_v7m_fields.yaml, or no_deduction / not_vat
  deductible     purchases: false keeps the input VAT out of the declaration (default: true for a JPK purchase
                 treatment; no_deduction, not_vat and null never deduct, so the VAT goes into the PIT cost; a
                 contradiction such as no_deduction with deductible true raises; vat.deductible decides)
  cost_category  accommodation | catering | representation | other. Accommodation and catering never deduct
                 VAT (VAT art. 88 ust. 1 pkt 4): the close raises unless vat_treatment is no_deduction or
                 no_deduction_exception names passenger_meals (catering) or accommodation_resale (accommodation)
  exempt_reverse_charge   true: an import of services exempt from VAT, so the tax field stays "0.00" instead of the
                 standard rate (MF brochure JPK_VAT, K_27/K_29; the treatment of each such service is the accountant's call)
  counterparty_name, counterparty_vat_id, counterparty_country, ksef_number, ksef_marker   (passed to JPK)
                 a treatment that feeds VAT-UE needs a well-formed EU VAT ID matching the country (vat.check_eu_vat_id)
  payment_date, payment_account   optional: the payment of a cost over 15 000 zł to a Polish counterparty (account check)
  vat_status_override             {reason: ...}: a deducted purchase accepted without a Czynny white-list record
                 (counterparty_check: a VAT-UE line needs a VIES record valid at the time of the sale, a deducted
                 domestic purchase the seller's NIP and a white-list record on the issue date; a final close refuses gaps)

Year state, YAML:
  period: "2026-09"
  cumulative_income_before: income from 1 January to the end of the previous month
  advances_due_before: sum of PIT advances due for earlier months of the year
  social_deduction: social ZUS contributions paid this year and deductible from income (confirmed only)
  depreciation_month: monthly depreciation write-off (from the fixed-asset register)
  vat_carryover: P_62 of the previous JPK_V7M; vat_carryover_source: where it comes from (free text,
                 e.g. "UPO <id> P_62", "previous final close", "assumed 0: <reason>")
  A final close refuses defaults: vat_carryover, vat_carryover_source, depreciation_month,
  advances_due_before and, with zus_social_base, zus_chorobowe must be written out ("0" is fine).
  A draft uses 0 / true and lists the key in `defaults_used` ("DRAFT, default used: <key>").
  social_paid_this_month: social contributions paid in this month (for next month's health base)
  optional, for the ZUS due for THIS month (paid by the 20th of the next one):
  zus_social_base: base of the social contributions (e.g. the Mały ZUS Plus base); zus_chorobowe: true/false
  previous_month_income, social_paid_previous_month: the health base of this month (art. 81 ust. 2c)
  previous_month_health_base: the established base of the previous month; wins over the two above
  optional counters and the cumulative health base (art. 81 ust. 2c pkt 3-4):
  revenue_ytd_before: przychód from 1 January to the end of the previous month; days_in_business: when not the whole year
  health_established_before, social_paid_ytd (this month included), social_deducted_before: the cumulative reading is
  then shown next to the monthly one; health_cumulative: true makes it the value used (open question OQ-HEALTH-LOSS)
"""
import argparse
import json
import sys
from datetime import date
from decimal import Decimal
from pathlib import Path

import yaml

from . import calendar_pl, ksef_pull, money, nbp, pit, rulebook, thresholds, vat, zus
from .money import ZERO, d

SALES_TREATMENTS = set(vat.FIELDS["sales"])
HEALTH_QUESTION = "OQ-HEALTH-LOSS"
FINAL_STATE_KEYS = ("vat_carryover", "vat_carryover_source", "depreciation_month", "advances_due_before")


def to_pln(entry, field):
    amount = d(entry.get(field) or "0")
    currency = entry.get("currency", "PLN")
    if currency.upper() == "PLN":
        return money.grosze(amount), Decimal("1"), "-"
    rate_day = date.fromisoformat(entry.get("rate_date") or entry["issue_date"])
    rate, table, _ = nbp.rate_for(currency, rate_day)
    return money.grosze(amount * rate), rate, table


def health_next_month(state: dict, income, cumulative, next_month: date):
    """The health contribution for next month and how it was reached. The monthly method
    stays the default until the accountant answers OQ-HEALTH-LOSS (rulebook/pl/law.yaml)."""
    monthly = zus.health_skala(income, next_month, d(state.get("social_paid_this_month", "0")))
    basis = {"method": "monthly", "monthly": str(monthly), "open_question": HEALTH_QUESTION}
    if state.get("health_established_before") is None:
        if state.get("health_cumulative"):
            raise ValueError("health_cumulative needs health_established_before, social_paid_ytd and social_deducted_before")
        return monthly, basis
    base = zus.health_base_cumulative(cumulative, state["health_established_before"],
                                      state.get("social_paid_ytd", "0"), state.get("social_deducted_before", "0"))
    amount = zus.health_from_base(base.base, next_month)
    basis.update(cumulative=str(amount), cumulative_basis=base.as_dict())
    if state.get("health_cumulative"):
        basis["method"] = "cumulative"
        return amount, basis
    return monthly, basis


def missing_state_keys(state: dict) -> list[str]:
    """State keys a final close needs written out: a default here would put a silent zero into P_39, PIT or ZUS."""
    keys = list(FINAL_STATE_KEYS) + (["zus_chorobowe"] if state.get("zus_social_base") is not None else [])
    return [k for k in keys if state.get(k) is None or str(state[k]).strip() == ""]


def close_month(register: list[dict], state: dict, final: bool = False, checks: dict | None = None) -> dict:
    """`final` marks the result `mode: final` and refuses defaults for the keys of `missing_state_keys`;
    only the ledger runs a final close, after its own gates. `checks` is the counterparty evidence file
    of the period (counterparty_check); given, its gaps go into `counterparty_checks` and a final close
    refuses them the way it refuses missing state keys."""
    missing = missing_state_keys(state)
    if final and missing:
        raise ValueError("final close needs these state keys given explicitly: " + ", ".join(missing)
                         + " (vat_carryover_source: e.g. 'UPO <id> P_62', 'previous final close', 'assumed 0: <reason>')")
    gaps = None
    if checks is not None:
        from .counterparty_check import evaluate
        gaps = evaluate(register, checks)
        if final and gaps["problems"]:
            raise ValueError(f"final close needs the counterparty checks (run `counterparty_check period {state['period']}`): "
                             + "; ".join(gaps["problems"]))
    defaults_used = [k for k in missing if k != "vat_carryover_source"]
    year, month = map(int, state["period"].split("-"))
    vat_rate = rulebook.standard_vat_rate(date(year, month, 1))
    revenue = cost = ZERO
    sales, purchases, lines = [], [], []
    for e in register:
        net, rate, table = to_pln(e, "net")
        vat_amt, _, _ = to_pln(e, "vat")
        gross = net + vat_amt
        mode = e.get("pit", "exclude")
        vat.check_cost_category(e)
        vat.check_eu_vat_id(e)
        if mode == "revenue":
            revenue += net
        elif mode == "cost":
            cost += net if vat.deductible(e) else gross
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
            jpk["deductible"] = vat.deductible(e)
            if t.startswith(("import_", "wnt")) and vat_amt == ZERO and not e.get("exempt_reverse_charge"):
                jpk["vat_pln"] = str(money.grosze(net * vat_rate))       # reverse charge: invoice shows no VAT
            purchases.append(jpk)

    depreciation = d(state.get("depreciation_month", "0"))
    income = revenue - cost - depreciation
    cumulative = d(state["cumulative_income_before"]) + income
    paid_before = d(state.get("advances_due_before", "0"))
    without = pit.advance_skala(cumulative, 0, paid_before, year)
    with_social = pit.advance_skala(cumulative, d(state.get("social_deduction", "0")), paid_before, year)
    next_month = date(year + (month == 12), month % 12 + 1, 1)
    health_next, health_basis = health_next_month(state, income, cumulative, next_month)
    declaration = vat.declaration(sales + purchases, carryover_from_previous=d(state.get("vat_carryover", "0")))
    zus_this_month = None
    if any(state.get(k) is not None for k in ("zus_social_base", "previous_month_income", "previous_month_health_base")):
        first_day = date(year, month, 1)
        zus_this_month = {}
        if state.get("zus_social_base") is not None:
            soc = zus.social(state["zus_social_base"], first_day, chorobowe=state.get("zus_chorobowe", True))
            zus_this_month.update(social=str(soc.total), social_deductible=str(soc.deductible))
        if state.get("previous_month_health_base") is not None:
            zus_this_month["health"] = str(zus.health_from_base(state["previous_month_health_base"], first_day))
        elif state.get("previous_month_income") is not None:
            zus_this_month["health"] = str(zus.health_skala(state["previous_month_income"], first_day,
                                                            d(state.get("social_paid_previous_month", "0"))))
        if "social" in zus_this_month and "health" in zus_this_month:
            zus_this_month["total"] = str(d(zus_this_month["social"]) + d(zus_this_month["health"]))
    deadlines = {
        "pit_and_zus": calendar_pl.monthly_deadline(next_month.year, next_month.month, 20).isoformat(),
        "jpk_vat_ue": calendar_pl.monthly_deadline(next_month.year, next_month.month, 25).isoformat(),
    }
    blocked = rulebook.not_verified(rulebook.close_rules(year, month))
    counter = None
    if state.get("revenue_ytd_before") is not None:
        counter = thresholds.revenue_status(d(state["revenue_ytd_before"]) + revenue, year, state.get("days_in_business"))
    return {
        "period": state["period"], "mode": "final" if final else "draft",
        "revenue": str(revenue), "costs": str(cost), "depreciation": str(depreciation),
        "income": str(income), "cumulative_income": str(cumulative),
        "pit_advance_without_social_deduction": str(without.advance_due),
        "pit_advance_with_social_deduction": str(with_social.advance_due),
        "health_contribution_next_month": str(health_next),
        "health_basis": health_basis,
        "vat": {k: str(v) for k, v in sorted(declaration.fields.items())},
        "vat_to_pay": str(declaration.to_pay), "vat_carry_forward": str(declaration.carry_forward),
        "vat_ue": [{**x, "net_pln": str(x["net_pln"])} for x in declaration.vat_ue],
        "deadlines": deadlines,
        "defaults_used": defaults_used, "vat_carryover_source": state.get("vat_carryover_source"),
        "rulebook": {"draft": bool(blocked), "not_verified": [f"{r['rule']} {r['year']}: {r['status']}" for r in blocked]},
        **({"revenue_counter": counter} if counter is not None else {}),
        **({"zus_this_month": zus_this_month} if zus_this_month is not None else {}),
        **({"counterparty_checks": gaps} if gaps is not None else {}),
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
    ap.add_argument("--ksef-pull", help="KSeF pull manifest (default: ksef-pull-<period>.json next to the register)")
    ap.add_argument("--checks", help="counterparty evidence (default: checks/counterparty-checks-<period>.json next to the register)")
    a = ap.parse_args(argv)
    from .counterparty_check import checks_path, load
    register = json.loads(Path(a.register).read_text(encoding="utf-8"))
    state = yaml.safe_load(Path(a.state).read_text(encoding="utf-8"))
    result = close_month(register, state, checks=load(a.checks or checks_path(Path(a.register).parent, state["period"])))
    if ksef_pull.required(state["period"]):
        where = Path(a.ksef_pull) if a.ksef_pull else ksef_pull.manifest_path(Path(a.register).parent, state["period"])
        result["ksef_pull"] = ksef_pull.compare(ksef_pull.load_manifest(where), register, state["period"])
    if a.out:
        Path(a.out).write_text(json.dumps(result, ensure_ascii=False, indent=1), encoding="utf-8")
    if a.jpk_input:
        Path(a.jpk_input).write_text(json.dumps(result["jpk_input"], ensure_ascii=False, indent=1), encoding="utf-8")
    keys = ("period", "income", "cumulative_income", "pit_advance_without_social_deduction",
            "pit_advance_with_social_deduction", "health_contribution_next_month", "vat_to_pay", "vat_carry_forward")
    sys.stdout.reconfigure(encoding="utf-8")
    for k in keys:
        print(f"{k}: {result[k]}")
    if "revenue_counter" in result:
        print("revenue_counter:", result["revenue_counter"])
    if result["rulebook"]["draft"]:
        print("DRAFT, rules not verified:", "; ".join(result["rulebook"]["not_verified"]))
    for key in result["defaults_used"]:
        print("DRAFT, default used:", key)
    for line in (result.get("ksef_pull") or {}).get("problems", []):
        print("DRAFT,", line)
    for line in (result.get("ksef_pull") or {}).get("warnings", []):
        print("CHECK,", line)
    for line in (result.get("counterparty_checks") or {}).get("problems", []):
        print("DRAFT, check missing:", line)
    for line in (result.get("counterparty_checks") or {}).get("warnings", []):
        print("CHECK,", line)
    print("deadlines:", result["deadlines"])
    return 0


if __name__ == "__main__":
    sys.exit(main())
