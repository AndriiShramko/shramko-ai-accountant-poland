"""Rulebook 2027, interest history and thresholds, cumulative health base, revenue counter,
Mały ZUS Plus base, the `verified` gate of the final close and the VAT rate from the rules.
Synthetic numbers only."""
import importlib.util
from datetime import date
from decimal import Decimal as D
from pathlib import Path

import pytest
import yaml

from shramko_ksiegowy import interest, ledger as L, pit, rulebook, thresholds, zus
from shramko_ksiegowy.close import close_month
from tests.ksef_helpers import pulled

ROOT = Path(__file__).resolve().parent.parent
STATE = {"period": "2026-09", "cumulative_income_before": "0", "advances_due_before": "0",
         "social_deduction": "0", "depreciation_month": "0", "vat_carryover": "0",
         "vat_carryover_source": "assumed 0: synthetic test"}


def revenue_doc(net="8000.00", number="S/1", day="2026-09-04"):
    return {"number": number, "issue_date": day, "currency": "PLN", "net": net, "vat": "0.00",
            "pit": "revenue", "vat_treatment": "services_outside_pl"}


@pytest.fixture
def led(tmp_path, monkeypatch):
    monkeypatch.setenv("SHRAMKO_KSIEGOWY_CONFIG", str(tmp_path / "no-config.yaml"))
    monkeypatch.delenv("SHRAMKO_LEDGER_HOME", raising=False)
    with L.Ledger(tmp_path / "ledger", write=True) as x:
        yield x


# ---------------------------------------------------------------- rulebook 2027

def test_rulebook_2027_published_values():
    assert rulebook.minimum_wage(date(2027, 1, 1)) == D("4950.00")
    assert rulebook.forecast_average_wage(date(2027, 1, 1)) == D("10033.00")
    assert rulebook.load(2027)["zus"]["annual_base_limit"] == "300990.00"
    assert D(rulebook.load(2027)["zus"]["annual_base_limit"]) == 30 * rulebook.forecast_average_wage(date(2027, 1, 1))


def test_scale_2027_is_pending_and_the_engine_keeps_the_scale_in_force():
    skala = rulebook.load(2027)["pit"]["skala"]
    assert skala["status"] == "pending"
    assert pit.tax_on_scale(D("130000"), 2027) == pit.tax_on_scale(D("130000"), 2026) == D("14000.00")
    # the bill stays on record and the engine could carry its three brackets
    assert [b["up_to"] for b in skala["pending_change"]["brackets"]] == ["130000", "150000", None]


def test_social_2027_at_the_full_base():
    s = zus.social("6019.80", date(2027, 3, 1))
    assert s.total == D("2052.15")


def test_health_minimum_2027_changes_on_1_february():
    assert zus.health_skala("0", date(2027, 1, 15)) == D("432.54")
    assert zus.health_skala("0", date(2027, 2, 1)) == D("445.50")


@pytest.mark.regression
def test_close_of_december_needs_the_next_year_file():
    """Audit 06.11: FileNotFoundError on close_month for 2026-12."""
    r = close_month([revenue_doc(day="2026-12-04")], dict(STATE, period="2026-12"))
    assert r["health_contribution_next_month"] == "720.00"
    assert r["deadlines"] == {"pit_and_zus": "2027-01-20", "jpk_vat_ue": "2027-01-25"}


# ---------------------------------------------------------------- interest

def test_interest_rate_history_from_the_zus_table():
    assert rulebook.interest_rate(date(2020, 6, 1)) == D("8.00")
    assert rulebook.interest_rate(date(2023, 1, 1)) == D("16.50")
    assert rulebook.interest_rate(date(2025, 12, 3)) == D("11.50")
    assert rulebook.interest_rate(date(2026, 3, 4)) == D("11.00")
    assert rulebook.interest_rate(date(2026, 3, 5)) == D("10.50")


@pytest.mark.regression
def test_interest_across_a_rate_change():
    """Audit 06.11: LookupError for days before 5.03.2026."""
    # 12 days at 11 % (21.02–4.03), 6 days at 10.5 % (5–10.03): 19500 / 365 = 53.42
    assert interest.late_interest("10000", date(2026, 2, 20), date(2026, 3, 10)) == D("53")


@pytest.mark.regression
def test_payment_in_the_next_year_does_not_crash():
    assert interest.late_interest("10000", date(2026, 12, 21), date(2027, 1, 20)) == D("86")


def test_thresholds_are_separate_for_tax_and_zus():
    assert interest.not_charged_up_to("tax", date(2026, 10, 26)) == D("8.70")
    assert interest.not_charged_up_to("zus", date(2026, 10, 26)) == D("48.06")
    assert interest.not_charged_up_to("zus", date(2027, 1, 20)) == D("49.50")
    # 6 days of 10.5 % on 10 000: 17 zł, charged for tax, under the 1 % threshold for ZUS
    assert interest.late_interest("10000", date(2026, 10, 20), date(2026, 10, 26)) == D("17")
    assert interest.late_interest("10000", date(2026, 10, 20), date(2026, 10, 26), kind="zus") == D("0")
    # above the threshold the ZUS interest is the full amount
    assert interest.late_interest("10000", date(2026, 4, 20), date(2026, 10, 20), kind="zus") == D("526")
    with pytest.raises(ValueError):
        interest.late_interest("1", date(2026, 1, 1), date(2026, 2, 1), kind="vat")


# ---------------------------------------------------------------- health base

def test_cumulative_base_of_a_month_after_a_loss():
    assert zus.health_base_cumulative("5000", "0", "0", "0").base == D("5000")
    feb = zus.health_base_cumulative("2000", "5000", "0", "0")          # loss of 3000
    assert (feb.established, feb.base) == (D("0"), D("0"))
    mar = zus.health_base_cumulative("10000", "5000", "0", "0")         # 8000 earned, 3000 of the loss left
    assert mar.base == D("5000")


def test_unused_social_contributions_carry_forward():
    jan = zus.health_base_cumulative("500", "0", "1000", "0")
    assert (jan.base, jan.social_deducted) == (D("0"), D("500"))
    feb = zus.health_base_cumulative("5500", jan.established, "2000", jan.social_deducted)
    assert (feb.established, feb.social_deducted, feb.base) == (D("5000"), D("1500"), D("3500"))


@pytest.mark.regression
def test_close_shows_both_methods_and_the_flag_switches():
    """Audit 06.11, synthetic with a loss month: 720.00 monthly, 450.00 cumulative."""
    state = dict(STATE, cumulative_income_before="2000", health_established_before="5000",
                 social_paid_ytd="0", social_deducted_before="0")
    r = close_month([revenue_doc()], state)
    assert r["health_contribution_next_month"] == "720.00"
    assert r["health_basis"]["method"] == "monthly" and r["health_basis"]["cumulative"] == "450.00"
    assert r["health_basis"]["open_question"] == "OQ-HEALTH-LOSS"
    r = close_month([revenue_doc()], dict(state, health_cumulative=True))
    assert r["health_contribution_next_month"] == "450.00"
    assert r["health_basis"]["method"] == "cumulative"
    assert r["health_basis"]["cumulative_basis"]["base"] == "5000.00"


def test_flag_without_data_is_refused():
    with pytest.raises(ValueError, match="health_cumulative"):
        close_month([revenue_doc()], dict(STATE, health_cumulative=True))


def test_previous_month_health_base_wins():
    r = close_month([revenue_doc()], dict(STATE, previous_month_income="10000", previous_month_health_base="6000"))
    assert r["zus_this_month"]["health"] == "540.00"


def test_open_question_is_on_record():
    law = yaml.safe_load((ROOT / "rulebook" / "pl" / "law.yaml").read_text(encoding="utf-8"))
    assert "OQ-HEALTH-LOSS" in {q["id"] for q in law["open_questions"]}


# ---------------------------------------------------------------- revenue counter

@pytest.mark.parametrize("revenue,level,over", [
    ("99999.99", "ok", False), ("100000.00", "warn", False), ("119999.99", "warn", False),
    ("120000.00", "limit", False), ("120000.01", "limit", True)])
def test_revenue_levels(revenue, level, over):
    s = thresholds.revenue_status(revenue, 2026)
    assert (s["level"], s["over"]) == (level, over)


def test_revenue_limit_shrinks_with_days_in_business():
    assert thresholds.revenue_limit(2026, 183) == D("60164.38")
    s = thresholds.revenue_status("60000", 2026, days_in_business=183)
    assert (s["level"], s["limit"], s["warn_at"]) == ("warn", "60164.38", "50136.99")


def test_close_counts_revenue_of_the_year():
    r = close_month([revenue_doc()], dict(STATE, revenue_ytd_before="95000.00"))
    assert r["revenue_counter"]["revenue_ytd"] == "103000.00"
    assert r["revenue_counter"]["level"] == "warn"
    assert "revenue_counter" not in close_month([revenue_doc()], STATE)


def test_ledger_revenue_of_the_year(led):
    state = dict(STATE, revenue_ytd_before="80000.00")
    led.import_register([revenue_doc("9000.00")], "2026-09", state=state)
    led.run_close("2026-09")
    led.import_register([revenue_doc("15000.00", day="2026-11-04")], "2026-11",
                        state=dict(STATE, period="2026-11"))
    led.run_close("2026-11")
    r = led.revenue_ytd(2026)
    assert r["revenue_ytd"] == "104000.00" and r["level"] == "warn"
    assert r["missing"] == ["2026-10"] and r["covered_through"] == "2026-11"


def test_counterparty_history_for_the_classifier(led):
    doc = dict(revenue_doc(), counterparty_name="Klient Testowy", gtu="GTU_12")
    led.import_register([doc], "2026-09", state=STATE)
    led.import_register([dict(doc, number="S/2", day="2026-10-02")], "2026-10", state=dict(STATE, period="2026-10"))
    rows = led.counterparty_history("klient")
    assert [r["period"] for r in rows] == ["2026-10", "2026-09"]
    assert rows[0]["vat_treatment"] == "services_outside_pl" and rows[0]["gtu"] == "GTU_12"
    assert led.counterparty_history("nobody") == []


# ---------------------------------------------------------------- the verified gate

def test_rules_of_a_close_cover_the_next_month_file():
    rules = rulebook.close_rules(2026, 12)
    assert {(r["rule"], r["year"]) for r in rules} >= {("pit.skala", 2026), ("zus.health.skala.minimum_base", 2027)}
    assert not rulebook.not_verified(rules)


def test_draft_is_marked_and_final_is_refused_for_pending_rules(led):
    period = "2027-01"
    state = dict(STATE, period=period)
    r = close_month([revenue_doc(day="2027-01-04")], state)
    assert r["rulebook"]["draft"] is True
    assert "pit.skala 2027: pending" in r["rulebook"]["not_verified"]
    led.import_register([revenue_doc(day="2027-01-04")], period, state=state)
    pulled(led.home, period)
    led.run_close(period)
    with pytest.raises(L.LedgerError, match="not verified: pit.skala 2027"):
        led.run_close(period, final=True)
    assert led.status(period) != "closed"


@pytest.mark.regression
def test_negative_control_an_unverified_rule_blocks_a_period_that_was_allowed(led, monkeypatch):
    """Audit 06.11: the skills promised this gate, the code had none."""
    led.import_register([revenue_doc()], "2026-09", state=STATE)
    pulled(led.home, "2026-09")
    assert close_month([revenue_doc()], STATE)["rulebook"] == {"draft": False, "not_verified": []}
    monkeypatch.setitem(rulebook.load(2026)["vat"], "status", "unverified")
    with pytest.raises(L.LedgerError, match="vat 2026"):
        led.run_close("2026-09", final=True)
    monkeypatch.undo()
    led.run_close("2026-09", final=True)
    assert led.status("2026-09") == "closed"


# ---------------------------------------------------------------- VAT rate

@pytest.mark.regression
def test_reverse_charge_reads_the_rate_from_the_rules(monkeypatch):
    """Audit 06.11: 0.23 was written into close.py."""
    doc = {"number": "IMP/1", "issue_date": "2026-09-12", "currency": "PLN", "net": "100.00", "vat": "0.00",
           "pit": "cost", "vat_treatment": "import_services_non_eu"}
    assert close_month([doc], STATE)["jpk_input"]["purchases"][0]["vat_pln"] == "23.00"
    monkeypatch.setitem(rulebook.load(2026)["vat"], "standard_rate_percent", "25")
    assert close_month([doc], STATE)["jpk_input"]["purchases"][0]["vat_pln"] == "25.00"


def test_exempt_import_of_services_stays_zero():
    doc = {"number": "IMP/2", "issue_date": "2026-09-12", "currency": "PLN", "net": "100.00", "vat": "0.00",
           "pit": "cost", "vat_treatment": "import_services_non_eu", "exempt_reverse_charge": True}
    assert close_month([doc], STATE)["jpk_input"]["purchases"][0]["vat_pln"] == "0.00"


# ---------------------------------------------------------------- Mały ZUS Plus base

def test_mzp_base_formula():
    # 60000 / 365 x 30 = 4931.51; x 0.5 = 2465.76
    assert zus.mzp_base("60000", 365, 2027) == D("2465.76")
    assert zus.mzp_base("58000", 365, 2027, social_in_costs="2000") == D("2465.76")


def test_mzp_base_floor_and_ceiling():
    assert zus.mzp_base("1000", 365, 2027) == D("1485.00")        # 30 % of 4950
    assert zus.mzp_base("-5000", 365, 2027) == D("1485.00")
    assert zus.mzp_base("600000", 365, 2027) == D("6019.80")      # 60 % of 10033


# ---------------------------------------------------------------- watcher

def detector():
    spec = importlib.util.spec_from_file_location("detect_changes", ROOT / "scripts" / "watch" / "detect_changes.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.mark.regression
def test_watch_sources_follow_the_calendar():
    """Audit 06.11: the year 2026 was written into the two ELI URLs."""
    module = detector()
    sources = yaml.safe_load(module.SOURCES.read_text(encoding="utf-8"))["sources"]
    by_year = {s["id"]: s["url"] for s in sources if "{year}" in s["url"]}
    assert set(by_year) >= {"eli-du", "eli-mp"}
    assert not [s["url"] for s in sources if "/2026" in s["url"]]
    assert module.resolve_url(by_year["eli-du"], date(2027, 1, 2)).endswith("/DU/2027")
