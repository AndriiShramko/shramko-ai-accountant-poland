"""ksiegowy-tick: a free daily gate, no language model, no tokens.

Windows Task Scheduler runs it once a day. It lists the statutory deadlines and, 5 and
3 days before one, sends the owner a Telegram message with what is due and what the
ledger does not show as done. Each message goes out once: a run that was missed is made
up on the next one, a failed delivery is retried on the next run.

  python scripts/tick/ksiegowy_tick.py                  the daily run
  python scripts/tick/ksiegowy_tick.py --dry-run        print the message, send nothing, remember nothing
  python scripts/tick/ksiegowy_tick.py --check          are the Telegram settings there and working (getMe), nothing is sent

Telegram settings: TELEGRAM_BOT_TOKEN and TELEGRAM_CHAT_ID from a private env file
(`telegram_env` in ~/.shramko_ksiegowy.yaml), the environment on top. The token goes
only into the request: it is never printed or logged.
State: <ledger_home>/tick/sent.json, heartbeat.json. Install: docs/ksiegowy-tick.md.
"""
import argparse
import json
import os
import sys
import urllib.error
import urllib.parse
import urllib.request
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from shramko_ksiegowy import calendar_pl  # noqa: E402
from shramko_ksiegowy.ledger import Ledger, LedgerError, ledger_home, load_config  # noqa: E402

WEEKDAYS = ("пн", "вт", "ср", "чт", "пт", "сб", "вс")
LABELS = {
    "zus": "ZUS: DRA и оплата за {period}", "pit": "Аванс PIT за {period}", "kpir": "Записи KPiR за {period}",
    "jpk": "JPK_V7M и VAT за {period}, VAT-UE если были операции в ЕС", "pit36": "PIT-36 за {period}",
    "jpk_pkpir": "JPK_PKPIR и JPK_ST за {period}", "spis": "Spis z natury на конец {period}",
}
NOTES = {"sus.mzp.data_in_january_dra": " (с данными Mały ZUS Plus)", "zdr.annual_settlement": " (с годовым расчётом здоровья)"}
FILING_OF = {"jpk": "JPK_V7M", "zus": "DRA", "pit36": "PIT-36", "jpk_pkpir": "JPK_PKPIR"}
TIMEOUT_S = 25


def tier_of(days_left: int):
    """5 for the first reminder, 3 for the second, None outside the window."""
    if 0 <= days_left <= 3:
        return 3
    if 3 < days_left <= 5:
        return 5
    return None


def recorded(led, row: dict) -> bool:
    """Does the ledger show this obligation as done? Without a ledger nothing is done."""
    if led is None:
        return False
    form = FILING_OF.get(row["code"])
    if form:
        return any(f["form"] == form for f in led.filings(row["period"]))
    if row["code"] == "pit":
        return any(p["period"] == row["period"] and p["kind"] == "pit" and p["paid_on"] for p in led.current_payments())
    return False


def message(when: date, days_left: int, rows: list) -> str:
    head = f"Бухгалтерия: {days_left} дн. до срока, {WEEKDAYS[when.weekday()]} {when:%d.%m}"
    lines = [head]
    for row in rows:
        label = LABELS.get(row["code"], row["what"]).format(period=row["period"]) + NOTES.get(row["rule_id"], "")
        lines.append(f"- {label}")
    lines.append("В ledger не отмечено как сделанное. Дальше: /ksiegowy.")
    return "\n".join(lines)


def due_messages(rows: list, today: date, sent: dict, led) -> list:
    """(key, text) for each deadline date that is due a reminder and not reminded yet."""
    by_date = {}
    for row in rows:
        by_date.setdefault(row["date"], []).append(row)
    out = []
    for when, group in sorted(by_date.items()):
        days_left = (when - today).days
        tier = tier_of(days_left)
        key = f"{when.isoformat()}|{tier}"
        if tier is None or key in sent:
            continue
        open_rows = [r for r in group if not recorded(led, r)]
        if open_rows:
            out.append((key, message(when, days_left, open_rows)))
    return out


def read_json(path: Path) -> dict:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def telegram_settings(config: dict) -> tuple:
    """(token, chat id) or (None, None)."""
    values = {}
    env_file = config.get("telegram_env")
    if env_file and Path(env_file).exists():
        for line in Path(env_file).read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, v = line.split("=", 1)
                values[k.strip()] = v.strip().strip('"').strip("'")
    values.update(os.environ)
    token, chat = values.get("TELEGRAM_BOT_TOKEN"), values.get("TELEGRAM_CHAT_ID")
    return (token, str(chat)) if token and chat else (None, None)


def telegram(token: str, method: str, **params) -> tuple:
    """(ok, reason). The URL carries the token, so the reason holds only the type of the error."""
    data = urllib.parse.urlencode(params).encode("utf-8") if params else None
    try:
        with urllib.request.urlopen(f"https://api.telegram.org/bot{token}/{method}", data=data, timeout=TIMEOUT_S) as r:
            ok = bool(json.loads(r.read().decode("utf-8")).get("ok"))
        return ok, "" if ok else "telegram: not ok"
    except urllib.error.HTTPError as e:
        return False, f"telegram: HTTP {e.code}"
    except (urllib.error.URLError, OSError, ValueError) as e:
        return False, f"telegram: {type(e).__name__}"


def run(today: date, config: dict, home: Path, send, dry_run: bool = False, rws: str = None) -> int:
    rows = calendar_pl.legal_deadlines(today, today + timedelta(days=5), rws)
    tick_dir = home / "tick"
    sent = read_json(tick_dir / "sent.json")
    led = None
    try:
        led = Ledger(home)
    except LedgerError:
        pass                                   # no ledger: remind about everything
    try:
        messages = due_messages(rows, today, sent, led)
    finally:
        if led is not None:
            led.close()
    failed = 0
    for key, text in messages:
        if dry_run:
            print(text + "\n")
            continue
        ok, reason = send(text)
        if ok:
            sent[key] = datetime.now(timezone.utc).replace(microsecond=0).isoformat()
        else:
            failed += 1
            print(f"not delivered: {reason}", file=sys.stderr)
    if not dry_run:
        tick_dir.mkdir(parents=True, exist_ok=True)
        (tick_dir / "sent.json").write_text(json.dumps(sent, ensure_ascii=False, indent=1), encoding="utf-8")
        (tick_dir / "heartbeat.json").write_text(json.dumps(
            {"last_run": datetime.now(timezone.utc).isoformat(), "messages": len(messages), "failed": failed}), encoding="utf-8")
    print(f"tick: {len(messages)} reminder(s), {failed} failed")
    return 1 if failed else 0


def main(argv=None):
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(description="Free daily gate of the AI accountant.")
    ap.add_argument("--dry-run", action="store_true", help="print the messages, send nothing, remember nothing")
    ap.add_argument("--check", action="store_true", help="check the Telegram settings, nothing is sent")
    ap.add_argument("--today", help="YYYY-MM-DD (default: today)")
    ap.add_argument("--rws", help="free month YYYY-MM while the RWS application is still open")
    a = ap.parse_args(argv)
    config = load_config()
    token, chat = telegram_settings(config)
    if a.check:
        if not token:
            print("no Telegram settings: telegram_env in the private config or TELEGRAM_BOT_TOKEN and TELEGRAM_CHAT_ID")
            return 1
        ok, reason = telegram(token, "getMe")
        print("telegram: ok" if ok else reason)
        return 0 if ok else 1

    def send(text):
        if not token:
            return False, "no Telegram settings"
        return telegram(token, "sendMessage", chat_id=chat, text=text, disable_web_page_preview="true")

    today = date.fromisoformat(a.today) if a.today else date.today()
    return run(today, config, ledger_home(), send, a.dry_run, a.rws)


if __name__ == "__main__":
    sys.exit(main())
