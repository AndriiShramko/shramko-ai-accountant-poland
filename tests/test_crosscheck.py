"""Two amounts from somebody else beside every way of counting. Invented numbers; the rates of 2026 come from the rulebook."""
import json
from datetime import date
from decimal import Decimal as D

import pytest

from shramko_ksiegowy import crosscheck as module, rules, zus
from shramko_ksiegowy.crosscheck import crosscheck, main
from shramko_ksiegowy.rulebook import minimum_wage

MONTH = dict(month="2026-10", income_ytd="60000", prior_advances="1500", health_prev_income="12000", social_base="2500")
PAID = dict(social_in_costs=False, social_paid_ytd="8000", social_paid_prev_month="900")
# The same firm with the contributions among the costs: both incomes are lower by what was paid.
IN_COSTS = MONTH | dict(income_ytd="52000", health_prev_income="11100", social_in_costs=True, social_paid_ytd="8000", social_paid_prev_month="900")
# 12 % of 52000, 60000 or 44000 less 3600, less 1500 of the earlier months
PIT = {"once": "1140", "not at all": "2100", "twice": "180"}
# social 31.64 % of 2500; health 9 % of 12000 less 900, 0 or 1800
ZUS = {"once": "1790", "not at all": "1871", "twice": "1709"}


def by_way(result, amount):
    return {way["contributions_taken_off"]: way[amount].removesuffix(".00") for way in result["ways"] if "open_question" not in way}


@pytest.mark.parametrize("facts", [MONTH | PAID, IN_COSTS], ids=["deducted", "in the costs"])
@pytest.mark.parametrize("way", PIT)
def test_the_way_behind_the_amounts_is_found(facts, way):
    r = crosscheck(**facts, named_pit=PIT[way], named_zus=ZUS[way])
    assert by_way(r["pit"], "advance") == PIT and by_way(r["zus"], "total") == ZUS
    for tax, amounts in (("pit", PIT), ("zus", ZUS)):
        assert r[tax]["given_by"] == [f"contributions taken off {way}"]
        assert r[tax]["verdict"] == ("agrees" if way == "once" else "another_way")
        assert D(r[tax]["by_the_acts"]) == D(amounts["once"]) and D(r[tax]["difference_from_the_acts"]) == D(amounts[way]) - D(amounts["once"])


def test_the_two_amounts_may_come_out_in_different_ways():
    r = crosscheck(**MONTH, **PAID, named_pit=PIT["once"], named_zus=ZUS["not at all"])
    assert (r["pit"]["verdict"], r["zus"]["verdict"]) == ("agrees", "another_way")


def test_no_way_gives_the_amount_and_by_how_much():
    r = crosscheck(**MONTH, **PAID, named_pit="2150", named_zus="1800")
    assert (r["pit"]["verdict"], r["pit"]["given_by"], r["pit"]["nearest"]) == ("no_way", [], "contributions taken off not at all")
    assert r["pit"]["difference_from_the_nearest"] == "50" and r["pit"]["difference_from_the_acts"] == "1010"
    assert (r["zus"]["nearest"], r["zus"]["difference_from_the_nearest"]) == ("contributions taken off once", "10.00")


def test_an_earlier_loss_is_an_open_question():
    r = crosscheck(**MONTH, **PAID, earlier_loss="1000", named_zus="1700")   # health 9 % of 12000 - 1000 - 900
    assert (r["zus"]["verdict"], r["zus"]["given_by"]) == ("open_question", ["contributions taken off once, earlier loss taken off"])
    assert {way["open_question"] for way in r["zus"]["ways"] if "open_question" in way} <= {q["id"] for q in rules.law()["open_questions"]}
    assert len(r["zus"]["ways"]) == 6 and len(r["pit"]["ways"]) == 3
    assert D(r["zus"]["by_the_acts"]) == D(ZUS["once"])                             # the default of the engine
    assert crosscheck(**MONTH, **PAID, earlier_loss="1000", named_zus="1781")["zus"]["verdict"] == "another_way"      # the loss, but no contributions
    assert len(crosscheck(**MONTH, **PAID)["zus"]["ways"]) == 3               # nobody spoke of a loss


def test_contributions_in_the_costs_without_the_paid_sums():
    r = crosscheck(**IN_COSTS | {"social_paid_ytd": None, "social_paid_prev_month": None}, named_pit=PIT["once"], named_zus="5")
    assert by_way(r["pit"], "advance") == {"once": PIT["once"]} and by_way(r["zus"], "total") == {"once": ZUS["once"]}
    assert (r["pit"]["verdict"], r["zus"]["verdict"]) == ("agrees", "no_way")


def test_the_contribution_holiday_frees_the_social_part_only():
    r = crosscheck(**MONTH, **PAID, rws=True)
    assert all(D(way["social"]) == 0 and way["total"] == way["health"] != "0" for way in r["zus"]["ways"])
    assert D(r["social_deductible"]) == 0


def test_fundusz_pracy_is_due_but_not_deductible():
    october = date(2026, 10, 1)
    r = crosscheck(**MONTH | {"social_base": minimum_wage(october)}, **PAID)
    fund = zus.social(minimum_wage(october), october).fundusz_pracy
    assert fund > 0 and D(r["zus"]["ways"][0]["social"]) - D(r["social_deductible"]) == fund


def test_a_base_below_zero_pays_the_minimum():
    r = crosscheck(**MONTH | {"health_prev_income": "500"}, **PAID, earlier_loss="4000", named_zus="1")
    assert {way["health"] for way in r["zus"]["ways"]} == {str(zus.health_from_base("0", date(2026, 10, 1)))}
    same = crosscheck(**MONTH | {"health_prev_income": "500"}, **PAID, earlier_loss="4000", named_zus=r["zus"]["by_the_acts"])["zus"]
    assert same["verdict"] == "agrees" and len(same["given_by"]) == 6        # every way gives it, the one of the acts too


def test_no_way_belongs_to_a_person():
    said = json.dumps(crosscheck(**MONTH, **PAID, earlier_loss="1000", named_pit="1", named_zus="1")) + module.__doc__
    assert not [word for word in ("accountant", "their", "client") if word in said.lower()]


def command(**changes):
    facts = MONTH | {"social_in_costs": "no", "social_paid_ytd": "8000", "social_paid_prev_month": "900"} | changes
    return main([word for k, v in facts.items() if v is not None for word in ("--" + k.replace("_", "-"), v)])


@pytest.mark.parametrize("named,code", [
    ({}, 0), ({"named_pit": "1140"}, 0), ({"named_pit": "1140", "named_zus": "1790"}, 0), ({"named_pit": "2100", "named_zus": "1790"}, 4),
    ({"named_zus": "1700", "earlier_loss": "1000"}, 4), ({"named_pit": "2100", "named_zus": "1"}, 3)])
def test_the_command(named, code, capsys):
    assert command(**named) == code
    out = json.loads(capsys.readouterr().out)
    assert {"named_" + tax for tax in ("pit", "zus") if "verdict" in out[tax]} == set(named) - {"earlier_loss"}


@pytest.mark.parametrize("missing", ["social_paid_ytd", "social_paid_prev_month", "social_in_costs"])
def test_what_decides_the_deduction_has_no_default(missing, capsys):
    with pytest.raises(SystemExit) as end:
        command(**{missing: None})
    assert end.value.code == 2 and missing.replace("_", "-") in capsys.readouterr().err.replace("_", "-")
