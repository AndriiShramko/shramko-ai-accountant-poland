"""KSeF pull: a month is computed and filed only after its KSeF invoices were pulled and found in the register.
Synthetic FA(3)-shaped invoices only."""
import json
from pathlib import Path

import pytest

from shramko_ksiegowy import ksef_pull
from shramko_ksiegowy import ledger as L
from tests.ksef_helpers import pulled

OWN = "1234563218"
NS = "http://crd.gov.pl/wzor/2025/06/25/13775/"


def fa_xml(seller, buyer, number, issued, net, vat, gross, currency="PLN"):
    return f"""<?xml version="1.0" encoding="UTF-8"?>
<Faktura xmlns="{NS}">
  <Naglowek><KodFormularza kodSystemowy="FA (3)" wersjaSchemy="1-0E">FA</KodFormularza></Naglowek>
  <Podmiot1><DaneIdentyfikacyjne><NIP>{seller}</NIP><Nazwa>Seller</Nazwa></DaneIdentyfikacyjne></Podmiot1>
  <Podmiot2><DaneIdentyfikacyjne><NIP>{buyer}</NIP><Nazwa>Buyer</Nazwa></DaneIdentyfikacyjne></Podmiot2>
  <Fa>
    <KodWaluty>{currency}</KodWaluty><P_1>{issued}</P_1><P_2>{number}</P_2>
    <P_13_2>{net}</P_13_2><P_14_2>{vat}</P_14_2><P_15>{gross}</P_15>
    <Adnotacje><P_16>2</P_16></Adnotacje><RodzajFaktury>VAT</RodzajFaktury>
    <FaWiersz><NrWierszaFa>1</NrWierszaFa><P_11>{net}</P_11><P_12>8</P_12></FaWiersz>
  </Fa>
</Faktura>""".encode("utf-8")


@pytest.fixture
def pull_dir(tmp_path):
    d = tmp_path / "ksef"
    d.mkdir()
    (d / "1000000011-20261104-AAAA-01.xml").write_bytes(fa_xml("1000000011", OWN, "WN/1/2026", "2026-11-04", "49.01", "3.92", "52.93"))
    (d / "1000000022-20261128-BBBB-02.xml").write_bytes(fa_xml("1000000022", OWN, "17/11/2026", "2026-11-28", "128.70", "10.30", "139.00"))
    (d / "1000000011-20261213-CCCC-03.xml").write_bytes(fa_xml("1000000011", OWN, "WN/9/2026", "2026-12-13", "45.14", "3.61", "48.75"))
    (d / f"{OWN}-20261119-DDDD-04.xml").write_bytes(fa_xml(OWN, "1000000033", "A1/11/2026", "2026-11-19", "4000.00", "920.00", "4920.00"))
    return d


def manifest(pull_dir, **kw):
    args = dict(period="2026-11", own_nip=OWN, saved_from="2026-11-01", saved_to="2026-12-14",
                subjects=ksef_pull.SUBJECTS, pulled_on="2026-12-14")
    args.update(kw)
    return ksef_pull.build(pull_dir, **args)


def register_for(m, skip=()):
    return [{"number": i["number"], "issue_date": i["issue_date"], "ksef_number": i["ksef_number"], "gross": i["gross"]}
            for i in m["invoices"] if i["issue_date"].startswith("2026-11") and i["number"] not in skip]


def test_reads_the_fixed_fields_and_the_role(pull_dir):
    m = manifest(pull_dir)
    by_number = {i["number"]: i for i in m["invoices"]}
    hotel = by_number["17/11/2026"]
    assert hotel["role"] == "purchase" and hotel["seller_nip"] == "1000000022"
    assert (hotel["net"], hotel["vat"], hotel["gross"]) == ("128.70", "10.30", "139.00")   # FaWiersz P_11 not added
    assert hotel["ksef_number"] == "1000000022-20261128-BBBB-02"
    assert by_number["A1/11/2026"]["role"] == "sale"


@pytest.mark.regression
def test_no_pull_blocks():
    """14.12.2026: a month was computed and nearly filed while five purchase invoices existed only in KSeF."""
    r = ksef_pull.compare(None, [], "2026-11")
    assert r["problems"] and r["problems"][0].startswith("KSeF: no pull on record")


@pytest.mark.regression
def test_an_invoice_only_in_ksef_blocks_until_it_is_in_the_register(pull_dir):
    m = manifest(pull_dir)
    r = ksef_pull.compare(m, register_for(m, skip=("17/11/2026",)), "2026-11")
    assert len(r["problems"]) == 1 and "17/11/2026" in r["problems"][0] and "not in the register" in r["problems"][0]
    clean = ksef_pull.compare(m, register_for(m), "2026-11")
    assert clean["problems"] == [] and clean["warnings"] == []
    assert clean["next_period"] == ["1000000011-20261213-CCCC-03"]          # December invoice waits for December


def test_amount_differs_from_the_register(pull_dir):
    m = manifest(pull_dir)
    reg = register_for(m)
    reg[0]["gross"] = "75.00"
    r = ksef_pull.compare(m, reg, "2026-11")
    assert any("the register says gross 75.00" in p for p in r["problems"])


def test_incomplete_pull_blocks(pull_dir):
    m = manifest(pull_dir, subjects=("sales", "purchases"), saved_from="2026-11-05", pulled_on="2026-11-30",
                 saved_to="2026-11-30")
    r = ksef_pull.compare(m, register_for(m), "2026-11")
    text = " | ".join(r["problems"])
    assert "third_party, authorised" in text and "not the whole of 2026-11" in text and "before 2026-11 ended" in text


def test_invoice_from_an_earlier_month_saved_now_is_a_question(pull_dir):
    (pull_dir / "1000000044-20261102-EEEE-05.xml").write_bytes(
        fa_xml("1000000044", OWN, "X/10", "2026-10-30", "100.00", "23.00", "123.00"))
    m = manifest(pull_dir)
    r = ksef_pull.compare(m, register_for(m), "2026-11")
    assert r["problems"] == [] and any("issued before 2026-11" in w for w in r["warnings"])


def test_not_required_before_mandatory_receiving():
    assert not ksef_pull.required("2026-01") and ksef_pull.required("2026-02")


def test_cli_build_and_check(pull_dir, tmp_path):
    out, reg = tmp_path / "m.json", tmp_path / "reg.json"
    assert ksef_pull.main(["build", "--dir", str(pull_dir), "--period", "2026-11", "--own-nip", OWN,
                           "--saved-from", "2026-11-01", "--saved-to", "2026-12-14",
                           "--subjects", ",".join(ksef_pull.SUBJECTS), "--pulled-on", "2026-12-14", "--out", str(out)]) == 0
    m = json.loads(out.read_text(encoding="utf-8"))
    reg.write_text(json.dumps(register_for(m, skip=("WN/1/2026",))), encoding="utf-8")
    assert ksef_pull.main(["check", "--manifest", str(out), "--register", str(reg)]) == 4
    reg.write_text(json.dumps(register_for(m)), encoding="utf-8")
    assert ksef_pull.main(["check", "--manifest", str(out), "--register", str(reg)]) == 0


@pytest.mark.regression
def test_final_close_is_refused_without_a_pull(tmp_path, monkeypatch):
    monkeypatch.setenv("SHRAMKO_KSIEGOWY_CONFIG", str(tmp_path / "no-config.yaml"))
    monkeypatch.delenv("SHRAMKO_LEDGER_HOME", raising=False)
    state = {"period": "2026-09", "cumulative_income_before": "0", "vat_carryover": "0", "advances_due_before": "0",
             "depreciation_month": "0", "vat_carryover_source": "assumed 0: synthetic test"}
    doc = {"number": "S/1", "issue_date": "2026-09-04", "currency": "PLN", "net": "100.00", "vat": "0.00",
           "pit": "revenue", "vat_treatment": "services_outside_pl"}
    with L.Ledger(tmp_path / "ledger", write=True) as led:
        led.import_register([doc], "2026-09", state=state)
        draft = led.run_close("2026-09")
        assert draft["ksef_pull"]["problems"]                                  # a draft says so
        with pytest.raises(L.LedgerError, match="KSeF"):
            led.run_close("2026-09", final=True)
        pulled(led.home, "2026-09")
        led.run_close("2026-09", final=True)
        assert led.status("2026-09") == "closed"
