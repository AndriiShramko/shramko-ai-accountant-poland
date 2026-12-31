"""The findings gate and the like-for-like ZUS comparison. Synthetic numbers only."""
import json
from datetime import date
from decimal import Decimal as D

import pytest

from shramko_ksiegowy import findings, zus



@pytest.mark.regression
def test_compare_is_like_for_like():
    # A next-year figure without chorobowe says nothing beside a current figure with it. Every row of `compare` holds one chorobowe choice on both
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
        "claim": "An invented invoice carries 8 % where the standard rate applies.",
        "verdict": "error_document",
        "severity": "S1",
        "counterparty": "Example Ltd",
        "law": ["VAT art. 41 ust. 1"],
        "evidence": ["invoice TEST/1 PDF"],
        "alternatives": [{"reading": "a service from the list of reduced rates", "why_not": "it is not on the list"}],
        "context": [
            {"where": "knowledge base", "query": "Example", "found": "nothing about the rate"},
            {"where": "mail with the accountant", "found": "nothing for that month"},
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
    # A verdict on a rate needs what was agreed and who paid the tax: the notes and the mail.
    f = _good(tmp_path)
    f["context"] = [{"where": "mail with the accountant", "found": "nothing"}]
    del f["money"]
    problems = " ".join(findings.check_finding(f))
    assert "knowledge base" in problems
    assert "counterparty" in problems
    assert "who paid" in problems


@pytest.mark.regression
def test_error_needs_action_with_if_nothing(tmp_path):
    # «A correction gives the money back» can be read as «we must return the tax». An error states whether the fix is an obligation and what doing nothing costs.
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
    f = {"id": "F2", "claim": "Origin of a gap of 50 zł unknown.", "verdict": "open", "severity": "S2"}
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


PORTAL = {"source": "tax_portal", "where": "e-Urząd Skarbowy, returns sent, 2026", "found": "nothing", "result": "absent"}
MAIL = {"source": "mail", "where": "mail of the previous accountant, 2026, words UPO, JPK, KSeF", "found": "nothing", "result": "absent"}


def _absent(tmp_path, *checks, what="not_filed", **more):
    f = _good(tmp_path)
    del f["amounts"], f["money"], f["counterparty"]
    return {**f, "claim": "An invented return was not filed.", "verdict": "error_accountant", "severity": "S2",
            "absence": {"what": what, "checks": list(checks)}, **more}


def _said(f):
    return " ".join(findings.check_finding(f))


@pytest.mark.regression
def test_an_empty_portal_alone_proves_nothing(tmp_path):
    # The same file passed before: the gate asked where the history was searched, not whether the claim is one of absence.
    problems = _said(_absent(tmp_path, PORTAL))
    assert "tax_portal alone proves nothing" in problems and "search next: mail or papers or program" in problems
    assert findings.check_finding(_absent(tmp_path, PORTAL, MAIL)) == []


@pytest.mark.regression
@pytest.mark.parametrize("second", [
    {**PORTAL, "source": "zus_portal", "where": "eZUS, 2026"},                             # two portals
    PORTAL,                                                                                # one source twice
    {**PORTAL, "source": "ledger", "where": "ledger status, 2026"},                        # our own books hold what we entered
    {**MAIL, "source": "papers", "where": "e-Urząd Skarbowy, documents, 2026"},            # a portal under another name
    {**MAIL, "where": PORTAL["where"] + ", words UPO"},
], ids=["two portals", "one source twice", "the ledger", "a portal called papers", "a portal called mail"])
def test_two_checks_of_one_side_are_one_check(tmp_path, second):
    assert "absence" in _said(_absent(tmp_path, PORTAL, second))


@pytest.mark.regression
def test_one_mailbox_searched_twice_is_one_check(tmp_path):
    notice = {**PORTAL, "where": "e-US notices in the mail of the owner, 2026"}
    assert "one place" in _said(_absent(tmp_path, notice, MAIL))


@pytest.mark.regression
def test_a_confirmation_found_in_the_mail_ends_the_claim(tmp_path):
    f = _absent(tmp_path, PORTAL, {**MAIL, "found": "UPO in a letter of the accountant", "result": "present"})
    assert "the claim falls" in _said(f)
    assert "the claim falls" in _said({**f, "verdict": "open"})
    f["absence"]["checks"][1]["result"] = "absent"          # the same words, and the result says the opposite
    assert "result says absent" in _said(f)


@pytest.mark.regression
@pytest.mark.parametrize("second", [
    {**MAIL, "found": None, "result": "not_reached"},
    {**MAIL, "found": "nothing, could not open the mailbox"},
    {**MAIL, "found": "nic, brak dostępu"},
    {**MAIL, "found": "ничего, нет доступа к ящику"},
], ids=["not_reached", "nothing, English", "nothing, Polish", "nothing, Russian"])
def test_a_place_nobody_reached_is_not_a_check(tmp_path, second):
    f = _absent(tmp_path, PORTAL, second)
    assert "keep the verdict open" in _said(f)
    assert "keep the verdict open" in _said(_absent(tmp_path, PORTAL, MAIL, {**second, "source": "papers", "where": "folder of returns, 2026"}))
    assert findings.check_finding({**f, "verdict": "open"}) == []


@pytest.mark.regression
@pytest.mark.parametrize("field,value,word", [
    ("found", None, "no «found»"), ("found", " - ", "no «found»"), ("where", None, "whose mailbox"),
    ("where", "mail of the previous accountant, words UPO", "the period"), ("where", "mail of the previous accountant, 2026", "the words searched"),
    ("result", "nothing", "result must be"), ("result", ["absent"], "result must be"), ("source", "somewhere", "source must be"),
])
def test_a_check_says_where_when_and_what(tmp_path, field, value, word):
    assert word in _said(_absent(tmp_path, PORTAL, {**MAIL, field: value}))


@pytest.mark.regression
def test_an_absence_is_refuted_at_every_severity(tmp_path):
    for result in (None, "changed", "fell"):
        assert "result stands" in _said(_absent(tmp_path, PORTAL, MAIL, severity="S3", refuted={"result": result}))


@pytest.mark.regression
def test_a_payment_is_looked_for_in_the_bank(tmp_path):
    balance = {**PORTAL, "source": "official_balance", "where": "Stan rozliczeń, 2026"}
    bank = {**PORTAL, "source": "bank_statement", "where": "bank account of the firm, 2026", "found": "no transfer to the office"}
    unpaid = {"what": "not_paid", "claim": "An invented advance is unpaid."}
    assert "bank_statement" in _said(_absent(tmp_path, balance, MAIL, **unpaid))
    assert findings.check_finding(_absent(tmp_path, balance, bank, **unpaid)) == []
    assert "not filed" in _said(_absent(tmp_path, balance, bank, what="not_paid"))          # the bank says nothing about a return
    assert "two findings" in _said(_absent(tmp_path, PORTAL, MAIL, claim="The return was not filed and the tax was not paid."))
    letters = {**PORTAL, "source": "counterparty", "where": "mail with Example Ltd, 2026", "found": "no word of a payment"}
    assert findings.check_finding(_absent(tmp_path, bank, letters, what="not_received", claim="Example Ltd has not paid the invoice.")) == []


@pytest.mark.regression
@pytest.mark.parametrize("claim", [
    "The return was not filed.", "The return hasn’t been submitted.", "An advance is unpaid.", "A return is missing from the portal.",
    "JPK не подан.", "Декларация так и не была сдана.", "Взнос не оплачен.", "Фирмы нет в реестре.", "UPO отсутствует.",
    "Nie złożono deklaracji.", "Nie zlozono deklaracji.", "Brak UPO.", "Brak podstawowej deklaracji.", "Składki niezapłacone.", "Firma nie figuruje w wykazie.",
    "Декларацію не подано.", "Внески несплачені.", "Немає UPO.", "Відсутня декларація.",
    # the same in other words
    "The office has nothing for that month.", "The register does not contain the firm.", "Платёж не прошёл.", "Обязанность не исполнена.",
    "Nie odnotowano wpłaty.", "Wykaz nie zawiera firmy.", "Внесок не підтверджено.", "Реєстр не містить фірми.",
])
def test_a_claim_that_sounds_like_absence_names_itself(tmp_path, claim):
    f = _absent(tmp_path, claim=claim)
    del f["absence"]
    assert "add absence with what and two checks" in _said(f)
    assert findings.check_finding({**f, "verdict": "open"}) == []


@pytest.mark.parametrize("claim", [
    "The return was filed two days late.", "The invoice was paid in full.", "No duty to file VAT-UE for this month.", "No arrears.",
    "Декларация подана позже срока.", "Нет задолженности.", "Не нужно подавать VAT-UE.", "Незначительная разница в округлении.",
    "Deklarację złożono po terminie.", "Brak zaległości.", "Nie ma obowiązku składania VAT-UE.",
    "Декларацію подано із запізненням.", "Немає заборгованості.", "Не потрібно подавати VAT-UE.",
])
def test_a_claim_about_a_duty_or_a_late_deed_is_no_absence(claim):
    assert findings.sounds_absent(claim) == ("", set())


@pytest.mark.regression
def test_a_false_alarm_passes_with_its_reason(tmp_path):
    f = _absent(tmp_path, claim="Brak VAT na fakturze.", absence=False)          # `absence: no` in YAML
    assert "absence_reason" in _said(f)
    f["absence_reason"] = "the invoice is held and read, the claim is about its content"
    assert findings.check_finding(f) == []
    assert "Brak" in findings.notes([f])[0] and "held and read" in findings.notes([f])[0]


@pytest.mark.regression
@pytest.mark.parametrize("absence", [True, {}, "the portal is empty", {"what": "not_filed", "checks": ["the portal"]}, {"what": "late", "checks": [PORTAL, MAIL]},
                                     {"what": ["not_filed", "not_paid"], "checks": [PORTAL, MAIL]}])
def test_a_half_written_absence_gets_a_message_and_no_traceback(tmp_path, absence):
    assert "absence: w" in _said(_absent(tmp_path, absence=absence))


@pytest.mark.regression
def test_the_report_shows_an_open_absence_as_not_proved(tmp_path, capsys):
    path = tmp_path / "open.yaml"
    path.write_text("findings:\n  - {id: F7, claim: UPO отсутствует., verdict: open, severity: S2}\n"
                    "  - {id: F8, claim: Origin of a gap unknown., verdict: open, severity: S2}\n", encoding="utf-8")
    assert findings.main(["check", str(path)]) == 0
    out = capsys.readouterr().out
    assert "OPEN F7: not proved, do not act, do not pass on" in out and "F8" not in out


@pytest.mark.regression
def test_an_empty_field_of_yaml_is_not_an_answer(tmp_path):
    f = _good(tmp_path)
    f["context"][0]["found"] = None                          # `found:` with nothing behind it
    f["action"]["if_nothing"] = None
    assert "no «found»" in _said(f) and "if_nothing" in _said(f)


@pytest.mark.regression
def test_vat_ue_parts_follow_the_form():
    # The map once sent EU services to part C, which on VAT-UE(5) is for goods supplied.
    import yaml
    from pathlib import Path
    m = yaml.safe_load((Path(__file__).resolve().parents[1] / "rulebook/pl/jpk_v7m_fields.yaml").read_text(encoding="utf-8"))
    assert m["sales"]["services_eu_28b"]["vat_ue"] == "E"
    assert m["sales"]["wdt"]["vat_ue"] == "C"
    assert m["reverse_charge_purchases"]["wnt"]["vat_ue"] == "D"
