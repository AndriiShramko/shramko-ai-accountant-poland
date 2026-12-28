"""The generated status note: synthetic ledger and month notes."""
from datetime import date, datetime, timezone

import pytest

from shramko_ksiegowy import calendar_pl, ledger as L, status_note as S

STATE = {"period": "2026-09", "cumulative_income_before": "0", "advances_due_before": "0"}
DOC = {"number": "S/1", "issue_date": "2026-09-04", "currency": "PLN", "net": "1000.00", "vat": "230.00",
       "pit": "revenue", "vat_treatment": "domestic_23"}
NOTE = """---
type: area
status: active
created: 2026-10-01
summary: "Месяц"
period: 2026-10
stage: collected
responsible: Jan Testowy
---

| Форма | Срок | Подано | UPO | Оплачено |
|---|---|---|---|---|
| ZUS DRA | 20.11 | — | — | — |
| PIT | 20.11 | подано | — | оплачено 20.11 |
"""


@pytest.fixture
def led(tmp_path, monkeypatch):
    monkeypatch.setenv("SHRAMKO_KSIEGOWY_CONFIG", str(tmp_path / "no-config.yaml"))
    monkeypatch.delenv("SHRAMKO_LEDGER_HOME", raising=False)
    with L.Ledger(tmp_path / "ledger", write=True) as x:
        x.import_register([DOC], "2026-09", state=STATE)
        x.run_close("2026-09")
        x.add_filing("2026-09", "JPK_V7M", "2026-10-26", "UPO-TEST")
        x.add_payment("2025-02", "pit", "TEST label", "100", "2025-03-20", "tax")
        yield x


def test_month_note_is_read(tmp_path):
    p = tmp_path / "JDG 2026-10.md"
    p.write_text(NOTE, encoding="utf-8")
    note = S.read_month_note(p)
    assert note["period"] == "2026-10" and note["responsible"] == "Jan Testowy"
    assert note["forms"]["PIT"] == {"deadline": "20.11", "filed": "подано", "upo": "—", "paid": "оплачено 20.11"}


def test_build_joins_the_ledger_and_the_notes(tmp_path, led):
    year = tmp_path / "Годы" / "2026"
    year.mkdir(parents=True)
    (year / "JDG 2026-10.md").write_text(NOTE, encoding="utf-8")
    text = S.build(led, S.month_notes(tmp_path / "Годы"), date(2026, 11, 6), "2026-11-06",
                   datetime(2026, 11, 6, tzinfo=timezone.utc))
    assert text.startswith("---\ntype: state\n")
    assert "generated: shramko_ksiegowy.status_note" in text
    assert "| 2026-11-20 | ZUS: DRA и оплата за 2026-10 | 14 |" in text
    assert "| [[JDG 2026-10]] | Jan Testowy | collected | 0 (0) | 0 | — | подано; оплачено 20.11 | — | — |" in text
    assert "| 2026-09 | — | filed | 1 (0) | 0 | не нужен | — | UPO UPO-TEST | не нужен |" in text
    assert "| 2025-02 | TEST label | 100 | 2025-03-20 |" in text
    assert "без закрытия: 2026-01" in text
    assert "heartbeat не найден" in text


def test_cli_writes_and_keeps_created(tmp_path, monkeypatch):
    monkeypatch.setenv("SHRAMKO_KSIEGOWY_CONFIG", str(tmp_path / "no-config.yaml"))
    monkeypatch.delenv("SHRAMKO_LEDGER_HOME", raising=False)
    home = tmp_path / "ledger"
    with L.Ledger(home, write=True) as x:
        x.import_register([DOC], "2026-09", state=STATE)
    years = tmp_path / "Годы"
    years.mkdir()
    out = tmp_path / "status.md"
    out.write_text("---\ncreated: 2026-01-02\n---\n", encoding="utf-8")
    assert S.main(["--years", str(years), "--out", str(out), "--home", str(home), "--today", "2026-11-06"]) == 0
    text = out.read_text(encoding="utf-8")
    assert "created: 2026-01-02" in text and "updated: 2026-11-06" in text


def test_cli_needs_paths(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("SHRAMKO_KSIEGOWY_CONFIG", str(tmp_path / "no-config.yaml"))
    assert S.main([]) == 1
    assert "finance_years" in capsys.readouterr().err


@pytest.mark.regression
def test_a_missing_form_reads_differently_from_one_not_required(led):
    led.import_register([dict(DOC, issue_date="2026-08-04")], "2026-08",
                        state={"period": "2026-08", "cumulative_income_before": "0", "zus_social_base": "3000.00"})
    led.run_close("2026-08")
    today = date(2026, 11, 6)
    row = next(r for r in S.period_rows(led, {}, today) if r.startswith("| 2026-08 |"))
    dra = calendar_pl.monthly_deadline(2026, 9, 20)
    assert f"❌ не подано, срок {dra.isoformat()}, просрочено {(today - dra).days} дн." in row
    assert row.count("❌ не подано") == 2 and row.endswith("| не нужен |")   # JPK_V7M missing, VAT-UE not needed
