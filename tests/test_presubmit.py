"""presubmit: the JPK_V7M file the owner signs is read back and compared with the close and the ledger."""
import copy
import json
from decimal import Decimal as D
from pathlib import Path

import pytest
import yaml

from shramko_ksiegowy import jpk_v7m, ledger as L, presubmit, vat
from tests.ksef_helpers import pulled

ROOT = Path(__file__).resolve().parent.parent
MONTH = json.loads((ROOT / "examples" / "jpk_v7m_month.example.json").read_text(encoding="utf-8"), parse_float=D)
TAXPAYER = yaml.safe_load((ROOT / "examples" / "taxpayer.example.yaml").read_text(encoding="utf-8"))
STAMP = "2026-10-20T10:00:00Z"
FILED = [{"form": "JPK_V7M", "submitted_on": "2026-11-24", "upo": "UPO-EXAMPLE-1"}]


def build(month=None, purpose=None):
    return jpk_v7m.build_from_month(month or MONTH, TAXPAYER, purpose=purpose, generated_at=STAMP)


def close_for(month=None):
    """What the engine's close holds for the same month: the period, the VAT fields, the documents."""
    m = month or MONTH
    fields = vat.declaration(jpk_v7m.declaration_entries(m["sales"], m["purchases"]), m.get("carryover_from_previous", "0")).fields
    return {"period": m["period"], "mode": "final", "rulebook": {"draft": False, "not_verified": []},
            "vat": {k: str(v) for k, v in fields.items()},
            "jpk_input": {"sales": m["sales"], "purchases": m["purchases"]},
            "inputs": {"register_sha256": L.sha256(L.canonical([]))}}


def correction_month():
    m = copy.deepcopy(MONTH)
    m["purpose"], m["correction_reason"] = 2, "Correction of a sales row amount after a correcting invoice"
    return m


def test_matching_file_passes_and_carries_its_hash():
    xml = build()
    r = presubmit.check(xml, close_for(), [])
    assert r["problems"] == [] and r["warnings"] == []
    assert presubmit.same_file(xml, r)
    assert not presubmit.same_file(xml + b" ", r)


@pytest.mark.regression
def test_second_original_after_a_upo_is_refused():
    r = presubmit.check(build(), close_for(), FILED)
    assert any(p.startswith("purpose:") and "UPO-EXAMPLE-1" not in p for p in r["problems"])
    assert presubmit._exit_code(r) == 4


def test_correction_with_a_filing_on_record_passes_and_lists_changes():
    before = build()
    m = correction_month()
    m["sales"][0]["net_pln"] = str(D(m["sales"][0]["net_pln"]) + D("100"))
    m["sales"][0]["vat_pln"] = str(D(m["sales"][0]["vat_pln"]) + D("23"))
    r = presubmit.check(build(m), close_for(m), FILED, previous_xml=before)
    assert r["problems"] == [], r["problems"]
    assert r["changes"], "a correction that changes amounts must list the changed fields"


def test_correction_without_an_original_is_a_warning():
    m = correction_month()
    r = presubmit.check(build(m), close_for(m), [])
    assert r["problems"] == [] and any(w.startswith("purpose:") for w in r["warnings"])
    assert presubmit._exit_code(r) == 3


@pytest.mark.regression
def test_file_from_an_older_close_is_caught_by_read_back():
    stale = copy.deepcopy(MONTH)
    stale["sales"] = stale["sales"][:1]
    r = presubmit.check(build(stale), close_for(), [])
    assert any(p.startswith("read-back:") for p in r["problems"])


def test_other_period_is_refused():
    other = close_for()
    other["period"] = "2026-09"
    r = presubmit.check(build(), other, [])
    assert any(p.startswith("period:") for p in r["problems"])


def test_empty_file_while_the_close_has_documents():
    empty = copy.deepcopy(MONTH)
    empty["sales"], empty["purchases"] = [], []
    r = presubmit.check(build(empty), {**close_for(empty), "jpk_input": close_for()["jpk_input"]}, [])
    assert any(p.startswith("empty file:") for p in r["problems"])


def test_invalid_xml_stops_before_other_checks():
    r = presubmit.check(b"<JPK/>", close_for(), [])
    assert r["problems"] and all(p.startswith("XSD:") for p in r["problems"])


def test_cli_check_and_same(tmp_path):
    xml_path, close_path, filings_path, report = (tmp_path / n for n in ("f.xml", "close.json", "filings.json", "r.json"))
    xml_path.write_bytes(build())
    close_path.write_text(json.dumps(close_for(), default=str), encoding="utf-8")
    filings_path.write_text("[]", encoding="utf-8")
    base = ["check", "--xml", str(xml_path), "--close", str(close_path), "--filings", str(filings_path), "--out", str(report)]
    assert presubmit.main(base) == 4                     # no KSeF pull on record: the filing is blocked
    assert "KSeF: no pull on record" in report.read_text(encoding="utf-8")
    m = pulled(tmp_path, MONTH["period"])
    register_path = tmp_path / "register.json"
    register_path.write_text("[]", encoding="utf-8")
    y, mo = MONTH["period"].split("-")
    args = base + ["--ksef-pull", str(tmp_path / y / mo / f"ksef-pull-{MONTH['period']}.json"), "--register", str(register_path)]
    assert presubmit.main(args) == 0
    assert presubmit.main(["same", "--xml", str(xml_path), "--report", str(report)]) == 0
    filings_path.write_text(json.dumps(FILED), encoding="utf-8")
    assert presubmit.main(args) == 4
    xml_path.write_bytes(xml_path.read_bytes().replace(b"</JPK>", b"</JPK>\n"))
    assert presubmit.main(["same", "--xml", str(xml_path), "--report", str(report)]) == 4
    assert presubmit.main(["check", "--xml", str(tmp_path / "missing.xml"), "--close", str(close_path)]) == 2


SALE = {"number": "S/1", "issue_date": "2026-09-04", "currency": "PLN", "net": "1000.00", "vat": "230.00",
        "pit": "revenue", "vat_treatment": "domestic_23", "counterparty_name": "Klient Testowy",
        "counterparty_vat_id": "1234563218", "counterparty_country": "PL", "ksef_marker": "OFF"}
LSTATE = {"period": "2026-09", "cumulative_income_before": "0", "advances_due_before": "0", "depreciation_month": "0",
          "vat_carryover": "0", "vat_carryover_source": "assumed 0: first VAT month of a synthetic test business"}


@pytest.fixture
def books(tmp_path, monkeypatch):
    monkeypatch.setenv("SHRAMKO_KSIEGOWY_CONFIG", str(tmp_path / "no-config.yaml"))
    monkeypatch.delenv("SHRAMKO_LEDGER_HOME", raising=False)
    home = tmp_path / "ledger"
    with L.Ledger(home, write=True) as led:
        led.import_register([SALE], "2026-09", state=LSTATE)
    pulled(home, "2026-09")
    return home


def ledger_check(home, tmp_path, final=None):
    """Optionally close the period in the ledger and build its file, then run `presubmit check --period`."""
    xml = tmp_path / "f.xml"
    if final is not None:
        with L.Ledger(home, write=True) as led:
            result = led.run_close("2026-09", final=final)
        xml.write_bytes(build(result["jpk_input"]))
    out = tmp_path / "r.json"
    code = presubmit.main(["check", "--xml", str(xml), "--period", "2026-09", "--home", str(home), "--out", str(out)])
    return code, json.loads(out.read_text(encoding="utf-8"))


@pytest.mark.regression
def test_a_draft_close_cannot_file(books, tmp_path):
    code, report = ledger_check(books, tmp_path, final=False)
    assert code == 4 and any(p.startswith("close: mode is draft") for p in report["problems"]), report
    code, report = ledger_check(books, tmp_path, final=True)
    assert report["problems"] == [], report["problems"]


@pytest.mark.regression
def test_a_close_with_unverified_rules_or_without_mode_cannot_file():
    close = close_for()
    close["rulebook"] = {"draft": True, "not_verified": ["zus 2027: pending"]}
    r = presubmit.check(build(), close, [])
    assert any(p.startswith("close: DRAFT") for p in r["problems"]) and presubmit._exit_code(r) == 4
    close = close_for()
    del close["mode"]                                    # a close.json from the standalone engine
    assert any(p.startswith("close: mode is not recorded") for p in presubmit.check(build(), close, [])["problems"])


@pytest.mark.regression
def test_a_late_document_or_state_makes_the_final_close_stale(books, tmp_path):
    assert ledger_check(books, tmp_path, final=True)[1]["problems"] == []
    late = dict(SALE, number="S/2", net="500.00", vat="115.00")
    with L.Ledger(books, write=True) as led:
        with pytest.raises(L.LedgerError, match="--reason"):
            led.import_register([SALE, late], "2026-09")
        led.import_register([SALE, late], "2026-09", reason="late invoice found in KSeF")
        assert led.status("2026-09") == "classified"           # a new final close is needed
    code, report = ledger_check(books, tmp_path)               # the old file, the old close
    assert code == 4 and any(p.startswith("stale close: the register") for p in report["problems"]), report
    assert ledger_check(books, tmp_path, final=True)[1]["problems"] == []
    with L.Ledger(books, write=True) as led:
        led.add_state("2026-09", dict(LSTATE, cumulative_income_before="100"), "corrected opening income")
        assert led.status("2026-09") == "classified"
    code, report = ledger_check(books, tmp_path)
    assert code == 4 and any(p.startswith("stale close: the year state") for p in report["problems"]), report


@pytest.mark.regression
def test_close_json_against_a_changed_register_is_stale(books, tmp_path):
    with L.Ledger(books, write=True) as led:
        result = led.run_close("2026-09", final=True)
    files = {n: tmp_path / n for n in ("f.xml", "close.json", "register.json", "r.json")}
    files["f.xml"].write_bytes(build(result["jpk_input"]))
    files["close.json"].write_text(json.dumps(result), encoding="utf-8")
    args = ["check", "--xml", str(files["f.xml"]), "--close", str(files["close.json"]), "--out", str(files["r.json"]),
            "--ksef-pull", str(books / "2026" / "09" / "ksef-pull-2026-09.json"), "--register", str(files["register.json"])]
    files["register.json"].write_text(json.dumps([SALE]), encoding="utf-8")
    assert presubmit.main(args) != 4
    files["register.json"].write_text(json.dumps([SALE, dict(SALE, number="S/2")]), encoding="utf-8")
    assert presubmit.main(args) == 4
    assert "stale close: the register" in files["r.json"].read_text(encoding="utf-8")
    assert presubmit.main(args[:-2]) == 4                      # no register: the close cannot be shown current


@pytest.mark.regression
def test_a_carryover_other_than_the_previous_p62_cannot_file(books, tmp_path):
    assert ledger_check(books, tmp_path, final=True)[1]["problems"] == []
    with L.Ledger(books, write=True) as led:
        led.add_filing("2026-08", "JPK_V7M", "2026-09-22", "UPO-TEST-8", p62="230")
    code, report = ledger_check(books, tmp_path)
    assert code == 4 and any(p.startswith("carry-over: P_39 0 differs from P_62 230") for p in report["problems"]), report
