"""The owner's page of the books: one static HTML page from the ledger and the monthly close.

  python -m shramko_ksiegowy.dashboard --out DIR [--serve] [--port 8765] [--lang ru|en] [--today YYYY-MM-DD]

What it shows: deadlines of the current month; "how much, where, by when"
(obligations recorded in the ledger, otherwise computed by the engine from the
latest close); the status of every period (collected, classified, closed,
filed with UPO, archived); open questions.

Private by construction:
  * the page is written outside any git worktree (it contains the books);
  * `--serve` listens on 127.0.0.1 only, there is no option for another address;
  * the page loads nothing from the internet (CSP default-src 'none', no scripts);
  * account numbers come from the owner's secrets note (pointer in
    ~/.shramko_ksiegowy.yaml: `secrets_note` + `accounts: {tax: <row text>, zus: <row text>}`)
    and only the last 4 digits ever reach the page.
"""
import argparse
import calendar
import html
import http.server
import json
import re
import sys
from datetime import date, datetime
from functools import partial
from pathlib import Path

from .close import close_month
from .ledger import STATUSES, Ledger, LedgerError, is_classified, load_config, refuse_inside_git
from .money import ZERO, d

HOST = "127.0.0.1"

TEXT = {
    "en": {
        "title": "Shramko AI Accountant — the books", "local": "local page · {host} only · built {ts} · ledger {ledger}",
        "deadlines": "Deadlines this month", "pay": "How much, where, by when", "periods": "Periods",
        "questions": "Open questions", "question": "question", "none": "nothing", "date": "Date", "what": "What", "period": "Period",
        "amount": "Amount, PLN", "where": "Where", "by": "By", "status": "Status", "source": "Source",
        "pit": "PIT advance (skala)", "zus": "ZUS (social + health)", "vat": "VAT (JPK_V7M)", "other": "Payment",
        "file": "Submit JPK_V7M", "file_ue": "Submit JPK_V7M + VAT-UE", "paid": "paid {d}", "to_pay": "to pay",
        "overdue": "overdue", "nothing": "nothing to pay", "filed": "filed, UPO {u}", "to_file": "to submit",
        "computed": "engine", "ledger": "ledger #{id}", "see_secrets": "see the secrets note",
        "today": "today", "in_days": "in {n} d", "late_days": "{n} d late",
        "docs": "{n} documents", "void": "{n} void", "unclassified": "{n} unclassified",
        "close_final": "final close", "close_draft": "draft close", "close_preview": "computed now, not stored",
        "close_stale": "close is out of date (documents or state changed)", "no_state": "no year state yet",
        "income": "income", "cumulative": "cumulative income", "pit_fork": "PIT: without deduction {a} / with social-ZUS deduction {b}",
        "health_next": "health contribution for next month", "vat_to_pay": "VAT to pay", "carry": "carry forward",
        "forms_missing": "missing UPO: {f}", "doc_list": "Documents", "numbers": "Numbers",
        "q_unclassified": "{p}: {n} document(s) without classification", "q_stale": "{p}: re-run the close",
        "q_overdue": "{what} {p} is past its deadline {d}", "zus_parts": "social {s} + health {h}",
        "statuses": {"collected": "collected", "classified": "classified", "closed": "closed",
                     "filed": "filed (UPO)", "archived": "archived"},
        "footer": "Numbers come from the engine (shramko_ksiegowy), never typed by a model. The owner pays, signs and submits.",
        "no_data": "no data in the ledger yet",
    },
    "ru": {
        "title": "Shramko AI Accountant — книги", "local": "локальная страница · только {host} · собрано {ts} · книга {ledger}",
        "deadlines": "Сроки в этом месяце", "pay": "Сколько, куда, до какого дня", "periods": "Периоды",
        "questions": "Открытые вопросы", "question": "вопрос", "none": "нет", "date": "Дата", "what": "Что", "period": "Период",
        "amount": "Сумма, zł", "where": "Куда", "by": "До", "status": "Статус", "source": "Источник",
        "pit": "Аванс PIT (skala)", "zus": "ZUS (соц. + здоровье)", "vat": "НДС (JPK_V7M)", "other": "Платёж",
        "file": "Подать JPK_V7M", "file_ue": "Подать JPK_V7M + VAT-UE", "paid": "оплачено {d}", "to_pay": "к оплате",
        "overdue": "просрочено", "nothing": "платить нечего", "filed": "подано, UPO {u}", "to_file": "подать",
        "computed": "движок", "ledger": "книга #{id}", "see_secrets": "см. 🔒 заметку",
        "today": "сегодня", "in_days": "через {n} дн.", "late_days": "просрочено на {n} дн.",
        "docs": "документов: {n}", "void": "аннулировано: {n}", "unclassified": "не разнесено: {n}",
        "close_final": "финальное закрытие", "close_draft": "черновик закрытия", "close_preview": "посчитано сейчас, не сохранено",
        "close_stale": "закрытие устарело (изменились документы или состояние года)", "no_state": "нет состояния года",
        "income": "доход", "cumulative": "доход нарастающим", "pit_fork": "PIT: без вычета {a} / с вычетом соц. ZUS {b}",
        "health_next": "здоровье за следующий месяц", "vat_to_pay": "НДС к уплате", "carry": "перенос",
        "forms_missing": "нет UPO: {f}", "doc_list": "Документы", "numbers": "Цифры",
        "q_unclassified": "{p}: документов без разноски — {n}", "q_stale": "{p}: перезапустить закрытие",
        "q_overdue": "{what} {p}: срок {d} прошёл", "zus_parts": "соц. {s} + здоровье {h}",
        "statuses": {"collected": "собрано", "classified": "разнесено", "closed": "закрыто",
                     "filed": "подано (UPO)", "archived": "в архиве"},
        "footer": "Цифры считает движок (shramko_ksiegowy), модель их не набирает. Платит, подписывает и подаёт владелец.",
        "no_data": "в книге ещё нет данных",
    },
}


# ---------------------------------------------------------------- accounts (masked)

def mask(value: str) -> str:
    digits = re.sub(r"\D", "", value or "")
    return "•••• " + digits[-4:] if len(digits) >= 4 else "••••"


def read_accounts(config: dict) -> dict:
    """{key: {"label", "masked"}} from table rows of the secrets note whose first cell
    contains the configured text. The full number is never returned."""
    note, wanted = config.get("secrets_note"), config.get("accounts") or {}
    if not note or not wanted or not Path(note).exists():
        return {}
    rows = [line for line in Path(note).read_text(encoding="utf-8").splitlines() if line.lstrip().startswith("|")]
    out = {}
    for key, match in wanted.items():
        for line in rows:
            cells = [c.strip() for c in line.strip().strip("|").split("|")]
            if cells and match.lower() in cells[0].lower():
                value = next((v for v in re.findall(r"`([^`]+)`", line) if len(re.sub(r"\D", "", v)) >= 10), None)
                if value:
                    label = re.sub(r"\*\*|\(.*?\)", "", cells[0]).strip()
                    out[key] = {"label": label, "masked": mask(value)}
                    break
    return out


# ---------------------------------------------------------------- data

def close_view(led: Ledger, period: str) -> dict:
    state_id, state = led.latest_state(period)
    stored = led.latest_close(period)
    fresh = stored and stored["register_sha256"] == led.register_sha256(period) and stored["state_id"] == state_id
    if fresh:
        return {"result": stored["result"], "mode": stored["mode"], "stale": False, "state": state, "error": None}
    if state is None:
        return {"result": stored and stored["result"], "mode": stored and stored["mode"], "stale": bool(stored),
                "state": None, "error": None}
    try:
        return {"result": close_month(led.register(period), state), "mode": "preview", "stale": bool(stored),
                "state": state, "error": None}
    except Exception as e:                       # e.g. NBP not reachable for a rate not cached yet
        return {"result": stored and stored["result"], "mode": stored and stored["mode"], "stale": bool(stored),
                "state": state, "error": f"{type(e).__name__}: {e}"}


def period_views(led: Ledger) -> list[dict]:
    views = []
    for p in sorted(led.periods(), reverse=True):
        docs = led.documents(p, include_void=True)
        active = [x for x in docs if not x["void"]]
        filings = led.filings(p)
        filed = {f["form"] for f in filings}
        if not docs and led.status(p) is None and led.latest_state(p)[0] is None and not filings:
            continue                             # a period known only from a payment (e.g. old arrears)
        views.append({
            "period": p, "status": led.status(p), "docs": active, "void": len(docs) - len(active),
            "unclassified": sum(not is_classified(x["data"]) for x in active),
            "close": close_view(led, p), "filings": filings,
            "missing_forms": [f for f in led.required_forms(p) if f not in filed],
        })
    return views


def _state(due: str, today: date, paid_on=None, amount=None) -> str:
    if paid_on:
        return "paid"
    if amount is not None and d(amount) <= ZERO:
        return "nothing"
    if due and date.fromisoformat(due) < today:
        return "overdue"
    return "to_pay"


def obligations(led: Ledger, views: list[dict], today: date) -> list[dict]:
    rows, recorded = [], set()
    for p in led.current_payments():
        recorded.add((p["period"], p["kind"]))
        rows.append({"period": p["period"], "kind": p["kind"], "label": p["label"], "amount": p["amount"],
                     "account": p["account"], "due": p["due_date"], "state": _state(p["due_date"], today, p["paid_on"]),
                     "paid_on": p["paid_on"], "source": ("ledger", p["id"]), "note": p["note"]})
    for v in views:
        r = v["close"]["result"]
        if not r:
            continue
        p, state = v["period"], v["close"]["state"] or {}
        due_pz, due_vat = r["deadlines"]["pit_and_zus"], r["deadlines"]["jpk_vat_ue"]
        if (p, "pit") not in recorded:
            deduct = d(state.get("social_deduction", "0")) > ZERO
            amount = r["pit_advance_with_social_deduction" if deduct else "pit_advance_without_social_deduction"]
            rows.append({"period": p, "kind": "pit", "label": None, "amount": amount, "account": "tax", "due": due_pz,
                         "state": _state(due_pz, today, amount=amount), "paid_on": None, "source": ("computed", None),
                         "note": ("pit_fork", r["pit_advance_without_social_deduction"], r["pit_advance_with_social_deduction"])})
        z = r.get("zus_this_month") or {}
        if (p, "zus") not in recorded and z.get("total"):
            rows.append({"period": p, "kind": "zus", "label": None, "amount": z["total"], "account": "zus", "due": due_pz,
                         "state": _state(due_pz, today, amount=z["total"]), "paid_on": None, "source": ("computed", None),
                         "note": ("zus_parts", z["social"], z["health"])})
        if (p, "vat") not in recorded:
            amount = r["vat_to_pay"]
            rows.append({"period": p, "kind": "vat", "label": None, "amount": amount, "account": "tax", "due": due_vat,
                         "state": _state(due_vat, today, amount=amount), "paid_on": None, "source": ("computed", None),
                         "note": ("carry", r["vat"].get("P_39", "0"))})
    order = {"overdue": 0, "to_pay": 1, "nothing": 2, "paid": 3}
    return sorted(rows, key=lambda x: (order[x["state"]], x["due"] or "9999", x["period"], x["kind"]))


def filing_tasks(views: list[dict], today: date) -> list[dict]:
    out = []
    for v in views:
        r = v["close"]["result"]
        if not r:
            continue
        upo = ", ".join(f"{f['form']} {f['upo']}" for f in v["filings"])
        due = r["deadlines"]["jpk_vat_ue"]
        state = "filed" if not v["missing_forms"] else ("overdue" if date.fromisoformat(due) < today else "to_file")
        out.append({"period": v["period"], "due": due, "state": state, "upo": upo, "ue": bool(r.get("vat_ue"))})
    return out


def month_bounds(today: date):
    last = calendar.monthrange(today.year, today.month)[1]
    return date(today.year, today.month, 1), date(today.year, today.month, last)


# ---------------------------------------------------------------- HTML

CSS = """
:root{--bg:#f7f6f2;--card:#fff;--ink:#1d1d1b;--muted:#6b6a64;--line:#e4e1d8;--accent:#1f5f99;
--ok:#1e7a46;--ok-bg:#e5f4ea;--warn:#8a5a00;--warn-bg:#fdf1d8;--bad:#a12b2b;--bad-bg:#fbe5e5;--chip:#efede6}
@media (prefers-color-scheme:dark){:root{--bg:#141412;--card:#1d1d1a;--ink:#ecebe6;--muted:#9c9a92;--line:#33322d;
--accent:#7fb3e6;--ok:#7fd3a0;--ok-bg:#16301f;--warn:#f0c26b;--warn-bg:#352a12;--bad:#f19b9b;--bad-bg:#3a1b1b;--chip:#2a2925}}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--ink);
font:15px/1.5 system-ui,-apple-system,"Segoe UI",Roboto,sans-serif}
main{max-width:1080px;margin:0 auto;padding:24px 16px 48px}
h1{font-size:24px;margin:0 0 4px}h2{font-size:18px;margin:32px 0 10px}
.sub{color:var(--muted);font-size:13px;word-break:break-all}
.card{background:var(--card);border:1px solid var(--line);border-radius:10px;padding:4px 0;overflow-x:auto}
table{border-collapse:collapse;width:100%}th,td{padding:8px 12px;text-align:left;vertical-align:top;border-bottom:1px solid var(--line)}
th{font-size:12px;font-weight:600;color:var(--muted);text-transform:uppercase;letter-spacing:.03em}
tr:last-child td{border-bottom:0}td.num{text-align:right;font-variant-numeric:tabular-nums;white-space:nowrap}
td.nowrap{white-space:nowrap}
.tag{display:inline-block;padding:1px 8px;border-radius:99px;font-size:12px;white-space:nowrap;background:var(--chip)}
.paid,.filed{background:var(--ok-bg);color:var(--ok)}.to_pay,.to_file{background:var(--warn-bg);color:var(--warn)}
.overdue{background:var(--bad-bg);color:var(--bad)}.nothing{color:var(--muted)}
.note{color:var(--muted);font-size:13px}.mono{font-family:ui-monospace,Consolas,monospace;font-size:13px}
.steps{display:flex;flex-wrap:wrap;gap:6px;margin:6px 0}.step{padding:2px 10px;border-radius:99px;font-size:12px;
background:var(--chip);color:var(--muted)}.step.done{background:var(--ok-bg);color:var(--ok)}
.step.now{outline:2px solid var(--ok)}.period{padding:12px 16px;border-bottom:1px solid var(--line)}
.period:last-child{border-bottom:0}.period h3{margin:0;font-size:16px}
details{margin-top:8px}summary{cursor:pointer;color:var(--accent)}
ul.q{margin:0;padding:8px 16px 8px 32px}ul.q li{margin:4px 0}
footer{margin-top:32px;color:var(--muted);font-size:13px}
"""


def _e(x) -> str:
    return html.escape("" if x is None else str(x))


def _money(x) -> str:
    if x is None:
        return "—"
    v = d(x)
    s = f"{v:,.2f}" if v != v.to_integral() or "." in str(x) else f"{v:,.0f}"
    return s.replace(",", " ").replace(".", ",")


def _when(due: str, today: date, t: dict) -> str:
    if not due:
        return "—"
    n = (date.fromisoformat(due) - today).days
    rel = t["today"] if n == 0 else (t["in_days"].format(n=n) if n > 0 else t["late_days"].format(n=-n))
    return f"{_e(due)} <span class='note'>{_e(rel)}</span>"


def _note(note, t) -> str:
    if not note:
        return ""
    if isinstance(note, tuple):
        key, *args = note
        if key == "pit_fork":
            return t["pit_fork"].format(a=_money(args[0]), b=_money(args[1]))
        if key == "zus_parts":
            return t["zus_parts"].format(s=_money(args[0]), h=_money(args[1]))
        if key == "carry":
            return f"P_39 {t['carry']}: {_money(args[0])}"
    return str(note)


def _account(key, accounts, t) -> str:
    if not key:
        return "—"
    a = accounts.get(key)
    if not a:
        return f"{_e(key)} <span class='note'>({_e(t['see_secrets'])})</span>"
    return f"{_e(a['label'])} <span class='mono'>{_e(a['masked'])}</span>"


def render(led: Ledger, accounts: dict, today: date, lang: str = "en") -> str:
    t = TEXT.get(lang, TEXT["en"])
    views = period_views(led)
    obl = obligations(led, views, today)
    files = filing_tasks(views, today)
    first, last = month_bounds(today)
    in_month = lambda s: s and first <= date.fromisoformat(s) <= last  # noqa: E731
    what = lambda o: o["label"] or t.get(o["kind"], t["other"])  # noqa: E731
    what_p = lambda o: o["label"] or f"{what(o)} {o['period']}"  # noqa: E731

    # deadlines of the month
    dl = [(o["due"], what_p(o), _money(o["amount"]), o["state"],
           t["paid"].format(d=o["paid_on"]) if o["state"] == "paid" else t[o["state"]]) for o in obl if in_month(o["due"])]
    dl += [(f["due"], f"{t['file_ue'] if f['ue'] else t['file']} {f['period']}", "", f["state"],
            t["filed"].format(u=f["upo"]) if f["state"] == "filed" else t[f["state"]]) for f in files if in_month(f["due"])]
    for q in led.open_decisions():
        if in_month(q["due_date"]):
            dl.append((q["due_date"], f"{q['topic']}: {q['question']}", "", "to_file", t["question"]))
    prev = date(first.year - (first.month == 1), (first.month - 2) % 12 + 1, 1).strftime("%Y-%m")
    if prev not in [v["period"] for v in views]:
        from .calendar_pl import monthly_deadline
        dl.append((monthly_deadline(first.year, first.month, 20).isoformat(), f"{t['pit']} + ZUS {prev}", "", "to_pay", t["no_data"]))
        dl.append((monthly_deadline(first.year, first.month, 25).isoformat(), f"{t['file']} {prev}", "", "to_file", t["no_data"]))
    dl.sort()
    deadlines_html = "".join(
        f"<tr><td>{_when(due, today, t)}</td><td>{_e(w)}</td><td class='num'>{_e(amt)}</td>"
        f"<td><span class='tag {st}'>{_e(label)}</span></td></tr>" for due, w, amt, st, label in dl
    ) or f"<tr><td colspan='4' class='note'>{_e(t['none'])}</td></tr>"

    pay_html = "".join(
        f"<tr><td>{_e(what(o))}<div class='note'>{_e(_note(o['note'], t))}</div></td><td class='nowrap'>{_e(o['period'])}</td>"
        f"<td class='num'>{_money(o['amount'])}</td><td>{_account(o['account'], accounts, t)}</td>"
        f"<td>{_when(o['due'], today, t)}</td>"
        f"<td><span class='tag {o['state']}'>{_e(t['paid'].format(d=o['paid_on']) if o['state'] == 'paid' else t[o['state']])}</span></td>"
        f"<td class='note'>{_e(t['computed'] if o['source'][0] == 'computed' else t['ledger'].format(id=o['source'][1]))}</td></tr>"
        for o in obl
    ) or f"<tr><td colspan='7' class='note'>{_e(t['none'])}</td></tr>"

    periods_html = "".join(_period_html(v, t) for v in views) or f"<div class='period note'>{_e(t['no_data'])}</div>"

    questions = [f"<li><b>{_e(q['period'] or '—')}</b> · {_e(q['topic'])}: {_e(q['question'])}"
                 + (f" <span class='note'>({_e(t['by'])} {_e(q['due_date'])})</span>" if q["due_date"] else "")
                 + f" <span class='note mono'>#{q['id']}</span></li>" for q in led.open_decisions()]
    for v in views:
        if v["unclassified"]:
            questions.append(f"<li>{_e(t['q_unclassified'].format(p=v['period'], n=v['unclassified']))}</li>")
        if v["close"]["stale"] and v["close"]["mode"] != "preview":
            questions.append(f"<li>{_e(t['q_stale'].format(p=v['period']))}</li>")
    for o in obl:
        if o["state"] == "overdue":
            questions.append(f"<li>{_e(t['q_overdue'].format(what=what(o), p=o['period'], d=o['due']))}</li>")
    questions_html = "".join(questions) or f"<li class='note'>{_e(t['none'])}</li>"

    built = datetime.now().strftime("%Y-%m-%d %H:%M")
    return f"""<!doctype html>
<html lang="{_e(lang)}"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'">
<meta name="robots" content="noindex,nofollow">
<title>Shramko AI Accountant</title><style>{CSS}</style></head>
<body><main>
<h1>{_e(t['title'])}</h1>
<div class="sub">{_e(t['local'].format(host=HOST, ts=built, ledger=led.path))} · {_e(today.isoformat())}</div>
<h2>{_e(t['deadlines'])}</h2>
<div class="card"><table><thead><tr><th>{_e(t['date'])}</th><th>{_e(t['what'])}</th><th>{_e(t['amount'])}</th><th>{_e(t['status'])}</th></tr></thead>
<tbody>{deadlines_html}</tbody></table></div>
<h2>{_e(t['pay'])}</h2>
<div class="card"><table><thead><tr><th>{_e(t['what'])}</th><th>{_e(t['period'])}</th><th>{_e(t['amount'])}</th><th>{_e(t['where'])}</th>
<th>{_e(t['by'])}</th><th>{_e(t['status'])}</th><th>{_e(t['source'])}</th></tr></thead><tbody>{pay_html}</tbody></table></div>
<h2>{_e(t['periods'])}</h2>
<div class="card">{periods_html}</div>
<h2>{_e(t['questions'])}</h2>
<div class="card"><ul class="q">{questions_html}</ul></div>
<footer>{_e(t['footer'])}</footer>
</main></body></html>
"""


def _period_html(v: dict, t: dict) -> str:
    cur = STATUSES.index(v["status"]) if v["status"] in STATUSES else -1
    steps = "".join(
        f"<span class='step{' done' if i <= cur else ''}{' now' if i == cur else ''}'>{_e(t['statuses'][s])}</span>"
        for i, s in enumerate(STATUSES))
    facts = [t["docs"].format(n=len(v["docs"]))]
    if v["void"]:
        facts.append(t["void"].format(n=v["void"]))
    if v["unclassified"]:
        facts.append(t["unclassified"].format(n=v["unclassified"]))
    c = v["close"]
    r = c["result"]
    if c["mode"]:
        facts.append(t[f"close_{c['mode']}"])
    if c["stale"] and c["mode"] != "preview":
        facts.append(t["close_stale"])
    if not c["state"] and not r:
        facts.append(t["no_state"])
    if v["filings"]:
        facts.append(", ".join(f"{f['form']} UPO {f['upo']} ({f['submitted_on']})" for f in v["filings"]))
    if v["missing_forms"] and r:
        facts.append(t["forms_missing"].format(f=", ".join(v["missing_forms"])))
    body = f"<div class='note'>{_e(' · '.join(facts))}</div>"
    if c["error"]:
        body += f"<div class='note'>{_e(c['error'])}</div>"
    if r:
        nums = [(t["income"], r["income"]), (t["cumulative"], r["cumulative_income"]),
                ("PIT", t["pit_fork"].format(a=_money(r["pit_advance_without_social_deduction"]),
                                             b=_money(r["pit_advance_with_social_deduction"]))),
                (t["health_next"], r["health_contribution_next_month"]),
                (t["vat_to_pay"], r["vat_to_pay"]), (t["carry"], r["vat_carry_forward"])]
        rows = "".join(f"<tr><td>{_e(k)}</td><td class='num'>{_money(x) if re.fullmatch(r'-?[0-9.]+', str(x)) else _e(x)}</td></tr>"
                       for k, x in nums)
        vat = " · ".join(f"{k} {_money(x)}" for k, x in r["vat"].items() if d(x) != ZERO)
        body += (f"<details><summary>{_e(t['numbers'])}</summary><table>{rows}</table>"
                 f"<div class='note mono'>{_e(vat)}</div></details>")
    if v["docs"]:
        docs = "".join(
            f"<tr><td class='mono'>{_e(x['data'].get('number'))}</td><td>{_e(x['data'].get('counterparty_name') or x['data'].get('counterparty'))}</td>"
            f"<td>{_e(x['data'].get('issue_date'))}</td><td class='num'>{_money(x['data'].get('net'))} {_e(x['data'].get('currency', ''))}</td>"
            f"<td>{_e(x['data'].get('pit', '?'))}</td><td class='mono'>{_e(x['data'].get('vat_treatment', '?'))}</td>"
            f"<td class='note'>r{x['rev']}</td></tr>" for x in v["docs"])
        body += f"<details><summary>{_e(t['doc_list'])}</summary><table>{docs}</table></details>"
    return f"<div class='period'><h3>{_e(v['period'])}</h3><div class='steps'>{steps}</div>{body}</div>"


# ---------------------------------------------------------------- build and serve

def build(out_dir, home=None, lang=None, today=None, config=None) -> Path:
    out = Path(out_dir)
    refuse_inside_git(out, "the dashboard")
    config = load_config() if config is None else config
    lang = lang or config.get("language") or "en"
    with Ledger(home) as led:
        page = render(led, read_accounts(config), today or date.today(), lang)
    out.mkdir(parents=True, exist_ok=True)
    path = out / "index.html"
    path.write_text(page, encoding="utf-8")
    return path


def make_server(out_dir, port: int, rebuild=None):
    """HTTP server for the dashboard folder, bound to 127.0.0.1 only. `rebuild`
    (optional) regenerates the page before each request for "/"."""
    class Handler(http.server.SimpleHTTPRequestHandler):
        def do_GET(self):
            if rebuild and self.path in ("/", "/index.html"):
                try:
                    rebuild()
                except Exception as e:                # keep serving the last good page
                    self.log_message("rebuild failed: %s", e)
            super().do_GET()

    return http.server.ThreadingHTTPServer((HOST, port), partial(Handler, directory=str(out_dir)))


def main(argv=None):
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(description="Build (and optionally serve on 127.0.0.1) the dashboard of the books.")
    ap.add_argument("--out", required=True, help="private folder for index.html (outside any git worktree)")
    ap.add_argument("--home", help="ledger home")
    ap.add_argument("--lang", choices=sorted(TEXT), help="page language (default: config `language` or en)")
    ap.add_argument("--today", help="YYYY-MM-DD (default: today)")
    ap.add_argument("--serve", action="store_true", help=f"serve on http://{HOST}:PORT/ and rebuild on every reload")
    ap.add_argument("--port", type=int, default=8765)
    a = ap.parse_args(argv)
    today = date.fromisoformat(a.today) if a.today else None
    try:
        path = build(a.out, a.home, a.lang, today)
    except LedgerError as e:
        print(f"ERROR: {e}", file=sys.stderr)
        return 1
    print(f"dashboard: {path}")
    if a.serve:
        server = make_server(a.out, a.port, rebuild=lambda: build(a.out, a.home, a.lang, today))
        print(f"serving on http://{HOST}:{server.server_address[1]}/ (Ctrl+C to stop)", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
