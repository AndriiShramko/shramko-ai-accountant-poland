"""Monthly close on a synthetic month (PLN only, so no network)."""
from decimal import Decimal as D

from shramko_ksiegowy.close import close_month

REGISTER = [
    {"number": "S/1", "issue_date": "2026-09-04", "currency": "PLN", "net": "10000.00", "vat": "2300.00",
     "pit": "revenue", "vat_treatment": "domestic_23", "counterparty_name": "Klient Testowy", "ksef_number": None},
    {"number": "K/1", "issue_date": "2026-09-08", "currency": "PLN", "net": "1000.00", "vat": "230.00",
     "pit": "cost", "vat_treatment": "other"},
    {"number": "K/2", "issue_date": "2026-09-09", "currency": "PLN", "net": "100.00", "vat": "23.00",
     "pit": "cost", "vat_treatment": "other", "deductible": False},
    {"number": "P/1", "issue_date": "2026-09-10", "currency": "PLN", "net": "500.00", "vat": "115.00",
     "pit": "exclude", "vat_treatment": "not_vat"},
]
STATE = {"period": "2026-09", "cumulative_income_before": "40000", "advances_due_before": "1200",
         "social_deduction": "1000", "depreciation_month": "500", "vat_carryover": "100",
         "social_paid_this_month": "0"}


def test_close_month_numbers():
    r = close_month(REGISTER, STATE)
    # costs: 1000 net (deductible) + 123 gross (non-deductible VAT) ; depreciation 500
    assert r["income"] == "8377.00"
    assert r["cumulative_income"] == "48377.00"
    # 0.12 x 48377 - 3600 = 2205.24 -> 2205 ; minus 1200 due before
    assert r["pit_advance_without_social_deduction"] == "1005"
    # base 47377 -> 2085.24 -> 2085 - 1200
    assert r["pit_advance_with_social_deduction"] == "885"
    assert r["health_contribution_next_month"] == "753.93"       # 9% x 8377.00
    assert r["vat"]["P_38"] == "2300" and r["vat"]["P_48"] == "330"   # 100 carry + 230 input
    assert r["vat_to_pay"] == "1970"
    assert r["deadlines"] == {"pit_and_zus": "2026-10-20", "jpk_vat_ue": "2026-10-26"}


def test_jpk_input_shape():
    r = close_month(REGISTER, STATE)
    j = r["jpk_input"]
    assert [s["number"] for s in j["sales"]] == ["S/1"]
    assert [p["number"] for p in j["purchases"]] == ["K/1", "K/2"]
    assert j["purchases"][1]["deductible"] is False


def test_import_of_services_with_zero_vat_on_invoice():
    """Reverse charge: the foreign invoice says VAT 0.00 (a truthy string) — output and input VAT are 23 % of net."""
    reg = [{"number": "IMP/1", "issue_date": "2026-09-12", "currency": "PLN", "net": "100.00", "vat": "0.00",
            "pit": "cost", "vat_treatment": "import_services_non_eu"},
           {"number": "IMP/2", "issue_date": "2026-09-12", "currency": "PLN", "net": "200.00",
            "pit": "cost", "vat_treatment": "import_services_eu_28b"}]
    r = close_month(reg, dict(STATE, vat_carryover="0"))
    assert [p["vat_pln"] for p in r["jpk_input"]["purchases"]] == ["23.00", "46.00"]
    assert r["vat_to_pay"] == "0"
