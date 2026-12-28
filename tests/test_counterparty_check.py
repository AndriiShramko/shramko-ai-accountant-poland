"""counterparty_check: VIES for VAT-UE lines, the white list for deducted domestic purchases, the account check for
large payments, the evidence file and the gate in presubmit and the final close. No network: `http_json` is replaced.
Synthetic VAT IDs and NIPs only (NIPs are built at run time)."""
import json
from datetime import date
from pathlib import Path

import pytest
import yaml

from shramko_ksiegowy import counterparty_check as cc, jpk_v7m, ledger as L, presubmit, rules
from shramko_ksiegowy.close import close_month
from tests.ksef_helpers import checked, pulled, synthetic_nip

ROOT = Path(__file__).resolve().parent.parent
TAXPAYER = yaml.safe_load((ROOT / "examples" / "taxpayer.example.yaml").read_text(encoding="utf-8"))
SELLER = synthetic_nip("111222333")
ACCOUNT = "11" + "2" * 24                         # 26 digits, synthetic
EU_SALE = {"number": "E/1", "issue_date": "2026-09-04", "sale_date": "2026-09-04", "currency": "PLN", "net": "500.00",
           "vat": "0", "pit": "revenue", "vat_treatment": "services_eu_28b", "counterparty_name": "Client BE",
           "counterparty_vat_id": "BE0999999999", "counterparty_country": "BE", "ksef_marker": "OFF"}
PURCHASE = {"number": "K/1", "issue_date": "2026-09-08", "currency": "PLN", "net": "1000.00", "vat": "230.00",
            "pit": "cost", "vat_treatment": "other", "counterparty_name": "Dostawca Testowy",
            "counterparty_vat_id": SELLER, "counterparty_country": "PL", "ksef_marker": "OFF"}
BIG = dict(PURCHASE, number="K/2", issue_date="2026-09-10", net="20000.00", vat="4600.00",
           payment_date="2026-09-15", payment_account=ACCOUNT)
STATE = {"period": "2026-09", "cumulative_income_before": "0", "advances_due_before": "0", "depreciation_month": "0",
         "vat_carryover": "0", "vat_carryover_source": "assumed 0: first VAT month of a synthetic test business"}


class FakeServices:
    """Answers like VIES and the white list do; records every call."""

    def __init__(self, vies_valid=True, status="Czynny", assigned="TAK", vies_day=None):
        self.calls, self.vies_valid, self.status, self.assigned = [], vies_valid, status, assigned
        self.vies_day = vies_day or date.today().isoformat()

    def __call__(self, method, url, body=None, timeout=30):
        self.calls.append((method, url, body))
        if url == cc.VIES_URL:
            return {"countryCode": body["countryCode"], "vatNumber": body["vatNumber"], "valid": self.vies_valid,
                    "name": "SYNTHETIC CLIENT", "address": "SOMEWHERE", "requestDate": self.vies_day + "T10:00:00.000Z",
                    "requestIdentifier": "WAPI-SYNTH-1" if body.get("requesterNumber") else ""}
        if "/bank-account/" in url:
            return {"result": {"accountAssigned": self.assigned, "requestId": "ACC-1"}}
        if "/search/nips/" in url:
            nips = url.split("/search/nips/")[1].split("?")[0].split(",")
            return {"result": {"entries": [{"identifier": n, "subjects": [{"nip": n, "statusVat": self.status,
                                                                          "name": "SYNTH"}]} for n in nips],
                               "requestId": "WL-N"}}
        nip = url.split("/search/nip/")[1].split("?")[0]
        return {"result": {"subject": {"nip": nip, "statusVat": self.status, "name": "SYNTH"}, "requestId": "WL-1"}}


@pytest.fixture
def no_config(tmp_path, monkeypatch):
    monkeypatch.setenv("SHRAMKO_KSIEGOWY_CONFIG", str(tmp_path / "no-config.yaml"))
    monkeypatch.delenv("SHRAMKO_LEDGER_HOME", raising=False)
    return tmp_path


@pytest.mark.regression
def test_vies_asks_with_the_requester_and_keeps_the_consultation_number(monkeypatch):
    fake = FakeServices(vies_day="2026-09-01")
    monkeypatch.setattr(cc, "http_json", fake)
    rec = cc.vies("GR 123456789", requester="1234563218")
    method, url, body = fake.calls[0]
    assert (method, url) == ("POST", "https://ec.europa.eu/taxation_customs/vies/rest-api/check-vat-number")
    assert body == {"countryCode": "EL", "vatNumber": "123456789", "requesterMemberStateCode": "PL",
                    "requesterNumber": "1234563218"}
    assert rec["valid"] is True and rec["request_identifier"] == "WAPI-SYNTH-1" and rec["request_date"] == "2026-09-01"
    assert rec["name"] == "SYNTHETIC CLIENT" and rec["address"] == "SOMEWHERE"
    monkeypatch.setattr(cc, "http_json", lambda *a, **k: {"actionSucceed": False,
                                                         "errorWrappers": [{"error": "MS_UNAVAILABLE"}]})
    with pytest.raises(cc.CheckError, match="MS_UNAVAILABLE"):        # an outage is not an invalid number
        cc.vies("BE0999999999")


@pytest.mark.regression
def test_white_list_batches_thirty_and_checks_the_account(monkeypatch):
    fake = FakeServices(assigned="NIE")
    monkeypatch.setattr(cc, "http_json", fake)
    nips = []
    for i in range(60):
        try:
            nips.append(synthetic_nip(f"1112223{i:02d}"))
        except ValueError:
            continue
    nips = nips[:31]
    out = cc.whitelist(nips, "2026-09-08")
    urls = [u for _, u, _ in fake.calls]
    assert len(urls) == 2 and urls[0].startswith("https://wykazpodatnikowvat.mf.gov.pl/api/search/nips/")
    assert urls[1] == f"https://wykazpodatnikowvat.mf.gov.pl/api/search/nip/{nips[30]}?date=2026-09-08"
    assert [r["nip"] for r in out] == nips and {r["status_vat"] for r in out} == {"Czynny"}
    acc = cc.account_check(SELLER, ACCOUNT, "2026-09-15")
    assert fake.calls[-1][1] == (f"https://wykazpodatnikowvat.mf.gov.pl/api/check/nip/{SELLER}/bank-account/"
                                 f"{ACCOUNT}?date=2026-09-15")
    assert acc["account_assigned"] is False and acc["request_id"] == "ACC-1"


@pytest.mark.regression
def test_period_merges_into_the_evidence_file_and_asks_once(no_config, monkeypatch):
    home = no_config / "ledger"
    with L.Ledger(home, write=True) as led:
        led.import_register([EU_SALE, PURCHASE, BIG], "2026-09", state=STATE)
    path = cc.checks_path(home / "2026" / "09", "2026-09")
    path.parent.mkdir(parents=True)
    hand_made = {"checked_on": "2026-09-30", "white_list": {"results": [
        {"nip": "1234563218", "date": "2026-09-01", "status_vat": "Czynny", "request_id": "OLD-1"}]}}
    path.write_text(json.dumps(hand_made), encoding="utf-8")
    fake = FakeServices()
    monkeypatch.setattr(cc, "http_json", fake)
    args = ["period", "2026-09", "--home", str(home), "--requester", "PL1234563218"]
    assert cc.main(args) == 3                    # VIES confirmed today, after the sale: a warning
    got = json.loads(path.read_text(encoding="utf-8"))
    assert got["white_list"]["results"][0]["request_id"] == "OLD-1"            # evidence is appended, never replaced
    assert {(r["nip"], r["date"]) for r in got["white_list"]["results"][1:]} == {(SELLER, "2026-09-08"),
                                                                                 (SELLER, "2026-09-10")}
    assert got["vies"]["results"][0]["request_identifier"] == "WAPI-SYNTH-1"
    assert "1234563218" not in json.dumps(got["vies"])                         # the own VAT ID is not written
    assert got["bank_accounts"]["results"][0]["account_assigned"] is True
    assert len(fake.calls) == 4                  # 1 VIES, 2 white-list days, 1 account
    assert cc.main(args) == 3 and len(fake.calls) == 4                         # nothing asked twice
    result = cc.evaluate([EU_SALE, PURCHASE, BIG], got)
    assert result["problems"] == [] and any("check at the time of the sale next time" in w for w in result["warnings"])


def _books(home, register):
    with L.Ledger(home, write=True) as led:
        led.import_register(register, "2026-09", state=STATE)
    pulled(home, "2026-09")
    return checked(home, "2026-09", register)


def _presubmit(home, tmp_path):
    xml, out = tmp_path / "f.xml", tmp_path / "r.json"
    if not xml.exists():
        with L.Ledger(home) as led:
            jpk_input = led.latest_close("2026-09")["result"]["jpk_input"]
        xml.write_bytes(jpk_v7m.build_from_month(jpk_input, TAXPAYER, generated_at="2026-10-20T10:00:00Z"))
    code = presubmit.main(["check", "--xml", str(xml), "--period", "2026-09", "--home", str(home), "--out", str(out)])
    return code, json.loads(out.read_text(encoding="utf-8"))


@pytest.mark.regression
def test_presubmit_blocks_a_missing_invalid_or_late_vies_and_an_inactive_seller(no_config):
    home, tmp_path = no_config / "ledger", no_config
    good = _books(home, [EU_SALE, PURCHASE])
    with L.Ledger(home, write=True) as led:
        led.run_close("2026-09", final=True)
    path = cc.checks_path(home / "2026" / "09", "2026-09")

    def with_checks(change):
        checks = json.loads(json.dumps(good))
        change(checks)
        path.write_text(json.dumps(checks), encoding="utf-8")
        return _presubmit(home, tmp_path)

    code, report = with_checks(lambda c: None)
    assert report["problems"] == [] and not [w for w in report["warnings"] if w.startswith("counterparty")], report
    code, report = with_checks(lambda c: c["vies"]["results"].clear())
    assert code == 4 and any("E/1: no VIES record for BE0999999999" in p for p in report["problems"]), report
    code, report = with_checks(lambda c: c["vies"]["results"][0].update(valid=False))
    assert code == 4 and any("was not valid in VIES" in p for p in report["problems"]), report
    code, report = with_checks(lambda c: c["vies"]["results"][0].update(request_date="2026-12-14"))
    assert report["problems"] == [] and any("check at the time of the sale next time" in w for w in report["warnings"])
    code, report = with_checks(lambda c: c["white_list"]["results"].clear())
    assert code == 4 and any(f"no white-list record of seller {SELLER} on the issue date 2026-09-08" in p
                             for p in report["problems"]), report
    code, report = with_checks(lambda c: c["white_list"]["results"][0].update(status_vat="Zwolniony"))
    assert code == 4 and any("was Zwolniony on 2026-09-08, not Czynny" in p for p in report["problems"]), report


@pytest.mark.regression
def test_override_needs_a_reason_and_the_final_close_lists_missing_checks():
    no_nip = dict(PURCHASE, counterparty_vat_id=None)
    draft = close_month([EU_SALE, no_nip], STATE, checks={})
    missing = draft["counterparty_checks"]["problems"]
    assert len(missing) == 2 and "no valid Polish NIP of the seller" in missing[1]
    with pytest.raises(ValueError, match="final close needs the counterparty checks"):
        close_month([EU_SALE, no_nip], STATE, final=True, checks={})
    assert "counterparty_checks" not in close_month([EU_SALE], STATE)          # the pure engine without evidence
    inactive = {"white_list": {"results": [{"nip": SELLER, "date": "2026-09-08", "status_vat": None}]}}
    assert cc.evaluate([dict(PURCHASE, vat_status_override={"reason": ""})], inactive)["problems"] == [
        "counterparty: K/1: vat_status_override needs a reason"]
    waived = cc.evaluate([dict(PURCHASE, vat_status_override={"reason": "registered the next day, accountant agrees"})],
                         inactive)
    assert waived["problems"] == [] and "waived" in waived["notes"][0]
    assert cc.evaluate([dict(PURCHASE, deductible=False)], {})["problems"] == []          # no deduction, no check


@pytest.mark.regression
def test_payment_over_the_limit_needs_an_account_check_until_the_white_list_rule_ends():
    unpaid = {k: v for k, v in BIG.items() if not k.startswith("payment_")}
    wl = {"white_list": {"results": [{"nip": SELLER, "date": "2026-09-10", "status_vat": "Czynny"}]}}
    notes = cc.evaluate([unpaid], wl)["notes"]
    assert len(notes) == 1 and "pit.art22p.white_list_until_2026" in notes[0]
    bad = dict(wl, bank_accounts={"results": [{"nip": SELLER, "account": ACCOUNT, "date": "2026-09-15",
                                               "account_assigned": False, "request_id": "ACC-1"}]})
    assert any("not on the white list" in w for w in cc.evaluate([BIG], bad)["warnings"])
    end = rules.rule("pit.art22p.white_list_until_2026")["invoices_issued_until"]
    january = dict(unpaid, issue_date=end.isoformat(), payment_date=date(end.year + 1, 1, 15).isoformat())
    assert any("pit.art22p.white_list_until_2026" in n for n in cc.evaluate([january], {"white_list": {"results": [
        {"nip": SELLER, "date": end.isoformat(), "status_vat": "Czynny"}]}})["notes"])      # paid in January: still covered
    later = dict(unpaid, issue_date=date(end.year + 1, 1, 5).isoformat())
    assert cc.evaluate([later], {"white_list": {"results": [
        {"nip": SELLER, "date": later["issue_date"], "status_vat": "Czynny"}]}})["notes"] == []
    assert cc.evaluate([dict(unpaid, net="10000.00", vat="2300.00")], wl)["notes"] == []      # under the limit
