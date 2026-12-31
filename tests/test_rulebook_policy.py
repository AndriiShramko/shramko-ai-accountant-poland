"""The self-update rule as code (docs/rulebook-policy.md): one truth for numbers,
sourced rules, nothing stale, the next year's file in time."""
import re
from datetime import date, timedelta
from decimal import Decimal, InvalidOperation
from pathlib import Path

import pytest
import yaml

from shramko_ksiegowy import calendar_pl, rulebook, rules

ROOT = Path(__file__).resolve().parent.parent
SKILLS = sorted((ROOT / ".claude" / "skills").glob("*/SKILL.md"))
YEAR_FILES = sorted((ROOT / "rulebook" / "pl").glob("20*.yaml"))
RULE_ID = re.compile(r"`((?:vat|ksef|ordynacja|kks|sus|zdr|pit|kpir|edoreczenia)\.[a-z0-9_.]+)`")
AMOUNT = re.compile(r"(?<![\w.,])(\d{1,3}(?:[ \u00a0]\d{3})+|\d+(?:[.,]\d+)?)\s?(zł|PLN|%)")
FENCE = re.compile(r"^```.*?^```", re.S | re.M)


def walk(node):
    if isinstance(node, dict):
        yield node
        for value in node.values():
            yield from walk(value)
    elif isinstance(node, list):
        for value in node:
            yield from walk(value)


def numbers(node):
    if isinstance(node, dict):
        for value in node.values():
            yield from numbers(value)
    elif isinstance(node, list):
        for value in node:
            yield from numbers(value)
    elif isinstance(node, (int, str)) and not isinstance(node, bool):
        try:
            yield Decimal(str(node).replace(",", "."))
        except InvalidOperation:
            pass


def known_values() -> set:
    values = set()
    for path in YEAR_FILES:
        values |= set(numbers(yaml.safe_load(path.read_text(encoding="utf-8"))))
    values |= set(numbers([r.get("value") for r in rules.law_rules()]))
    return values | {v * 100 for v in values if 0 < v < 1}


def amounts(text: str) -> list:
    return [Decimal(re.sub("[ \u00a0]", "", raw).replace(",", ".")) for raw, _ in AMOUNT.findall(text)]


def body(path) -> str:
    return FENCE.sub(" ", path.read_text(encoding="utf-8").split("---", 2)[2])


def test_the_family_is_found():
    assert len(SKILLS) == 11


@pytest.mark.parametrize("path", SKILLS, ids=lambda p: p.parent.name)
def test_every_amount_and_percent_in_a_skill_is_in_the_rulebook(path):
    known = known_values()
    missing = [v for v in amounts(body(path)) if v not in known]
    assert not missing, f"{path.parent.name}: not in the rulebook: {missing}"


def test_negative_control_an_invented_amount_is_caught():
    found = amounts("pay 123 456 zł, a fine of 999 zł and 77 %, not 15 000\u00a0zł")
    assert found == [Decimal("123456"), Decimal("999"), Decimal("77"), Decimal("15000")]
    assert [v for v in found if v not in known_values()] == [Decimal("123456"), Decimal("999"), Decimal("77")]


@pytest.mark.parametrize("path", SKILLS, ids=lambda p: p.parent.name)
def test_every_cited_rule_exists(path):
    ids = {r["rule_id"] for r in rules.law_rules()}
    unknown = sorted(set(RULE_ID.findall(body(path))) - ids - {"pit.skala"})
    assert not unknown, f"{path.parent.name}: unknown rule ids {unknown}"


def test_used_by_lists_the_skills_that_cite_the_rule():
    cited = {}
    for path in SKILLS:
        for rule_id in RULE_ID.findall(body(path)):
            cited.setdefault(rule_id, set()).add(path.parent.name)
    family = {p.parent.name for p in SKILLS}
    for rule in rules.law_rules():
        listed = set(rule.get("used_by", [])) & family
        assert listed == cited.get(rule["rule_id"], set()), rule["rule_id"]


def test_each_law_rule_has_a_source_and_a_quote_and_is_not_stale():
    book = rules.law()
    for rule in rules.law_rules():
        assert rule["status"] in rulebook.STATUSES
        assert rule.get("source") and (rule.get("quote") or rule.get("kind") == "policy"), rule["rule_id"]
    assert rules.stale(date.today()) == []
    stale_later = rules.stale(date.today() + timedelta(days=rules.MAX_AGE_DAYS + 1))
    assert stale_later, "negative control: a rule older than a year must show up"
    assert book["open_questions"]


PERSONAL = re.compile(r"(?i)\b(?:he|him|his|she|her|hers|my|our|ours|the owner)\b")


def test_the_open_questions_are_anybodys():
    """The rulebook is public: an open question there is one that any JDG could have."""
    questions = rules.law()["open_questions"]
    assert {q["id"] for q in questions} == {"OQ-HEALTH-LOSS", "OQ-CAR-LEASE-BEFORE-2026"}, "a new question: is it one that anybody could have, without a word about the owner?"
    for q in questions:
        assert not PERSONAL.search(" ".join(str(v) for v in q.values())), q["id"]
    assert PERSONAL.search("Only his own invoice") and not PERSONAL.search("Does a loss month lower the health base?")


def test_the_skills_name_only_public_questions_and_no_private_note():
    """By form: an open question named in a skill stands in the rulebook, and a private note is never named by its title or topic."""
    public = {q["id"] for q in rules.law()["open_questions"]}
    for page in (ROOT / ".claude" / "skills").rglob("*.md"):
        text = page.read_text(encoding="utf-8")
        assert set(re.findall(r"\bOQ-[A-Z0-9-]*[A-Z0-9]", text)) <= public, page
        assert not re.search(r"(?i)private notes? (?:about|on|of)\b|\bnotes? «|vault, «", text), page


STORY = re.compile(r"(?i)\bowner:? ?«|\bandri[iyj]\b|\bандр[еі]")
DATED = re.compile(r"^- (?:\*\*)?\d{4}-\d\d|\b\d\d?\.\d\d\.20\d\d\b")


def test_the_lessons_are_general():
    """A lesson is a rule for any JDG: no name, no quote of the owner, no day on which something happened."""
    lessons = [p.parent / "references" / "lessons.md" for p in SKILLS if p.parent.name.startswith("ksiegowy")]
    assert len(lessons) == 11
    for page in lessons:
        lines = page.read_text(encoding="utf-8").splitlines()
        assert lines[2].startswith("Only general lessons") and "the owner's private notes" in lines[2], page
        assert not [n for n, line in enumerate(lines, 1) if STORY.search(line) or DATED.search(line)], f"{page}: a story of the owner"
    assert STORY.search("2030-01-02: Owner: «do it»") and not STORY.search("the owner is called once per site")
    assert DATED.search("- 2030-01: a story") and DATED.search("sent on 02.01.2030") and not DATED.search("- VAT-UE(5), Dz.U. 2020 poz. 1138")


def test_whoever_writes_a_lesson_reads_where_the_story_goes():
    """An agent adds a lesson every week and reads one of these pages first."""
    for page in (*SKILLS, ROOT / "AGENTS.md"):
        told = [line for line in page.read_text(encoding="utf-8").splitlines() if "lessons.md" in line]
        assert told and all("the owner's private notes" in line for line in told), page
        assert "raw lessons" not in "".join(told), page


def test_status_values_and_sources_in_the_year_files():
    for path in YEAR_FILES:
        for node in walk(yaml.safe_load(path.read_text(encoding="utf-8"))):
            if "status" not in node:
                continue
            assert node["status"] in rulebook.STATUSES, path.name
            if node["status"] == "verified":
                assert node.get("source") and node.get("checked"), node
                assert (date.today() - node["checked"]).days <= rules.MAX_AGE_DAYS, node


def test_the_tax_interest_threshold_is_three_fees_of_the_tariff_in_force():
    """Ordynacja art. 54 § 1 pkt 5: the fee stands in the quote of the tariff of Poczta Polska that is in force in that year."""
    for year, first in ((2026, "1.03.2025"), (2027, "1.01.2027")):
        group = rulebook.load(year)["late_payment_interest"]
        fee = Decimal(re.search(r"jako poleconej w wysokości (\d+,\d\d) zł", group["quote"]).group(1).replace(",", "."))
        assert Decimal(group["not_charged_up_to"]) == 3 * fee and group["not_charged_status"] == "verified"
        assert f"Poczty Polskiej od {first}" in group["not_charged_source"] and "poczta-polska.pl/" in group["url"]


def test_the_day_of_the_exchange_rate_and_its_exceptions_are_verified():
    for year in (2026, 2027):
        rates = rulebook.load(year)["exchange_rates"]
        assert all(rates[tax]["status"] == "verified" and "poprzedzając" in rates[tax]["quote"] for tax in ("pit", "vat"))
        assert "before the day of the invoice" in rates["vat"]["rate_day"] and "przed powstaniem obowiązku podatkowego" in rates["vat"]["quote"]
        assert "the taxpayer issues before" in rates["vat"]["rate_day"] and "not for the invoice of a foreign seller in an import of services" in rates["vat"]["rate_day"]
        assert "art. 6 ust. 1c" in rates["pit"]["source"]                              # an exchange loss on ryczałt
        assert "European Central Bank" in rates["vat"]["rate_day"] and "12 months" in rates["vat"]["rate_day"]


def test_interest_rates_are_appended_in_order():
    rows = rulebook.load_file("interest_rates.yaml")["rates_percent"]
    days = [r["effective_from"] for r in rows]
    assert days == sorted(days) and len(set(days)) == len(days)


def test_next_year_file_exists_before_1_december():
    today = date.today()
    needed = today.year + (1 if today.month == 12 else 0)
    assert (ROOT / "rulebook" / "pl" / f"{needed}.yaml").exists()


def test_deadlines_of_november_and_the_early_months_of_next_year():
    rows = calendar_pl.legal_deadlines(date(2026, 11, 7), date(2027, 5, 31), rws_free_month="2026-12")
    by_code = {}
    for row in rows:
        by_code.setdefault(row["code"], []).append(row["date"])
    assert by_code["zus"][0] == date(2026, 11, 20) and by_code["jpk"][0] == date(2026, 11, 25)
    assert date(2027, 2, 22) in by_code["zus"]            # 20 February 2027 is a Saturday
    assert date(2027, 5, 20) in by_code["zus"]
    assert by_code["pit36"] == by_code["jpk_pkpir"] == [date(2027, 4, 30)]
    assert by_code["rws"] == [date(2026, 11, 30)]
    assert by_code["spis"] == [date(2026, 12, 31)]
    ids = {r["rule_id"] for r in rules.law_rules()}
    assert {r["rule_id"] for r in rows} <= ids


def test_no_jpk_pkpir_deadline_before_2027():
    rows = calendar_pl.legal_deadlines(date(2026, 4, 1), date(2026, 4, 30))
    assert "jpk_pkpir" not in {r["code"] for r in rows}


@pytest.mark.regression
def test_the_calendar_has_the_days_of_ryczalt_and_moves_them_off_a_weekend():
    """A person on ryczałt found no day for paying it and none for PIT-28; a person on the scale must see that PIT-28 is not theirs."""
    rows = calendar_pl.legal_deadlines(date(2027, 1, 1), date(2028, 5, 31))
    monthly = {r["period"]: r for r in rows if r["code"] == "pit"}
    assert all("on ryczałt: the ryczałt" in r["what"] and "на ryczałt: сам ryczałt" in r["what_ru"] for r in monthly.values())
    assert monthly["2026-12"]["date"] == date(2027, 1, 20)                                              # December has the common day
    assert date(2027, 2, 20).weekday() == 5 and monthly["2027-01"]["date"] == date(2027, 2, 22)
    assert date(2027, 6, 20).weekday() == 6 and monthly["2027-05"]["date"] == date(2027, 6, 21)
    returns = {r["period"]: r for r in rows if r["code"] == "pit28"}
    assert {p: r["date"] for p, r in returns.items()} == {"2026": date(2027, 4, 30), "2027": date(2028, 5, 2)}     # a Sunday, then the holiday of 1 May
    assert date(2028, 4, 30).weekday() == 6
    assert all(r["rule_id"] == "pit.ryczalt.return_deadline" and "only for those on ryczałt" in r["what"] and "только для тех, кто на ryczałt" in r["what_ru"] for r in returns.values())


@pytest.mark.regression
def test_jpk_st_is_named_only_after_the_exempt_years():
    """Dz.U. 2026 poz. 1695 frees PIT payers from sending the fixed-asset register for 2026-2028; the calendar still named it."""
    def files(year):
        (row,) = [r for r in calendar_pl.legal_deadlines(date(year, 4, 1), date(year, 5, 10)) if r["code"] == "jpk_pkpir"]
        return row["what"], row["what_ru"]
    for year in (2027, 2028, 2029):
        assert files(year) == (f"JPK_PKPIR for {year - 1}", f"JPK_PKPIR за {year - 1}")
    assert files(2030) == ("JPK_PKPIR and JPK_ST for 2029", "JPK_PKPIR и JPK_ST за 2029")


def test_january_has_the_maly_zus_plus_day_and_may_the_refund_only_while_it_is_asked_for():
    """The last day of January is not moved off a Sunday: the day named by the act is the safe one. From 17.09.2027 ZUS refunds unasked."""
    def day(year, month, code):
        return [r["date"] for r in calendar_pl.legal_deadlines(date(year, month, 1), date(year, month, 28 if month == 2 else 31)) if r["code"] == code]
    assert day(2027, 1, "mzp") == [date(2027, 1, 31)] and date(2027, 1, 31).weekday() == 6
    assert day(2027, 5, "zdr_refund") == [date(2027, 5, 31)] and date(2027, 5, 30).weekday() == 6
    assert day(2028, 5, "zdr_refund") == [] and day(2028, 1, "mzp") == [date(2028, 1, 31)]


@pytest.mark.regression
def test_january_has_a_day_for_whoever_loses_maly_zus_plus():
    """SUS art. 36 ust. 14a pkt 1: a change of 1 January has the whole of January; the 7 days of pkt 2 are for the other months.
    The calendar knew only the one who moves in. The day is not moved off a weekend, as in the row beside it: no act read here moves it, so the day the act names is the safe one."""
    for year, weekday in ((2026, 5), (2027, 6), (2028, 0)):                    # a Saturday, a Sunday, a Monday
        rows = {r["code"]: r for r in calendar_pl.legal_deadlines(date(year, 1, 1), date(year, 12, 31)) if r["code"].startswith("mzp")}
        row = rows["mzp_leave"]
        assert row["date"] == rows["mzp"]["date"] == date(year, 1, 31) and row["date"].weekday() == weekday
        assert row["rule_id"] == "sus.mzp.leaving" and row["period"] == str(year)
        assert f"if Mały ZUS Plus ended with {year - 1} (revenue over the limit or the months used up)" in row["what"] and f"закончился с {year - 1} годом" in row["what_ru"]
    quote = {r["rule_id"]: r for r in rules.law_rules()}["sus.mzp.leaving"]["quote"]
    assert quote.index("do końca stycznia") < quote.index("następuje w styczniu tego roku") < quote.index("7 dni od zaistnienia zmiany – w pozostałych przypadkach")


@pytest.mark.regression
def test_an_invoice_of_2026_paid_in_january_still_follows_the_old_white_list_rule():
    """Dz.U. 2026 poz. 1371 art. 3 ust. 2 looks at the day of the invoice; an `effective_to` told people in January that the rule had ended."""
    rule = {r["rule_id"]: r for r in rules.law_rules()}["pit.art22p.white_list_until_2026"]
    assert "effective_to" not in rule and rule["invoices_issued_until"] == date(2026, 12, 31)


def test_the_records_of_december_2026_agree_with_each_other():
    """Dz.U. 2026 poz. 1713, 1745 and 1771: where one rule ends the next one starts, and the days of the acts add up."""
    by_id = {r["rule_id"]: r for r in rules.law_rules()}
    token = by_id["ksef.token_auth_until"]
    assert token["value"] == date(2027, 12, 29) and "29 grudnia 2027 r." in token["quote"]
    assert by_id["ksef.token_made_before_2027"]["value"] == date(2027, 11, 30)
    assert (by_id["ksef.token_days_max"]["value"], by_id["ksef.token_days_default"]["value"]) == (365, 90)
    # the last token of the old kind is made on 30.09.2027 and lives 90 days
    assert date(2027, 9, 30) + timedelta(days=90) == token["value"]
    assert by_id["ksef.penalties_from"]["value"] == by_id["ksef.penalty_max"]["effective_from"] == date(2028, 1, 1)
    old, new = by_id["zdr.refund_application"], by_id["zdr.refund_ex_officio"]
    assert old["effective_to"] + timedelta(days=1) == new["effective_from"] == date(2027, 9, 17)


@pytest.mark.regression
def test_policy_rules_name_their_basis_and_link_the_statute():
    """A policy rule has no quote (no statute says it), a basis and links to existing rules; the counterparty
    checks cite 282/2011 art. 18 for customers and the white-list policy for deducted VAT."""
    by_id = {r["rule_id"]: r for r in rules.law_rules()}
    policies = [r for r in by_id.values() if r.get("kind") == "policy"]
    assert {r["rule_id"] for r in policies} >= {"vat.supplier_status.white_list"}
    for r in policies:
        assert not r.get("quote") and r.get("basis") and "nie przepis prawa" in r["source"], r["rule_id"]
        assert set(r.get("see_also", [])) <= set(by_id), r["rule_id"]
    assert {r.get("kind") for r in by_id.values()} <= {None, "policy", "counted"}
    assert "pit.art22p.white_list_until_2026" in by_id["vat.supplier_status.white_list"]["see_also"]
    assert "Article 31 of Council Regulation (EC) No 904/2010" in by_id["vat.customer_status.vies"]["quote"]
    assert by_id["vat.customer_status.non_eu"]["source"].endswith("art. 18 ust. 3 lit. b")


def test_a_counted_rule_shows_its_factors_and_the_quote_that_orders_the_count():
    """`kind: counted`: the act gives an amount in euro and the day of the rate; the amount in zł is ours, so `basis` holds both factors."""
    counted = [r for r in rules.law_rules() if r.get("kind") == "counted"]
    assert counted
    for r in counted:
        amount, rate = re.match(r"([\d ]+) euro times (\d\.\d{4}), the NBP average rate of", r["basis"]).groups()
        assert Decimal(amount.replace(" ", "")) * Decimal(rate) == r["value"] and f"{amount} euro" in r["quote"], r["rule_id"]
        assert "https://api.nbp.pl/" in r["basis"] and r.get("effective_to"), r["rule_id"]


def test_the_january_row_of_leaving_says_that_the_deregistration_goes_first():
    """ePłatnik refuses the new registration while the old period stands. The advice is part of the January row and no row of December:
    every row of `legal_deadlines` is a day of the act, and the act names no day in December."""
    rows = calendar_pl.legal_deadlines(date(2026, 12, 1), date(2027, 1, 31))
    (leave,) = [r for r in rows if r["code"] == "mzp_leave"]
    assert leave["date"] == date(2027, 1, 31)
    assert "ZWUA" in leave["what"] and "December" in leave["what"] and "ZWUA" in leave["what_ru"] and "декабре" in leave["what_ru"]
    assert not [r for r in rows if r["date"].month == 12 and "ZWUA" in r["what"]]
