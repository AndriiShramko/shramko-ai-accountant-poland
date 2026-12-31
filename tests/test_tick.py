"""The free daily gate: tiers, one message per tier, retry after a failed delivery."""
import importlib.util
import json
from datetime import date
from pathlib import Path

import pytest

from shramko_ksiegowy import calendar_pl, ledger as L

ROOT = Path(__file__).resolve().parent.parent


@pytest.fixture
def tick():
    spec = importlib.util.spec_from_file_location("ksiegowy_tick", ROOT / "scripts" / "tick" / "ksiegowy_tick.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture
def home(tmp_path, monkeypatch):
    monkeypatch.setenv("SHRAMKO_KSIEGOWY_CONFIG", str(tmp_path / "no-config.yaml"))
    monkeypatch.delenv("SHRAMKO_LEDGER_HOME", raising=False)
    return tmp_path / "ledger"


def test_tiers(tick):
    assert [tick.tier_of(n) for n in (6, 5, 4, 3, 2, 0, -1)] == [None, 5, 5, 3, 3, 3, "overdue"]


def test_message_is_russian_and_has_no_amounts(tick):
    rows = calendar_pl.legal_deadlines(date(2027, 2, 17), date(2027, 2, 22))
    keys, text = tick.due_messages(rows, date(2027, 2, 17), {}, None)[0]
    assert keys == "2027-02-22|5"
    assert "пн 22.02" in text and "с данными Mały ZUS Plus" in text and "Аванс PIT за 2027-01" in text


def test_pit28_is_named_beside_another_open_line_and_never_calls_alone(tick, monkeypatch):
    rows = calendar_pl.legal_deadlines(date(2027, 4, 30), date(2027, 4, 30))
    ((_, text),) = tick.due_messages(rows, date(2027, 4, 27), {}, None)
    assert "PIT-36 за 2026 (шкала)" in text and "PIT-28 за 2026, только для тех, кто на ryczałt" in text
    monkeypatch.setattr(tick, "recorded", lambda led, row: row["code"] != "pit28")
    assert tick.due_messages(rows, date(2027, 4, 27), {}, None) == []


def test_one_message_per_tier_and_a_missed_run_is_made_up(tick, home):
    sent, send_log = [], []

    def send(text):
        send_log.append(text)
        return True, ""

    tick.run(date(2026, 11, 15), {}, home, send)                  # D-5 for the 20th
    assert len(send_log) == 1 and "20.11" in send_log[0]
    tick.run(date(2026, 11, 16), {}, home, send)                  # D-4: already told
    assert len(send_log) == 1
    tick.run(date(2026, 11, 19), {}, home, send)                  # D-3 was missed: told now
    assert len(send_log) == 2 and "1 дн." in send_log[1]
    tick.run(date(2026, 11, 20), {}, home, send)
    assert len(send_log) == 3 and "25.11" in send_log[2]          # D-5 for the 25th, the 20th stays silent
    assert sent == []
    assert json.loads((home / "tick" / "heartbeat.json").read_text(encoding="utf-8"))["failed"] == 0


def test_failed_delivery_is_retried(tick, home):
    assert tick.run(date(2026, 11, 15), {}, home, lambda text: (False, "telegram: HTTP 500")) == 1
    log = []
    assert tick.run(date(2026, 11, 15), {}, home, lambda text: (log.append(text) or True, "")) == 0
    assert len(log) == 1


def test_dry_run_sends_and_remembers_nothing(tick, home, capsys):
    def send(text):
        raise AssertionError("must not send")

    assert tick.run(date(2026, 11, 15), {}, home, send, dry_run=True) == 0
    assert "Бухгалтерия: 5 дн. до срока, пт 20.11" in capsys.readouterr().out
    assert not (home / "tick" / "sent.json").exists()


def test_what_the_ledger_shows_as_done_is_left_out(tick, home):
    with L.Ledger(home, write=True) as led:
        led.add_filing("2026-10", "DRA", "2026-11-10", "UPO-1")
        led.add_filing("2026-10", "JPK_V7M", "2026-11-10", "UPO-2")
        pid = led.add_payment("2026-10", "pit", "PIT 10", "100", "2026-11-20", "tax")
        led.mark_paid(pid, "2026-11-10")
        led.mark_paid(led.add_payment("2026-10", "zus", "ZUS 10", "1500", "2026-11-20", "zus"), "2026-11-10")
    sent = []
    tick.run(date(2026, 11, 15), {}, home, lambda text: (sent.append(text) or True, ""))
    log = [t for t in sent if "ПРОСРОЧЕНО" not in t]              # 2026-09 is overdue: its own messages
    assert len(log) == 1 and "KPiR" in log[0]
    assert "ZUS" not in log[0] and "Аванс" not in log[0]
    tick.run(date(2026, 11, 20), {}, home, lambda text: (sent.append(text) or True, ""))
    log = [t for t in sent if "ПРОСРОЧЕНО" not in t]
    assert len(log) == 2 and "KPiR" in log[1] and "JPK" not in log[1]   # the 25th is filed, the 20th keeps KPiR


def test_settings_from_the_env_file_and_the_token_stays_out_of_errors(tick, tmp_path, monkeypatch):
    env = tmp_path / "config.env"
    env.write_text('TELEGRAM_BOT_TOKEN="abc"\nTELEGRAM_CHAT_ID=42\n', encoding="utf-8")
    monkeypatch.delenv("TELEGRAM_BOT_TOKEN", raising=False)
    monkeypatch.delenv("TELEGRAM_CHAT_ID", raising=False)
    assert tick.telegram_settings({"telegram_env": str(env)}) == ("abc", "42")
    assert tick.telegram_settings({}) == (None, None)

    def refuse(url, **_):
        raise tick.urllib.error.HTTPError(url, 401, "Unauthorized", {}, None)

    monkeypatch.setattr(tick.urllib.request, "urlopen", refuse)
    ok, reason = tick.telegram("abc", "getMe")
    assert (ok, reason) == (False, "telegram: HTTP 401")


@pytest.mark.regression
def test_vat_ue_vat_payment_and_overdue_are_checked(tick, home):
    reg = [{"number": "S/1", "issue_date": "2026-10-04", "currency": "PLN", "net": "1000.00", "vat": "230.00",
            "pit": "revenue", "vat_treatment": "domestic_23"},
           {"number": "E/1", "issue_date": "2026-10-05", "currency": "PLN", "net": "500.00", "vat": "0",
            "pit": "revenue", "vat_treatment": "services_eu_28b", "counterparty_vat_id": "BE0999999999",
            "counterparty_country": "BE"}]
    jpk, zus = {"code": "jpk", "period": "2026-10"}, {"code": "zus", "period": "2026-10"}
    with L.Ledger(home, write=True) as led:
        led.import_register(reg, "2026-10", state={"period": "2026-10", "cumulative_income_before": "0"})
        led.run_close("2026-10")
        led.add_filing("2026-10", "JPK_V7M", "2026-11-20", "UPO-1")
        led.add_filing("2026-10", "DRA", "2026-11-20", "UPO-2")
        assert not tick.recorded(led, jpk)                          # VAT-UE missing
        led.add_filing("2026-10", "VAT-UE", "2026-11-20", "UPO-3")
        assert not tick.recorded(led, jpk)                          # the VAT of 230 is not paid
        assert not tick.recorded(led, zus)                          # DRA filed, ZUS not paid
        vat_payment = led.add_payment("2026-10", "vat", "VAT 10", "230", "2026-11-25", "tax")
    sent = []

    def send(text):
        sent.append(text)
        return True, ""

    tick.run(date(2026, 11, 26), {}, home, send)
    tick.run(date(2026, 11, 27), {}, home, send)
    late = [t for t in sent if "ПРОСРОЧЕНО" in t and "25.11" in t]
    assert len(late) == 2 and "JPK_V7M" in late[0]                 # every day after the deadline
    with L.Ledger(home, write=True) as led:
        led.mark_paid(vat_payment, "2026-11-27")
        assert tick.recorded(led, jpk)
    sent.clear()
    tick.run(date(2026, 11, 28), {}, home, send)
    assert not [t for t in sent if "25.11" in t]
