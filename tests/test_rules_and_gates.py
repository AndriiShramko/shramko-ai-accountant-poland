"""Rulebook 2027, interest history and thresholds, cumulative health base, revenue counter,
Mały ZUS Plus base, the `verified` gate of the final close and the VAT rate from the rules.
Synthetic numbers only."""
import importlib.util
import json
from datetime import date
from decimal import Decimal as D
from pathlib import Path

import pytest
import yaml

from shramko_ksiegowy import interest, ledger as L, pit, rulebook, rules, thresholds, zus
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


def test_the_limit_of_selling_without_a_business_is_counted_from_the_minimum_wage():
    """Prawo przedsiębiorców art. 5 ust. 1: 225 % of the monthly minimum wage, in a quarter and not in a month."""
    rule = {r["rule_id"]: r for r in rules.law_rules()}["unregistered.limit_share"]
    limit = D(rulebook.load(2027)["unregistered"]["quarter_limit"])
    assert limit == rulebook.minimum_wage(date(2027, 1, 1)) * rule["value"] / 100 == D("11137.50")
    assert "w żadnym kwartale 225 %" in rule["quote"] and rule["unit"] == "percent"


def test_scale_2027_is_the_scale_in_force():
    """The act with a new scale (print 3293) was vetoed on 22.11.2026: PIT art. 27 ust. 1 stays for 2027."""
    skala, before = (rulebook.load(y)["pit"]["skala"] for y in (2027, 2026))
    assert skala["status"] == "verified" and "pending_change" not in skala
    assert (skala["brackets"], skala["tax_reducing_amount"]) == (before["brackets"], before["tax_reducing_amount"])
    assert "do 120 000 12 % minus kwota zmniejszająca podatek 3600 zł" in skala["quote"]
    assert pit.tax_on_scale(D("130000"), 2027) == pit.tax_on_scale(D("130000"), 2026) == D("14000.00")


def test_social_2027_at_the_full_base():
    s = zus.social("6019.80", date(2027, 3, 1))
    assert s.total == D("2052.15")


def test_health_minimum_2027_changes_on_1_february():
    assert zus.health_skala("0", date(2027, 1, 15)) == D("432.54")
    assert zus.health_skala("0", date(2027, 2, 1)) == D("445.50")


@pytest.mark.regression
def test_close_of_december_needs_the_next_year_file():
    """FileNotFoundError on close_month for 2026-12."""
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
    """LookupError for days before 5.03.2026."""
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
    """Invented: 720.00 monthly, 450.00 cumulative."""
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
    assert r["rulebook"]["not_verified"] == ["zus.social_rates_percent.fundusz_pracy 2027: pending"]
    led.import_register([revenue_doc(day="2027-01-04")], period, state=state)
    pulled(led.home, period)
    led.run_close(period)
    with pytest.raises(L.LedgerError, match="not verified: zus.social_rates_percent.fundusz_pracy 2027"):
        led.run_close(period, final=True)
    assert led.status(period) != "closed"


def test_the_monthly_zus_amounts_of_the_year_file_are_what_the_engine_counts():
    """zus.monthly is for people who read the base without the engine: it must not drift from it."""
    monthly = rulebook.load(2027)["zus"]["monthly"]
    share = rulebook.load(2027)["zus"]["preferential_base_share_of_minimum_wage"]
    for on in (date(2027, 1, 1), date(2027, 4, 1)):
        base = {"full": zus.standard_base(on), "preferential": rulebook.minimum_wage(on) * D(share)}
        for kind, amount in base.items():
            assert D(monthly[f"{kind}_base"]) == amount
            for tail, sickness in (("", False), ("_with_sickness", True)):
                row = rulebook.entry_on(monthly[f"{kind}_social{tail}"], on)
                s = zus.social(amount, on, chorobowe=sickness)
                assert D(row["value"]) == s.deductible, (kind, tail, on)
                # with the accident rate that is not published yet the amount is not published either
                accident = rulebook.entry_on(rulebook.load(2027)["zus"]["social_rates_percent"]["wypadkowe"], on)
                assert row.get("status", "verified") == accident.get("status", "verified")
    for on in (date(2027, 1, 1), date(2027, 2, 1)):
        assert D(rulebook.value_on(monthly["health_skala_minimum"], on)) == zus.health_skala(0, on)


def test_a_rate_that_changes_within_the_year_is_read_by_its_day(monkeypatch):
    rows = rulebook.load(2027)["zus"]["social_rates_percent"]["wypadkowe"]
    monkeypatch.setitem(rows[1], "value", "2.00")
    march, april = (zus.social(D("6000"), date(2027, m, 1)).wypadkowe for m in (3, 4))
    assert (march, april) == (D("100.20"), D("120.00"))
    assert "zus.social_rates_percent.wypadkowe" in {r["rule"] for r in rulebook.not_verified(rulebook.close_rules(2027, 4))}
    assert "zus.social_rates_percent.wypadkowe" not in {r["rule"] for r in rulebook.not_verified(rulebook.close_rules(2027, 3))}


@pytest.mark.regression
def test_negative_control_an_unverified_rule_blocks_a_period_that_was_allowed(led, monkeypatch):
    """The skills promised this gate, the code had none."""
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
    """0.23 was written into close.py."""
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


def test_de_minimis_window_is_three_years_before_the_application():
    # Relief from ZUS or the tax office as de minimis aid: the papers cover 3 years back from the day
    # of the application, not calendar years, and no relief is granted until they arrive. One rule for both offices.
    law = yaml.safe_load((ROOT / "rulebook" / "pl" / "law.yaml").read_text(encoding="utf-8"))
    rules_by_id = {r["rule_id"]: r for r in law["rules"]}
    rule = rules_by_id["pomoc.de_minimis_papers"]
    assert (rule["value"], rule["unit"], str(rule["effective_to"])) == (3, "years", "2027-12-31")
    assert "art. 37 ust. 1 i 7" in rule["source"] and "poz. 500" in rule["source"] and "art. 67b § 1" in rule["source"]
    assert "3 lat poprzedzających dzień złożenia wniosku" in rule["quote"]
    assert "pomoc nie może być udzielona" in rule["quote"]
    assert [i for i, r in rules_by_id.items() if "3 lat poprzedzających dzień złożenia wniosku" in r.get("quote", "")] == ["pomoc.de_minimis_papers"]


# ---------------------------------------------------------------- watcher

def detector():
    spec = importlib.util.spec_from_file_location("detect_changes", ROOT / "scripts" / "watch" / "detect_changes.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.mark.regression
def test_watch_sources_follow_the_calendar():
    """The year 2026 was written into the two ELI URLs."""
    module = detector()
    sources = yaml.safe_load(module.SOURCES.read_text(encoding="utf-8"))["sources"]
    by_year = {s["id"]: s["url"] for s in sources if "{year}" in s["url"]}
    assert set(by_year) >= {"eli-du", "eli-mp"}
    assert not [s["url"] for s in sources if "/2026" in s["url"]]
    assert module.resolve_url(by_year["eli-du"], date(2027, 1, 2)).endswith("/DU/2027")


BUDGET_ACT = "Ustawa budżetowa na rok 2027 z dnia 18 grudnia 2026 r."
ACCIDENT_RATE = ("Rozporządzenie Ministra Rodziny, Pracy i Polityki Społecznej w sprawie różnicowania stopy procentowej składki na ubezpieczenie "
                 "społeczne z tytułu wypadków przy pracy i chorób zawodowych w zależności od zagrożeń zawodowych i ich skutków")
NOT_OURS = ["Rozporządzenie Ministra Finansów i Gospodarki zmieniające rozporządzenie w sprawie sprawozdawczości budżetowej",
            "Rozporządzenie w sprawie środków zakładowego funduszu świadczeń socjalnych dla pracowników zatrudnionych w jednostkach sfery budżetowej",
            "Rozporządzenie w sprawie badania wypadków kolejowych"]


@pytest.fixture
def watch(tmp_path, monkeypatch):
    """run(day, pages) -> {source id: new items} of that morning. A page that `pages` does not name is empty."""
    module = detector()
    empty = {"json": '{"items": []}', "rss": "<rss/>", "atom": "<feed/>", "html": '<div id="main-content"></div>'}
    kinds = {s["url"]: s["kind"] for s in yaml.safe_load(module.SOURCES.read_text(encoding="utf-8"))["sources"]}

    def run(day, pages):
        monkeypatch.setattr(module, "date", type("Day", (date,), {"today": classmethod(lambda cls: day)}))
        monkeypatch.setattr(module, "fetch", lambda url: next((body for end, body in pages.items() if url.endswith(end)), empty[kinds.get(url, "json")]))
        assert module.main(["--ledger", str(tmp_path)]) == 0
        report = tmp_path / "watch" / f"changes-{day}.json"
        found = json.loads(report.read_text(encoding="utf-8")) if report.exists() else {"changes": [], "errors": []}
        assert not found["errors"]
        return {c["id"]: c["new_items"] for c in found["changes"]}
    return run


def acts(*titles):
    return json.dumps({"items": [{"ELI": f"DU/{i}", "title": title} for i, title in enumerate(titles)]})


@pytest.mark.regression
def test_the_watch_catches_the_budget_act_and_the_accident_rate_and_no_flood(watch):
    """Neither title held a keyword: the regulation of 23.12.2026 with the accident rates passed unnoticed."""
    assert "eli-du" not in watch(date(2027, 2, 2), {"/DU/2027": acts()})
    new = watch(date(2027, 2, 3), {"/DU/2027": acts(BUDGET_ACT, ACCIDENT_RATE, *NOT_OURS)})["eli-du"]
    assert [title for title in (BUDGET_ACT, ACCIDENT_RATE) if any(title in row for row in new)] == [BUDGET_ACT, ACCIDENT_RATE]
    assert len(new) == 2, new


@pytest.mark.regression
def test_an_act_published_after_the_last_run_of_the_year_is_seen_in_january(watch):
    tax = "Ustawa o zmianie ustawy o podatku dochodowym od osób fizycznych"
    watch(date(2026, 12, 31), {"/DU/2026": acts()})
    assert tax in watch(date(2027, 1, 1), {"/DU/2026": acts(tax)})["eli-du"][0]


def zus_page(year, amount):
    menu = "".join(f"<li>Menu entry number {i} of the site of the institution</li>\n" for i in range(600))
    return (f'<ul>{menu}</ul><div id="main-content" class="x">\n<h1>Informacja o wysokości składek na ubezpieczenia społeczne w {year} r.</h1>\n'
            f"<td>{amount} zł</td>\n</div>")


@pytest.mark.regression
def test_the_watch_reads_the_new_zus_table_the_next_morning(watch):
    """The page was read on the first day of a month only, and of its 1 000 lines only the first 400: the menus."""
    page = "wysokosc-skladek-na-ubezpieczenia-spoleczne"
    watch(date(2027, 1, 1), {page: zus_page(2026, "1000,00")})
    new = watch(date(2027, 1, 13), {page: zus_page(2027, "2000,00")})["zus-rates-page"]
    assert any("społeczne w 2027 r." in row for row in new) and "2000,00 zł" in new and len(new) == 2


@pytest.mark.regression
def test_lines_kept_by_an_older_watch_are_not_new(watch, tmp_path):
    """The state of the older version holds the lines with zero-width spaces: 59 of the 106 lines of the JPK page came as new, and a report keeps 50.
    The rows of the acts hold empty fields, two spaces in a row, and must stay known as they are."""
    lines = [f"Struktura logiczna JPK numer {i} obowiązuje w tym roku" for i in range(60)]
    page = "".join(f"<p>{line}</p>\n" for line in lines)
    pages = {"/struktury-jpk": page, "/DU/2027": acts("Ustawa o zmianie ustawy o podatku dochodowym od osób fizycznych")}
    watch(date(2027, 2, 1), pages)
    path = tmp_path / "watch" / "state.json"
    state = json.loads(path.read_text(encoding="utf-8"))
    assert len(state["jpk-structures"]["items"]) == 60 and "  " in state["eli-du"]["items"][0]
    state["jpk-structures"]["items"] = [f"\u200b{line} \u200b".replace(" numer ", "\u200b numer \u200b") for line in lines]
    path.write_text(json.dumps(state), encoding="utf-8")
    new = "Struktura logiczna JPK_V7M(4) obowiązuje od następnego roku"
    assert watch(date(2027, 2, 8), pages | {"/struktury-jpk": f"{page}<p>{new}</p>"}) == {"jpk-structures": [new]}


def test_a_page_without_its_own_text_is_an_error_and_not_a_silence():
    with pytest.raises(ValueError, match="main-content"):
        detector().items_of("html", "<p>moved</p>", 'id="main-content"')


@pytest.mark.regression
def test_the_days_of_the_zus_table_are_reported_once(watch):
    assert "watch-items" not in watch(date(2027, 1, 10), {})
    assert watch(date(2027, 1, 12), {})["watch-items"] == ["zus-table-2027/2027-01-11: the check is due"]
    assert "watch-items" not in watch(date(2027, 1, 13), {})
    assert watch(date(2027, 4, 1), {})["watch-items"] == ["zus-table-2027/2027-04-01: the check is due"]
