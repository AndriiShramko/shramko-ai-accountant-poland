"""Monthly close on a synthetic month (PLN only, so no network)."""
import json
from decimal import Decimal as D

import pytest

from shramko_ksiegowy import close as C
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


@pytest.mark.regression
def test_final_close_refuses_silent_defaults():
    bare = {"period": "2026-09", "cumulative_income_before": "0", "zus_social_base": "3000.00"}
    with pytest.raises(ValueError) as e:
        close_month(REGISTER, bare, final=True)
    for key in ("vat_carryover", "vat_carryover_source", "depreciation_month", "advances_due_before", "zus_chorobowe"):
        assert key in str(e.value)
    draft = close_month(REGISTER, bare)
    assert draft["mode"] == "draft"
    assert draft["defaults_used"] == ["vat_carryover", "depreciation_month", "advances_due_before", "zus_chorobowe"]
    given = dict(bare, vat_carryover="0", vat_carryover_source="assumed 0: first VAT month of a test business",
                 depreciation_month="0", advances_due_before="0", zus_chorobowe=False)
    r = close_month(REGISTER, given, final=True)
    assert r["mode"] == "final" and r["defaults_used"] == []


@pytest.mark.regression
def test_draft_close_prints_the_defaults_it_used(tmp_path, capsys):
    reg, st = tmp_path / "register.json", tmp_path / "state.yaml"
    reg.write_text(json.dumps(REGISTER), encoding="utf-8")
    st.write_text("period: '2026-09'\ncumulative_income_before: '0'\n", encoding="utf-8")
    assert C.main(["--register", str(reg), "--state", str(st)]) == 0
    out = capsys.readouterr().out
    assert "DRAFT, default used: vat_carryover" in out and "DRAFT, default used: advances_due_before" in out


@pytest.mark.regression
def test_vat_that_is_not_deducted_is_part_of_the_pit_cost():
    doc = {"number": "K/9", "issue_date": "2026-09-08", "currency": "PLN", "net": "100.00", "vat": "23.00",
           "pit": "cost", "vat_treatment": "no_deduction"}
    assert close_month([doc], STATE)["costs"] == "123.00"
    assert close_month([dict(doc, vat_treatment=None)], STATE)["costs"] == "123.00"
    assert close_month([dict(doc, vat_treatment="other")], STATE)["costs"] == "100.00"
    assert close_month([dict(doc, vat_treatment="other", deductible=False)], STATE)["costs"] == "123.00"
    with pytest.raises(ValueError, match="deductible is true"):
        close_month([dict(doc, deductible=True)], STATE)


@pytest.mark.regression
def test_accommodation_and_catering_vat_is_never_deducted():
    hotel = {"number": "H/1", "issue_date": "2026-09-12", "currency": "PLN", "net": "400.00", "vat": "32.00",
             "pit": "cost", "vat_treatment": "other", "cost_category": "accommodation"}
    for doc in (hotel, dict(hotel, cost_category="catering")):
        with pytest.raises(ValueError, match="art. 88 ust. 1 pkt 4"):
            close_month([doc], STATE)
    r = close_month([dict(hotel, vat_treatment="no_deduction")], STATE)
    assert r["costs"] == "432.00" and r["jpk_input"]["purchases"] == [] and "P_43" not in r["vat"]
    resale = close_month([dict(hotel, no_deduction_exception="accommodation_resale")], STATE)
    assert resale["vat"]["P_43"] == "32"
    with pytest.raises(ValueError, match="applies to"):
        close_month([dict(hotel, no_deduction_exception="passenger_meals")], STATE)
    with pytest.raises(ValueError, match="cost_category must be one of"):
        close_month([dict(hotel, cost_category="hotel")], STATE)


@pytest.mark.regression
def test_eu_lines_need_a_well_formed_eu_vat_id():
    sale = {"number": "E/1", "issue_date": "2026-09-02", "currency": "PLN", "net": "500.00", "vat": "0",
            "pit": "revenue", "vat_treatment": "services_eu_28b", "counterparty_country": "DE"}
    for bad in (None, "", "123456789", "DE12", "PL1234563218", "US123456789"):
        with pytest.raises(ValueError, match="EU VAT ID"):
            close_month([dict(sale, counterparty_vat_id=bad)], STATE)
    with pytest.raises(ValueError, match="does not match counterparty_country DE"):
        close_month([dict(sale, counterparty_vat_id="FR12345678901")], STATE)
    r = close_month([dict(sale, counterparty_vat_id="DE 123 456 789")], STATE)
    assert len(r["vat_ue"]) == 1
    greek = dict(sale, counterparty_country="GR", counterparty_vat_id="EL123456789")
    assert len(close_month([greek], STATE)["vat_ue"]) == 1
