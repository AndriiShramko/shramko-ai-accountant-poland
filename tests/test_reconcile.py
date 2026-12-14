"""Bank-to-document reconciliation. Invented counterparties and amounts only."""
import json
from decimal import Decimal as D

import pytest

from shramko_ksiegowy import reconcile as rc

ALPHA, BETA, GAMMA = "Example Alpha", "Example Beta", "Example Gamma"


def bank(ident, amount, day="2026-03-10", party=ALPHA, title="", currency="PLN"):
    return {"id": ident, "date": day, "amount": amount, "currency": currency,
            "counterparty": party, "title": title}


def doc(ident, gross, day="2026-03-05", party=ALPHA, direction="sale", currency="PLN", number=None, **extra):
    return {"id": ident, "number": number or f"INV/{ident}/TEST", "date": day, "gross": gross,
            "currency": currency, "counterparty": party, "direction": direction, **extra}


def pairs(result):
    return [(m["tier"], m["bank_ids"], m["doc_ids"]) for m in result["matched"]]


def test_reference_by_number_and_ksef_id():
    ksef = "KS" + "EF-TEST-0042-AB"
    r = rc.reconcile(
        [bank("b1", "1230.00", day="2026-05-20", title="Payment fv-7/03/2026 thanks"),
         bank("b2", "-310.50", day="2026-03-06", party=BETA, title="ksef test 0042 ab")],
        [doc("d1", "1230.00", number="FV 7/03/2026"),
         doc("d2", "310.50", party=BETA, direction="purchase", ksef_id=ksef)])
    # The reference needs no date window; the purchase pairs with the outflow.
    assert pairs(r) == [("reference", ["b1"], ["d1"]), ("reference", ["b2"], ["d2"])]
    assert r["summary"]["exit_code"] == 0


def test_reference_is_not_glued_to_another_digit():
    r = rc.reconcile([bank("b1", "900.00", title="invoice 17/03/2026")],
                     [doc("d1", "450.00", number="7/03/2026")])
    assert r["amount_breaks"] == [] and r["matched"] == []
    assert [p["id"] for p in r["payment_without_document"]] == ["b1"]


def test_reference_with_other_amount_is_an_amount_break_not_a_match():
    r = rc.reconcile([bank("b1", "1200.00", title="FV 9/03/2026")],
                     [doc("d1", "1230.00", number="FV 9/03/2026"),
                      doc("d2", "1200.00")])              # same amount, inside the window
    assert r["matched"] == []
    (brk,) = r["amount_breaks"]
    assert (brk["bank_ids"], brk["doc_ids"]) == (["b1"], ["d1"])
    assert (brk["bank_amount"], brk["doc_amount"], brk["difference"]) == ("1200.00", "1230.00", "-30.00")
    # The break holds the bank line: it is not paired with the other 1200.00 silently.
    assert [q["id"] for q in r["document_without_payment"]] == ["d2"]
    (h,) = r["hypotheses"]
    assert (h["source"], h["causes"], h["status"]) == ("amount_break", ["fee"], "hypothesis")
    assert rc.exit_code(r) == 3


def test_exact_tier_window_and_direction():
    r = rc.reconcile(
        [bank("b1", "500.00", day="2026-03-08"),
         bank("b2", "500.00", day="2026-03-20")],          # 19 days after: outside the window
        [doc("d1", "500.00", day="2026-03-01"),
         doc("d2", "500.00", day="2026-03-01", direction="purchase")])   # wrong direction
    assert pairs(r) == [("exact", ["b1"], ["d1"])]
    assert r["matched"][0]["difference"] == "0.00"
    assert [p["id"] for p in r["payment_without_document"]] == ["b2"]
    assert [q["id"] for q in r["document_without_payment"]] == ["d2"]
    wider = rc.reconcile([bank("b2", "500.00", day="2026-03-20")], [doc("d1", "500.00", day="2026-03-01")], days=19)
    assert pairs(wider) == [("exact", ["b2"], ["d1"])] and wider["policy"]["days"] == 19


@pytest.mark.regression
def test_ambiguity_never_picks_and_blocks_the_close():
    # Two documents of the same amount fit one payment: a hand-made pairing once
    # chose one of them. The engine lists both and exits 4.
    r = rc.reconcile([bank("b1", "800.00")],
                     [doc("d1", "800.00", day="2026-03-04"), doc("d2", "800.00", day="2026-03-09")])
    assert r["matched"] == []
    (amb,) = r["ambiguous"]
    assert (amb["tier"], amb["bank_ids"], amb["doc_ids"]) == ("exact", ["b1"], ["d1", "d2"])
    assert amb["options"] == [{"bank_ids": ["b1"], "doc_ids": ["d1"]}, {"bank_ids": ["b1"], "doc_ids": ["d2"]}]
    assert r["payment_without_document"] == [] and r["document_without_payment"] == []
    assert rc.exit_code(r) == 4 and r["summary"]["status"] == "blocked"
    # A second payment does not break the tie either: two lines, two documents, still ambiguous.
    r2 = rc.reconcile([bank("b1", "800.00"), bank("b2", "800.00", day="2026-03-11")],
                      [doc("d1", "800.00", day="2026-03-04"), doc("d2", "800.00", day="2026-03-09")])
    assert r2["matched"] == [] and r2["summary"]["exit_code"] == 4


def test_decisions_resolve_ambiguity_and_are_recorded():
    bank_lines = [bank("b1", "800.00"), bank("b2", "800.00", day="2026-03-11")]
    docs = [doc("d1", "800.00", day="2026-03-04"), doc("d2", "800.00", day="2026-03-09")]
    r = rc.reconcile(bank_lines, docs, [{"bank_ids": ["b1"], "doc_ids": ["d2"], "by": "owner"}])
    assert pairs(r) == [("decision", ["b1"], ["d2"]), ("exact", ["b2"], ["d1"])]
    assert r["matched"][0]["by"] == "owner"
    assert r["decisions_applied"] == [{"bank_ids": ["b1"], "doc_ids": ["d2"], "by": "owner",
                                       "result": "matched", "difference": "0.00"}]
    assert r["ambiguous"] == [] and r["summary"]["exit_code"] == 0


def test_unbalanced_decision_is_a_break_and_bad_decisions_are_invalid():
    r = rc.reconcile([bank("b1", "750.00")], [doc("d1", "800.00")],
                     [{"bank_ids": ["b1"], "doc_ids": ["d1"], "by": "model"}])
    assert r["matched"] == []
    (brk,) = r["amount_breaks"]
    assert (brk["source"], brk["by"], brk["difference"]) == ("decision", "model", "-50.00")
    assert r["decisions_applied"][0]["result"] == "amount_break"
    with pytest.raises(rc.InputError):           # unknown id
        rc.reconcile([bank("b1", "750.00")], [doc("d1", "800.00")], [{"bank_ids": ["b9"], "doc_ids": ["d1"], "by": "x"}])
    with pytest.raises(rc.InputError):           # nobody named
        rc.reconcile([bank("b1", "750.00")], [doc("d1", "800.00")], [{"bank_ids": ["b1"], "doc_ids": ["d1"]}])
    with pytest.raises(rc.InputError):           # a sale against an outflow
        rc.reconcile([bank("b1", "-800.00")], [doc("d1", "800.00")], [{"bank_ids": ["b1"], "doc_ids": ["d1"], "by": "x"}])


def test_fx_tier_within_tolerance_records_the_difference():
    r = rc.reconcile(
        [bank("b1", "4310.00"), bank("b2", "-4500.00", party=BETA)],
        [doc("d1", "1000.00", currency="EUR", amount_pln="4300.00"),
         doc("d2", "1000.00", party=BETA, direction="purchase", currency="EUR", amount_pln="4300.00")])
    # 10.00 against 4300.00 is inside 3 %; 200.00 is 4.65 %, outside.
    assert pairs(r) == [("fx", ["b1"], ["d1"])]
    m = r["matched"][0]
    assert (m["difference"], m["doc_amount_pln"], m["doc_currency"]) == ("10.00", "4300.00", "EUR")
    assert [p["id"] for p in r["payment_without_document"]] == ["b2"]
    looser = rc.reconcile([bank("b2", "-4500.00", party=BETA)],
                          [doc("d2", "1000.00", party=BETA, direction="purchase", currency="EUR", amount_pln="4300.00")],
                          fx_tolerance="0.05")
    assert pairs(looser) == [("fx", ["b2"], ["d2"])] and looser["policy"]["fx_tolerance"] == "0.05"


def test_batch_tier_one_line_many_documents_and_back():
    r = rc.reconcile(
        [bank("b1", "1500.00", party=BETA, day="2026-04-30"),
         bank("b2", "300.00", party=GAMMA, day="2026-03-12"),
         bank("b3", "200.00", party=GAMMA, day="2026-03-14")],
        [doc("d1", "400.00", party=BETA), doc("d2", "500.00", party=BETA, day="2026-03-15"),
         doc("d3", "600.00", party=BETA, day="2026-03-25"), doc("d4", "600.00", party=ALPHA, day="2026-01-05"),
         doc("d5", "500.00", party=GAMMA, day="2026-01-05")])
    assert pairs(r) == [("batch", ["b1"], ["d1", "d2", "d3"]), ("batch", ["b2", "b3"], ["d5"])]
    assert [q["id"] for q in r["document_without_payment"]] == ["d4"]


def test_batch_with_two_ways_is_ambiguous():
    r = rc.reconcile([bank("b1", "1000.00", party=BETA, day="2026-05-30")],
                     [doc("d1", "400.00", party=BETA), doc("d2", "600.00", party=BETA),
                      doc("d3", "300.00", party=BETA), doc("d4", "700.00", party=BETA)])
    assert r["matched"] == []
    (amb,) = r["ambiguous"]
    assert amb["tier"] == "batch" and amb["doc_ids"] == ["d1", "d2", "d3", "d4"]
    assert sorted(o["doc_ids"] for o in amb["options"]) == [["d1", "d2"], ["d3", "d4"]]
    assert rc.exit_code(r) == 4


def test_batch_gives_up_beyond_the_bound():
    docs = [doc(f"d{i}", "10.00", party=BETA, day="2026-01-05") for i in range(41)]
    r = rc.reconcile([bank("b1", "20.00", party=BETA, day="2026-06-30")], docs)
    assert r["matched"] == [] and r["ambiguous"] == []
    assert r["batch_skipped"][0]["open_items"] == 42


def test_transposition_hypothesis():
    r = rc.reconcile([bank("b1", "1254.00", party=BETA)], [doc("d1", "1524.00", party=BETA)])
    (h,) = r["hypotheses"]
    assert (h["bank_id"], h["doc_id"], h["source"]) == ("b1", "d1", "leftover")
    assert h["difference"] == "-270.00" and int(D(h["difference"]) * 100) % 9 == 0
    assert h["causes"] == ["transposition"] and h["status"] == "hypothesis"
    assert "not a conclusion" in h["note"]


def test_fee_hypothesis_only_within_fee_max():
    r = rc.reconcile([bank("b1", "980.00", party=BETA), bank("b2", "900.00", party=GAMMA)],
                     [doc("d1", "1000.00", party=BETA), doc("d2", "1000.00", party=GAMMA)])
    assert [(h["bank_id"], h["doc_id"], h["causes"]) for h in r["hypotheses"]] == [("b1", "d1", ["fee"])]
    wide = rc.reconcile([bank("b2", "900.00", party=GAMMA)], [doc("d2", "1000.00", party=GAMMA)], fee_max="100.00")
    assert wide["hypotheses"][0]["causes"] == ["fee"] and wide["policy"]["fee_max"] == "100.00"


def test_proof_closes_on_a_mixed_month():
    bank_lines = [bank("b1", "1230.00", title="FV 1/04/2026"), bank("b2", "1200.00", title="FV 2/04/2026"),
                  bank("b3", "800.00"), bank("b4", "-4310.00", party=BETA), bank("b5", "-55.10", party=GAMMA),
                  bank("b6", "99.99", currency="EUR", party=GAMMA)]
    docs = [doc("d1", "1230.00", number="FV 1/04/2026"), doc("d2", "1230.00", number="FV 2/04/2026"),
            doc("d3", "800.00", day="2026-03-04"), doc("d4", "800.00", day="2026-03-09"),
            doc("d5", "1000.00", party=BETA, direction="purchase", currency="EUR", amount_pln="4300.00"),
            doc("d6", "70.00", party=GAMMA, direction="purchase", day="2026-01-02")]
    r = rc.reconcile(bank_lines, docs)
    proof = r["proof"]
    assert proof["closes"] is True and proof["every_item_once"] is True
    inflow_pln = proof["inflow"]["PLN"]["bank"]
    assert inflow_pln == {"total": "3230.00", "matched": "1230.00", "open": "2000.00", "closes": True}
    for flow in ("inflow", "outflow"):
        for currency, sides in proof[flow].items():
            for side in ("bank", "docs"):
                v = sides[side]
                assert D(v["total"]) == D(v["matched"]) + D(v["open"]) and v["closes"] is True
                assert all(len(v[k].split(".")[1]) == 2 for k in ("total", "matched", "open"))
    assert proof["outflow"]["EUR"]["docs"]["matched"] == "1000.00"     # the fx pair
    assert proof["inflow"]["EUR"]["bank"]["open"] == "99.99"
    assert r["summary"]["exit_code"] == 4                               # d3/d4 stay ambiguous


@pytest.mark.regression
def test_float_amount_is_rejected(tmp_path, capsys):
    # A float amount once lost a grosz on the way through JSON. Amounts are strings.
    with pytest.raises(rc.InputError, match="string"):
        rc.reconcile([bank("b1", 12.5)], [doc("d1", "12.50")])
    with pytest.raises(rc.InputError):
        rc.reconcile([bank("b1", "12.50")], [doc("d1", 12)])            # an int is no better
    with pytest.raises(rc.InputError):
        rc.reconcile([bank("b1", "12.505")], [doc("d1", "12.50")])      # sub-grosz precision
    (tmp_path / "bank.json").write_text('[{"id": "b1", "date": "2026-03-10", "amount": 12.50, '
                                        '"currency": "PLN", "counterparty": "x", "title": ""}]', encoding="utf-8")
    (tmp_path / "docs.json").write_text(json.dumps([doc("d1", "12.50")]), encoding="utf-8")
    out = tmp_path / "rec.json"
    code = rc.main(["match", "--bank", str(tmp_path / "bank.json"), "--docs", str(tmp_path / "docs.json"),
                    "--out", str(out)])
    assert code == 2 and not out.exists()
    assert "invalid input" in capsys.readouterr().err


def test_cli_writes_the_file_and_returns_the_exit_code(tmp_path, capsys):
    def run(bank_lines, docs, *extra):
        (tmp_path / "bank.json").write_text(json.dumps(bank_lines), encoding="utf-8")
        (tmp_path / "docs.json").write_text(json.dumps(docs), encoding="utf-8")
        out = tmp_path / "rec.json"
        code = rc.main(["match", "--bank", str(tmp_path / "bank.json"), "--docs", str(tmp_path / "docs.json"),
                        "--out", str(out), *extra])
        printed = json.loads(capsys.readouterr().out)
        written = json.loads(out.read_text(encoding="utf-8"))
        assert printed == written
        return code, written

    code, written = run([bank("b1", "500.00")], [doc("d1", "500.00")], "--days", "7", "--fee-max", "20.00")
    assert code == 0 and pairs(written) == [("exact", ["b1"], ["d1"])]
    assert written["policy"]["days"] == 7 and written["policy"]["fee_max"] == "20.00"
    assert written["policy"]["fx_tolerance"] == "0.03"
    code, written = run([bank("b1", "500.00")], [doc("d1", "510.00")])
    assert code == 3 and written["summary"]["exit_code"] == 3
    (tmp_path / "dec.json").write_text(json.dumps([{"bank_ids": ["b1"], "doc_ids": ["d1"], "by": "owner"}]),
                                       encoding="utf-8")
    code, written = run([bank("b1", "500.00")], [doc("d1", "500.00", day="2026-01-01")],
                        "--decisions", str(tmp_path / "dec.json"))
    assert code == 0 and written["decisions_applied"][0]["by"] == "owner"
