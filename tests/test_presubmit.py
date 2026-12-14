"""presubmit: the JPK_V7M file the owner signs is read back and compared with the close and the ledger."""
import copy
import json
from decimal import Decimal as D
from pathlib import Path

import pytest
import yaml

from shramko_ksiegowy import jpk_v7m, presubmit, vat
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
    return {"period": m["period"], "vat": {k: str(v) for k, v in fields.items()},
            "jpk_input": {"sales": m["sales"], "purchases": m["purchases"]}}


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
