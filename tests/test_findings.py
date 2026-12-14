"""The findings gate and the like-for-like ZUS comparison. Synthetic numbers only."""
import json
from datetime import date
from decimal import Decimal as D

import pytest

from shramko_ksiegowy import findings, zus



@pytest.mark.regression
def test_compare_is_like_for_like():
    # A hand-made comparison once set a next-year figure without chorobowe against a
    # current figure with it. Every row of `compare` holds one chorobowe choice on both
    # sides, and Fundusz Pracy wherever the base reaches the minimum wage.
    rows = zus.compare("2000.00", date(2026, 11, 1), "6000.00", date(2027, 1, 1))
    assert [r["chorobowe"] for r in rows] == [True, False]
    for r in rows:
        now = zus.social("2000.00", date(2026, 11, 1), r["chorobowe"])
        later = zus.social("6000.00", date(2027, 1, 1), r["chorobowe"])
        assert D(r["now"]["total"]) == now.total
        assert D(r["next"]["total"]) == later.total
        assert D(r["delta_month"]) == later.total - now.total
        assert D(r["delta_year"]) == (later.total - now.total) * 12
    with_ch, without = rows
    assert D(with_ch["now"]["fundusz_pracy"]) == 0          # below the minimum wage
    assert D(with_ch["next"]["fundusz_pracy"]) > 0          # above it
    assert D(with_ch["next"]["total"]) > D(without["next"]["total"])


def test_standard_base_2027_is_60_percent_of_forecast_wage():
    assert zus.standard_base(date(2027, 1, 1)) == D("6019.80")


def test_compare_cli_prints_both_rows(capsys):
    assert zus.main(["compare", "--now-base", "2000.00", "--now-date", "2026-11-01", "--next-date", "2027-01-01"]) == 0
    out = capsys.readouterr().out
    assert "yes" in out and "no " in out and "6019.80" in out


def _good(tmp_path):
    data = {"sample": {"total": "123.45"}}
    src = tmp_path / "out.json"
    src.write_text(json.dumps(data), encoding="utf-8")
    return {
        "id": "F1",
        "claim": "An invented invoice to a non-EU firm carries 23 % instead of NP.",
        "verdict": "error_document",
        "severity": "S1",
        "counterparty": "Example Ltd",
        "law": ["VAT art. 28b ust. 1"],
        "evidence": ["invoice A1/1 PDF"],
        "alternatives": [{"reading": "goods exported at 0 %", "why_not": "the invoice is for a service"}],
        "context": [
            {"where": "knowledge base", "query": "Example", "found": "nothing about the rate"},
            {"where": "mail with the bureau", "found": "nothing for that month"},
            {"where": "mail with the counterparty", "found": "the client paid the gross amount"},
        ],
        "money": {"who_paid": "the client paid the tax on top", "who_bears": "decided with the client"},
        "action": {"required": "choice", "if_nothing": "nothing: the tax shown was paid, no arrears",
                   "law": ["VAT art. 108 ust. 2", "VAT art. 106j ust. 1"]},
        "amounts": [{"label": "tax on the invoice", "value": "123.45",
                     "source": {"file": str(src), "path": "sample.total"}}],
        "refuted": {"by": "independent agent", "result": "stands"},
    }


def test_complete_finding_passes(tmp_path):
    assert findings.check_finding(_good(tmp_path)) == []


@pytest.mark.regression
def test_error_without_context_search_is_blocked(tmp_path):
    # A VAT verdict once reached the owner before anyone searched his notes and the
    # mail for how the rate had been agreed and who had paid the tax.
    f = _good(tmp_path)
    f["context"] = [{"where": "mail with the bureau", "found": "nothing"}]
    del f["money"]
    problems = " ".join(findings.check_finding(f))
    assert "knowledge base" in problems
    assert "counterparty" in problems
    assert "who paid" in problems


@pytest.mark.regression
def test_error_needs_action_with_if_nothing(tmp_path):
    # «A correction gives the money back» was read by the owner as «we must return the
    # 23 %». An error states whether the fix is an obligation and what doing nothing costs.
    f = _good(tmp_path)
    del f["action"]
    problems = " ".join(findings.check_finding(f))
    assert "action: required" in problems and "if_nothing" in problems
    f["action"] = {"required": "maybe", "if_nothing": "", "law": []}
    problems = " ".join(findings.check_finding(f))
    assert "yes, no or choice" in problems and "if_nothing" in problems and "action: law" in problems
    open_f = {"id": "F9", "claim": "x", "verdict": "open", "severity": "S2"}
    assert not any("action" in p for p in findings.check_finding(open_f))


def test_hand_typed_number_is_blocked(tmp_path):
    f = _good(tmp_path)
    f["amounts"] = [{"label": "typed", "value": "999.00"}]
    assert any("no source" in p for p in findings.check_finding(f))


def test_number_must_match_its_source(tmp_path):
    f = _good(tmp_path)
    f["amounts"][0]["value"] = "123.46"
    assert any("the file says 123.45" in p for p in findings.check_finding(f))


def test_engine_command_is_rerun(tmp_path):
    f = _good(tmp_path)
    f["amounts"] = [{"label": "base 2027", "value": "6019.80",
                     "source": {"cmd": ["zus", "compare", "--now-base", "2000.00", "--now-date", "2026-11-01",
                                        "--next-date", "2027-01-01"]}}]
    assert findings.check_finding(f) == []
    f["amounts"][0]["value"] = "6019.8"   # a prefix of the real figure must not pass
    assert findings.check_finding(f)
    f["amounts"][0]["source"]["cmd"] = ["os", "remove", "x"]
    assert any("engine module" in p for p in findings.check_finding(f))


def test_refuted_verdict_is_blocked(tmp_path):
    f = _good(tmp_path)
    f["refuted"] = {"by": "independent agent", "result": "fell"}
    assert any("broke this verdict" in p for p in findings.check_finding(f))
    del f["refuted"]
    assert any("independent check" in p for p in findings.check_finding(f))


def test_open_finding_needs_no_context(tmp_path):
    f = {"id": "F2", "claim": "Origin of a 111 zł gap unknown.", "verdict": "open", "severity": "S2"}
    assert findings.check_finding(f) == []


def test_cli_exit_codes(tmp_path):
    good = tmp_path / "good.json"
    good.write_text(json.dumps({"findings": [_good(tmp_path)]}), encoding="utf-8")
    assert findings.main(["check", str(good)]) == 0
    bad = _good(tmp_path)
    bad["law"] = []
    path = tmp_path / "bad.json"
    path.write_text(json.dumps({"findings": [bad]}), encoding="utf-8")
    assert findings.main(["check", str(path)]) == 1


def test_consequence_needs_alternatives_and_amounts():
    f = {"id": "F3", "claim": "Next year the full social base applies.", "verdict": "consequence",
         "severity": "S2", "law": ["SUS art. 18c"], "evidence": ["revenue counter"]}
    problems = " ".join(findings.check_finding(f))
    assert "alternatives" in problems and "amounts" in problems


@pytest.mark.regression
def test_vat_ue_parts_follow_the_form():
    # The map once sent EU services to part C, which on VAT-UE(5) is for goods supplied.
    import yaml
    from pathlib import Path
    m = yaml.safe_load((Path(__file__).resolve().parents[1] / "rulebook/pl/jpk_v7m_fields.yaml").read_text(encoding="utf-8"))
    assert m["sales"]["services_eu_28b"]["vat_ue"] == "E"
    assert m["sales"]["wdt"]["vat_ue"] == "C"
    assert m["reverse_charge_purchases"]["wnt"]["vat_ue"] == "D"
