"""Ledger: append-only SQLite, period lock, single writer, canonical JSONL round trip.
Synthetic data only (PLN, so no network)."""
import json
import sqlite3
from decimal import Decimal as D

import pytest

from shramko_ksiegowy import ledger as L
from shramko_ksiegowy.close import close_month
from tests.ksef_helpers import checked, pulled, synthetic_nip

SELLER_NIP = synthetic_nip("111222333")

REGISTER = [
    {"number": "S/1", "issue_date": "2026-09-04", "currency": "PLN", "net": "10000.00", "vat": "2300.00",
     "pit": "revenue", "vat_treatment": "domestic_23", "counterparty_name": "Klient Testowy",
     "counterparty_vat_id": "1234563218"},
    {"number": "K/1", "issue_date": "2026-09-08", "currency": "PLN", "net": "1000.00", "vat": "230.00",
     "pit": "cost", "vat_treatment": "other", "counterparty_name": "Dostawca Testowy",
     "counterparty_vat_id": SELLER_NIP},
    {"number": "K/2", "issue_date": "2026-09-09", "currency": "PLN", "net": "100.00", "vat": "23.00",
     "pit": "cost", "vat_treatment": "other", "deductible": False},
]
STATE = {"period": "2026-09", "cumulative_income_before": "40000", "advances_due_before": "1200",
         "social_deduction": "1000", "depreciation_month": "500", "vat_carryover": "100",
         "social_paid_this_month": "0", "zus_social_base": "3000.00", "previous_month_income": "-500",
         "vat_carryover_source": "synthetic test: UPO of the previous period", "zus_chorobowe": True}


@pytest.fixture
def home(tmp_path, monkeypatch):
    monkeypatch.setenv("SHRAMKO_KSIEGOWY_CONFIG", str(tmp_path / "no-config.yaml"))
    monkeypatch.delenv("SHRAMKO_LEDGER_HOME", raising=False)
    return tmp_path / "ledger"


@pytest.fixture
def led(home):
    with L.Ledger(home, write=True) as x:
        yield x


def filled(led):
    led.import_register(REGISTER, "2026-09", state=STATE)
    pulled(led.home, "2026-09")
    checked(led.home, "2026-09", REGISTER)
    return led


def test_refuses_inside_git_worktree(tmp_path, monkeypatch):
    monkeypatch.setenv("SHRAMKO_KSIEGOWY_CONFIG", str(tmp_path / "no-config.yaml"))
    (tmp_path / "repo" / ".git").mkdir(parents=True)
    with pytest.raises(L.LedgerError, match="git worktree"):
        L.Ledger(tmp_path / "repo" / "books", write=True)
    assert not (tmp_path / "repo" / "books").exists()


def test_home_from_env_then_config(tmp_path, monkeypatch):
    cfg = tmp_path / "cfg.yaml"
    cfg.write_text(f"ledger_home: {tmp_path / 'from-config'}\n", encoding="utf-8")
    monkeypatch.setenv("SHRAMKO_KSIEGOWY_CONFIG", str(cfg))
    monkeypatch.delenv("SHRAMKO_LEDGER_HOME", raising=False)
    assert L.ledger_home() == tmp_path / "from-config"
    monkeypatch.setenv("SHRAMKO_LEDGER_HOME", str(tmp_path / "from-env"))
    assert L.ledger_home() == tmp_path / "from-env"


def test_import_status_and_counterparties(led):
    s = led.import_register(REGISTER, "2026-09", state=STATE)
    assert (s["added"], s["revised"], s["unchanged"]) == (3, 0, 0)
    assert led.status("2026-09") == "classified"
    assert [h["status"] for h in led.status_history("2026-09")] == ["collected", "classified"]
    assert led.register("2026-09") == REGISTER
    assert {r["key"] for r in led.rows("SELECT key FROM counterparties")} == {"1234563218", SELLER_NIP}
    # same register again: nothing new
    assert led.import_register(REGISTER, "2026-09")["unchanged"] == 3
    assert len(led.rows("SELECT * FROM revisions")) == 3


def test_unclassified_document_keeps_period_collected(led):
    led.import_register([{"number": "X/1", "issue_date": "2026-09-01", "net": "1.00"}], "2026-09")
    assert led.status("2026-09") == "collected"


def test_change_is_a_new_revision_with_a_reason(led):
    filled(led)
    changed = [dict(REGISTER[0], net="9000.00", vat="2070.00")] + REGISTER[1:]
    with pytest.raises(L.LedgerError, match="reason"):
        led.import_register(changed, "2026-09")
    s = led.import_register(changed, "2026-09", reason="correction invoice received")
    assert s["revised"] == 1
    revs = led.rows("SELECT rev, reason FROM revisions WHERE doc_id = '2026-09/S/1' ORDER BY rev")
    assert [(r["rev"], r["reason"]) for r in revs] == [(1, "imported"), (2, "correction invoice received")]
    assert led.register("2026-09")[0]["net"] == "9000.00"


def test_void_missing_needs_reason_and_keeps_history(led):
    filled(led)
    s = led.import_register(REGISTER[:2], "2026-09")
    assert s["missing"] == ["2026-09/K/2"]
    with pytest.raises(L.LedgerError, match="reason"):
        led.import_register(REGISTER[:2], "2026-09", void_missing=True)
    led.import_register(REGISTER[:2], "2026-09", reason="private purchase", void_missing=True)
    assert [e["number"] for e in led.register("2026-09")] == ["S/1", "K/1"]
    assert len(led.documents("2026-09", include_void=True)) == 3


def test_floats_become_exact_decimal_text(led, tmp_path):
    p = tmp_path / "reg.json"
    p.write_text('[{"number": "F/1", "net": 1357.91, "vat": 0.1, "pit": "revenue", "vat_treatment": null}]',
                 encoding="utf-8")
    led.import_register(L.read_json(p), "2026-09")
    e = led.register("2026-09")[0]
    assert e["net"] == "1357.91" and e["vat"] == "0.1"
    with pytest.raises(TypeError):
        L.normalize_entry({"number": "F/2", "net": 0.1})


def test_append_only_triggers(led):
    filled(led)
    pid = led.add_payment("2026-09", "zus", "ZUS 09", "100.00", "2026-10-20", "zus")
    for sql in ("UPDATE revisions SET data = '{}'", "DELETE FROM revisions", "UPDATE payments SET amount = '1'",
                "DELETE FROM documents", "UPDATE periods SET status = 'archived'", "DELETE FROM states"):
        with pytest.raises(sqlite3.DatabaseError, match="append-only"):
            led.conn.execute(sql)
    led.mark_paid(pid, "2026-10-19")
    cur = led.current_payments()
    assert len(cur) == 1 and cur[0]["paid_on"] == "2026-10-19" and cur[0]["supersedes"] == pid
    assert len(led.rows("SELECT * FROM payments")) == 2


def test_money_is_text(led):
    with pytest.raises(L.LedgerError):
        led.add_payment("2026-09", "pit", "PIT", "12,5x")
    with pytest.raises(sqlite3.DatabaseError):
        led.conn.execute("INSERT INTO payments (period, kind, label, amount, created_at) VALUES ('2026-09','pit','x',12.5,'t')")
    led.add_payment("2026-09", "pit", "PIT", "855")
    assert led.rows("SELECT typeof(amount) AS t FROM payments")[0]["t"] == "text"


def test_single_writer(home):
    with L.Ledger(home, write=True):
        with pytest.raises(L.LedgerBusy):
            L.Ledger(home, write=True)
    with L.Ledger(home, write=True):           # released after close
        pass


def test_reader_is_read_only(led, home):
    filled(led)
    with L.Ledger(home) as ro:
        assert ro.register("2026-09") == REGISTER
        with pytest.raises(sqlite3.OperationalError):
            ro.conn.execute("INSERT INTO meta VALUES ('x', 'y')")


def test_close_from_ledger_equals_engine(led):
    filled(led)
    r = led.run_close("2026-09")
    assert r.pop("ksef_pull")["problems"] == []
    assert r.pop("inputs")["register_sha256"] == led.register_sha256("2026-09")
    assert r.pop("counterparty_checks") == {"problems": [], "warnings": [], "notes": []}
    assert r == close_month(REGISTER, STATE)
    assert r["income"] == "8377.00" and r["vat_to_pay"] == "1970"
    # ZUS for the month itself: social on the base (no Fundusz Pracy below the minimum wage) + minimum health
    z = r["zus_this_month"]
    assert z["social"] == "949.20" and z["health"] == "432.54" and z["total"] == "1381.74"
    assert led.latest_close("2026-09")["mode"] == "draft" and led.status("2026-09") == "classified"


def test_final_close_requires_answered_questions(led):
    filled(led)
    q = led.add_decision("VAT", "carry-over P_62 from the previous UPO?", period="2026-09")
    with pytest.raises(L.LedgerError, match="open questions"):
        led.run_close("2026-09", final=True)
    led.answer(q, "100 zł, UPO checked")
    assert led.open_decisions("2026-09") == []
    led.run_close("2026-09", final=True)
    assert led.status("2026-09") == "closed"


def test_filing_upo_archive_and_lock(led):
    filled(led)
    led.run_close("2026-09", final=True)
    with pytest.raises(L.LedgerError, match="UPO"):
        led.archive("2026-09")
    with pytest.raises(L.LedgerError, match="UPO"):
        led.add_filing("2026-09", "JPK_V7M", "2026-10-22", "")
    led.add_filing("2026-09", "JPK_V7M", "2026-10-22", "UPO-TEST-1")
    assert led.status("2026-09") == "closed"                   # a month with ZUS needs its DRA too
    led.add_filing("2026-09", "DRA", "2026-10-15", "UPO-TEST-DRA")
    assert led.status("2026-09") == "filed"
    led.archive("2026-09")
    assert led.status("2026-09") == "archived"
    for action in (lambda: led.import_register([dict(REGISTER[0], number="S/2")], "2026-09"),
                   lambda: led.add_state("2026-09", dict(STATE, vat_carryover="0"), "late change"),
                   lambda: led.add_decision("x", "y", period="2026-09"),
                   lambda: led.run_close("2026-09"),
                   lambda: led.conn.execute("INSERT INTO revisions (doc_id, rev, data, sha256, reason, created_at) "
                                            "VALUES ('2026-09/S/1', 9, '{}', 'x', 'r', 't')")):
        with pytest.raises(sqlite3.DatabaseError, match="locked"):
            action()
    # money movements are separate facts: a payment can still be recorded
    led.add_payment("2026-09", "pit", "PIT 09", "885", "2026-10-20", "tax", paid_on="2026-10-20")
    # another period is not affected
    led.import_register(REGISTER[:1], "2026-10")


def test_vat_ue_needs_its_own_upo(led):
    reg = [{"number": "E/1", "issue_date": "2026-09-02", "currency": "PLN", "net": "500.00", "vat": "0",
            "pit": "revenue", "vat_treatment": "services_eu_28b", "counterparty_vat_id": "BE0999999999"}]
    no_zus = {k: v for k, v in STATE.items() if k not in ("zus_social_base", "zus_chorobowe", "previous_month_income")}
    led.import_register(reg, "2026-09", state=no_zus)
    pulled(led.home, "2026-09")
    checked(led.home, "2026-09", reg)
    led.run_close("2026-09", final=True)
    assert led.required_forms("2026-09") == ["JPK_V7M", "VAT-UE"]
    led.add_filing("2026-09", "JPK_V7M", "2026-10-22", "UPO-1")
    assert led.status("2026-09") == "closed"
    led.add_filing("2026-09", "VAT-UE", "2026-10-22", "UPO-2")
    assert led.status("2026-09") == "filed"


def _full(led):
    filled(led)
    led.import_register([dict(REGISTER[0], net="9000.00")] + REGISTER[1:], "2026-09", reason="correction")
    led.answer(led.add_decision("PIT", "deduct social ZUS?", period="2026-09", due_date="2026-10-20"), "yes, confirmed")
    led.add_decision("ROK", "tax form for 2027?", due_date="2026-12-31")         # global, stays open
    q = led.add_decision("ZUS", "wakacje składkowe in November?", due_date="2026-10-31")
    led.answer(q, "yes")
    led.run_close("2026-09", final=True)
    led.add_filing("2026-09", "JPK_V7M", "2026-10-22", "UPO-TEST-1")
    led.add_filing("2026-09", "DRA", "2026-10-15", "UPO-TEST-DRA")
    pid = led.add_payment("2026-09", "zus", "ZUS 09", "1380.84", "2026-10-20", "zus")
    led.mark_paid(pid, "2026-10-20")
    led.import_register(REGISTER[:2], "2026-10", state=dict(STATE, period="2026-10"))
    led.answer(led.add_decision("VAT", "?", period="2026-09"), "done")
    led.archive("2026-09")
    return led


def test_export_import_round_trip(led, tmp_path, home):
    _full(led)
    out = tmp_path / "export"
    for p in led.periods():
        led.export_jsonl(p, out)
    first = (out / "2026-09.jsonl").read_bytes()
    led.export_jsonl("2026-09", out)
    assert (out / "2026-09.jsonl").read_bytes() == first               # deterministic
    lines = [json.loads(x) for x in first.decode("utf-8").splitlines()]
    assert lines[0]["prev"] == L.GENESIS and all(b["prev"] == a["sha256"] for a, b in zip(lines, lines[1:]))
    assert all(list(x) == sorted(x) for x in lines)                      # sorted keys
    with L.Ledger(tmp_path / "restored", write=True) as copy:
        for p in ("2026-10", "2026-09"):                                 # any order
            copy.import_jsonl(out, p)
        assert copy.dump() == led.dump()
        assert copy.status("2026-09") == "archived"
        with pytest.raises(sqlite3.DatabaseError, match="locked"):     # the lock survives the round trip
            copy.add_state("2026-09", dict(STATE, vat_carryover="0"), "x")
        assert copy.import_jsonl(out, "2026-10") == 0                    # idempotent


def test_import_refuses_tampered_export(led, tmp_path):
    filled(led)
    out = tmp_path / "export"
    led.export_jsonl("2026-09", out)
    f = out / "2026-09.jsonl"
    good = f.read_text(encoding="utf-8")
    f.write_text(good.replace("10000.00", "1000.00", 1), encoding="utf-8", newline="\n")
    with L.Ledger(tmp_path / "r1", write=True) as copy, pytest.raises(L.LedgerError, match="MANIFEST"):
        copy.import_jsonl(out, "2026-09")
    # recompute the file hash in the manifest: the chain itself still catches the edit
    m = json.loads((out / "MANIFEST.json").read_text(encoding="utf-8"))
    m["files"]["2026-09.jsonl"]["sha256"] = L.sha256(f.read_text(encoding="utf-8"))
    (out / "MANIFEST.json").write_text(json.dumps(m), encoding="utf-8")
    with L.Ledger(tmp_path / "r2", write=True) as copy, pytest.raises(L.LedgerError, match="chain broken"):
        copy.import_jsonl(out, "2026-09")


def test_cli_import_close_export(home, tmp_path, capsys):
    reg = tmp_path / "register.json"
    reg.write_text(json.dumps(REGISTER), encoding="utf-8")
    st = tmp_path / "state.yaml"
    st.write_text("\n".join(f"{k}: '{v}'" for k, v in STATE.items()), encoding="utf-8")
    base = ["--home", str(home)]
    assert L.main(base + ["import-register", str(reg), "--period", "2026-09", "--state", str(st)]) == 0
    assert L.main(base + ["close", "--period", "2026-09"]) == 0
    assert "vat_to_pay: 1970" in capsys.readouterr().out
    assert L.main(base + ["export-jsonl", "--period", "2026-09", "--out", str(tmp_path / "x")]) == 0
    assert L.main(base + ["status"]) == 0
    assert "2026-09: classified" in capsys.readouterr().out
    assert L.main(base + ["archive", "--period", "2026-09"]) == 1          # not filed: refused, exit 1


@pytest.mark.regression
def test_carryover_must_equal_the_previous_p62(led):
    aug = [{"number": "K/8", "issue_date": "2026-08-10", "currency": "PLN", "net": "1000.00", "vat": "230.00",
            "pit": "cost", "vat_treatment": "other", "counterparty_vat_id": SELLER_NIP}]
    led.import_register(aug, "2026-08", state=dict(STATE, period="2026-08", vat_carryover="0"))
    pulled(led.home, "2026-08")
    checked(led.home, "2026-08", aug)
    assert led.run_close("2026-08", final=True)["vat"]["P_62"] == "230"
    filled(led)                                                   # its state says vat_carryover 100
    with pytest.raises(L.LedgerError, match="differs from P_62 230 of the final close of 2026-08"):
        led.run_close("2026-09", final=True)
    led.add_state("2026-09", dict(STATE, vat_carryover="230"), "carry-over from the final close of 2026-08")
    led.run_close("2026-09", final=True)
    led.add_filing("2026-08", "JPK_V7M", "2026-09-22", "UPO-TEST-8", p62="200")    # what was filed wins
    assert led.previous_p62("2026-09") == (D("200"), "the filed JPK_V7M of 2026-08 (UPO UPO-TEST-8)")


@pytest.mark.regression
def test_dra_is_required_and_archive_waits_for_payments(led):
    filled(led)                                                   # the state computes ZUS for the month
    led.run_close("2026-09", final=True)
    assert led.required_forms("2026-09") == ["JPK_V7M", "DRA"]
    led.add_filing("2026-09", "JPK_V7M", "2026-10-22", "UPO-1")
    assert led.status("2026-09") == "closed"
    led.add_filing("2026-09", "DRA", "2026-10-15", "UPO-2")
    assert led.status("2026-09") == "filed"
    pid = led.add_payment("2026-09", "vat", "VAT 09", "1970", "2026-10-26", "tax")
    with pytest.raises(L.LedgerError, match="unpaid payments: #1 VAT 09"):
        led.archive("2026-09")
    led.mark_paid(pid, "2026-10-26")
    led.archive("2026-09")
