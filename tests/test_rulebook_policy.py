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


def test_status_values_and_sources_in_the_year_files():
    for path in YEAR_FILES:
        for node in walk(yaml.safe_load(path.read_text(encoding="utf-8"))):
            if "status" not in node:
                continue
            assert node["status"] in rulebook.STATUSES, path.name
            if node["status"] == "verified":
                assert node.get("source") and node.get("checked"), node
                assert (date.today() - node["checked"]).days <= rules.MAX_AGE_DAYS, node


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
def test_policy_rules_name_their_basis_and_link_the_statute():
    """A policy rule has no quote (no statute says it), a basis and links to existing rules; the counterparty
    checks cite 282/2011 art. 18 for customers and the white-list policy for deducted VAT."""
    by_id = {r["rule_id"]: r for r in rules.law_rules()}
    policies = [r for r in by_id.values() if r.get("kind") == "policy"]
    assert {r["rule_id"] for r in policies} >= {"vat.supplier_status.white_list"}
    for r in policies:
        assert not r.get("quote") and r.get("basis") and "policy" in r["source"], r["rule_id"]
        assert set(r.get("see_also", [])) <= set(by_id), r["rule_id"]
    assert {r.get("kind") for r in by_id.values()} <= {None, "policy"}
    assert "pit.art22p.white_list_until_2026" in by_id["vat.supplier_status.white_list"]["see_also"]
    assert "Article 31 of Council Regulation (EC) No 904/2010" in by_id["vat.customer_status.vies"]["quote"]
    assert by_id["vat.customer_status.non_eu"]["source"].endswith("art. 18 ust. 3 lit. b")
