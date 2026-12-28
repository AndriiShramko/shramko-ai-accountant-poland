"""Generate the owner's status note in the vault: periods by forms, deadlines, revenue
counter, unpaid obligations, watcher health. Sources: the ledger and the month notes
(`<years>/<year>/JDG YYYY-MM.md`: frontmatter `period`, `stage`, `responsible` and a table
`| Форма | Срок | Подано | UPO | Оплачено |`). The note is overwritten on every run, so
facts go to the ledger or the month note, never to the generated file.

  python -m shramko_ksiegowy.status_note
  python -m shramko_ksiegowy.status_note --years DIR --out FILE --today 2026-11-06

Paths default to `finance_years` and `finance_status` in the private config. Labels are
Russian because the note is the owner's page.
"""
import argparse
import json
import re
import sys
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import yaml

from . import calendar_pl
from .ledger import Ledger, LedgerError, ledger_home, load_config

FORMS = ("ZUS DRA", "PIT", "JPK_V7M", "VAT-UE")
FRONTMATTER = re.compile(r"\A---\n(.*?)\n---\n", re.S)
DASHES = ("", "—", "-")


def read_month_note(path: Path) -> dict:
    text = path.read_text(encoding="utf-8").replace("\r\n", "\n")
    m = FRONTMATTER.match(text)
    meta = yaml.safe_load(m.group(1)) if m else {}
    forms = {}
    for line in text.splitlines():
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if line.startswith("|") and len(cells) == 5 and cells[0] in FORMS:
            forms[cells[0]] = dict(zip(("deadline", "filed", "upo", "paid"), cells[1:]))
    return {"period": str(meta.get("period", "")), "stage": meta.get("stage"), "responsible": meta.get("responsible"),
            "forms": forms, "name": path.stem}


def month_notes(years: Path) -> dict:
    found = {}
    for path in sorted(years.glob("*/JDG *.md")):
        note = read_month_note(path)
        if note["period"]:
            found[note["period"]] = note
    return found


LEDGER_FORM = {"ZUS DRA": "DRA", "JPK_V7M": "JPK_V7M", "VAT-UE": "VAT-UE"}
DEADLINE_OF = {"DRA": "pit_and_zus", "JPK_V7M": "jpk_vat_ue", "VAT-UE": "jpk_vat_ue"}


def form_cell(note_form: dict, filing: dict, required=None, deadline: str = None, today: date = None,
              upo_form: bool = False) -> str:
    """`required`: True the ledger requires the form, False it does not, None unknown (no close yet).
    Missing and not required read differently: «❌ не подано, срок …, просрочено N дн.» / «не нужен» / «—»."""
    note_form = note_form or {}
    parts = []
    if filing:
        parts.append(f"UPO {filing['upo']}")
    for key in ("filed", "upo", "paid"):
        value = note_form.get(key, "")
        if value not in DASHES and not (filing and key == "upo"):
            parts.append(value)
    if upo_form and not filing and note_form.get("filed", "") not in DASHES and note_form.get("upo", "") in DASHES:
        parts.append("⚠ без UPO")
    if parts:
        return "; ".join(parts)
    if required:
        text = "❌ не подано"
        if deadline:
            text += f", срок {deadline}"
            late = (today - date.fromisoformat(deadline)).days if today else 0
            text += f", просрочено {late} дн." if late > 0 else ""
        return text
    return "не нужен" if required is False else "—"


def period_rows(led: Ledger, notes: dict, today: date = None) -> list[str]:
    rows = []
    periods = sorted(set(notes) | {p for p in led.periods() if led.documents(p, include_void=True)})
    for p in periods:
        note = notes.get(p, {})
        docs = led.documents(p)
        unclassified = sum(1 for x in docs if not (x["data"].get("pit") and "vat_treatment" in x["data"]))
        filings = {f["form"]: f for f in led.filings(p)}
        name = f"[[{note['name']}]]" if note else p
        close = led.latest_close(p)
        required = set(led.required_forms(p)) if close else None
        deadlines = close["result"].get("deadlines", {}) if close else {}
        cells = []
        for f in FORMS:
            form = LEDGER_FORM.get(f)
            need = None if form is None or required is None else form in required
            cells.append(form_cell(note.get("forms", {}).get(f), filings.get(form or f), need,
                                   deadlines.get(DEADLINE_OF.get(form, "")), today, upo_form=form is not None))
        rows.append(f"| {name} | {note.get('responsible') or '—'} | {led.status(p) or note.get('stage') or '—'} | "
                    f"{len(docs)} ({unclassified}) | {len(led.open_decisions(p))} | " + " | ".join(cells) + " |")
    return rows


def watcher_line(home: Path, now: datetime) -> str:
    beat = home / "watch" / "heartbeat.json"
    if not beat.exists():
        return "Вотчер законов: heartbeat не найден."
    last = datetime.fromisoformat(json.loads(beat.read_text(encoding="utf-8"))["last_run"])
    hours = int((now - last).total_seconds() // 3600)
    waiting = len(list((home / "watch").glob("changes-*.json")))
    return f"Вотчер законов: последний запуск {hours} ч назад, неразобранных файлов {waiting}."


def build(led: Ledger, notes: dict, today: date, created: str, now: datetime = None, start_note: str = None) -> str:
    now = now or datetime.now(timezone.utc)
    deadlines = calendar_pl.legal_deadlines(today, today + timedelta(days=45))
    lines = ["---", "type: state", "status: active", f"created: {created}", f"updated: {today.isoformat()}",
             "generated: shramko_ksiegowy.status_note",
             'summary: "Статус периодов JDG из ledger и заметок месяцев; файл генерируется, руками не править"',
             "---", "", "Файл генерируется скриптом `status_note`, руками не править: факты идут в ledger и заметки месяцев.", "",
             "# Финансы — статус", "", f"Собрано {today.isoformat()}." + (f" Вход: [[{start_note}]]." if start_note else ""), "",
             "## Ближайшие сроки", "", "| Дата | Что | Дней |", "|---|---|---|"]
    lines += [f"| {x['date'].isoformat()} | {x['what_ru']} | {(x['date'] - today).days} |" for x in deadlines]
    lines += ["", "## Периоды", "", "Документы: всего (неразнесено). Вопросы: открытые в ledger.", "",
              "| Период | Ведёт | Стадия | Документы | Вопросы | " + " | ".join(FORMS) + " |",
              "|---|---|---|---|---|---|---|---|---|"]
    lines += period_rows(led, notes, today)
    revenue = led.revenue_ytd(today.year)
    missing = ", ".join(revenue["missing"]) or "нет"
    lines += ["", f"## Przychód {today.year}", "",
              f"По закрытиям в ledger: {revenue['revenue_ytd']} zł из лимита {revenue['limit']}, уровень `{revenue['level']}`, "
              f"покрыто месяцев {revenue['months_covered']}, без закрытия: {missing}. "
              "Пока список месяцев без закрытия не пуст, это не итог года."]
    unpaid = [p for p in led.current_payments() if not p["paid_on"]]
    lines += ["", "## Неоплаченные записи ledger", ""]
    if unpaid:
        lines += ["| Период | Что | Сумма | Срок |", "|---|---|---|---|"]
        lines += [f"| {p['period']} | {p['label']} | {p['amount']} | {p['due_date'] or '—'} |" for p in unpaid]
    else:
        lines.append("Нет.")
    lines += ["", "## Контур", "", watcher_line(led.home, now), f"Открытых вопросов в ledger: {len(led.open_decisions())}."]
    return "\n".join(lines) + "\n"


def main(argv=None):
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(description="Generate the finance status note.")
    ap.add_argument("--years", help="folder with <year>/JDG YYYY-MM.md (default: finance_years in the config)")
    ap.add_argument("--out", help="the status note (default: finance_status in the config)")
    ap.add_argument("--home", help="ledger home")
    ap.add_argument("--today", help="YYYY-MM-DD (default: today)")
    a = ap.parse_args(argv)
    config = load_config()
    years, out = a.years or config.get("finance_years"), a.out or config.get("finance_status")
    if not years or not out:
        print("ERROR: set finance_years and finance_status in the private config, or pass --years and --out", file=sys.stderr)
        return 1
    today = date.fromisoformat(a.today) if a.today else date.today()
    out = Path(out)
    created = today.isoformat()
    if out.exists():
        m = re.search(r"^created: (\S+)$", out.read_text(encoding="utf-8"), re.M)
        created = m.group(1) if m else created
    try:
        with Ledger(ledger_home(a.home)) as led:
            start = config.get("finance_start_note")
            text = build(led, month_notes(Path(years)), today, created, start_note=Path(start).stem if start else None)
    except LedgerError as e:
        print(f"ERROR: {e}", file=sys.stderr)
        return 1
    out.write_text(text, encoding="utf-8", newline="\n")
    print(f"written {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
