# Earlier text of SKILL.md, moved here word for word

Where it differs from SKILL.md, SKILL.md is right.

Дословно строки, которых нет в новом SKILL.md. При обычной работе не читать; часть строк заменена исправленным текстом по первоисточнику.

description: Close a month for a Polish JDG on skala podatkowa — load the classified register into the ledger, run the engine to get KPiR income, the PIT advance (with and without the social-ZUS deduction), ZUS, the VAT fields and the JPK input, record UPOs, lock the period and refresh the owner's dashboard; modes draft, final, archive. Use for «закрой месяц», «посчитай PIT ZUS VAT», «zamknięcie miesiąca», «monthly close».
version: 0.3.0
# /ksiegowy-zamknij — the numbers (engine + ledger only)
The **ledger** is the source of truth: SQLite at `<ledger_home>/ledger.sqlite` (`SHRAMKO_LEDGER_HOME`, else `ledger_home` in `~/.shramko_ksiegowy.yaml`), outside any git worktree, one writer, append-only (a change is a new revision with a reason), the period is locked after `archive`. Files in `<ledger_home>/<YYYY>/<MM>/` are inputs and outputs, not the truth.
## Inputs (private)
- `register.json` from `/ksiegowy-klasyfikuj` (close.py format: `number`/`id`, dates, `currency`, `net`, `vat` as strings, `pit`, `vat_treatment`, counterparty fields). Every collected document goes in, excluded ones with `pit: exclude` and a note — nothing is left out silently.
- `state.yaml`: `period`, `cumulative_income_before`, `advances_due_before`, `social_deduction` (social ZUS paid this year and confirmed by the official balance, not booked as costs), `depreciation_month` (fixed-asset register), `vat_carryover` (P_62 of the previous JPK, from its UPO), `social_paid_this_month`; for the ZUS of the month: `zus_social_base`, `zus_chorobowe`, `previous_month_income`, `social_paid_previous_month`.
## Run
L="python -m shramko_ksiegowy.ledger"
$L import-register register.json --period 2026-10 --state state.yaml      # re-import after changes: add --reason "…"
$L question --period 2026-10 --topic VAT --text "…" [--due 2026-10-23]     # every doubt becomes a row
$L close --period 2026-10 --out close.json --jpk-input jpk_month.json      # draft
$L status
`python -m shramko_ksiegowy.dashboard --out <ledger_home>/dashboard          # refresh the owner's page`  
The model never computes or retypes a number; the report quotes `close.json` / the ledger.
## Modes
- **draft** (around the 8th): `close` → numbers + open questions (`question`) → `/ksiegowy-przeglad` pack.
- **final** (16–17th): `close --final` — refused while a document is unclassified or a question of the period is open; reviewer remarks resolved, `pytest -m regression` green; rulebook entries used by the month must be `verified` (otherwise the report says DRAFT and declarations are not prepared).
- **filed**: after submission record each UPO: `file --period … --form JPK_V7M --submitted-on … --upo … --file <xml>` (and `VAT-UE` when there are EU lines). Payments: `payment … --account tax|zus` and `paid <id> --on <date>`.
- **archive**: `archive --period …` (only when every required form has a UPO and no question is open) → the database refuses any further write for the period. Then `export-jsonl --period … --out <ledger_home>/export` (SHA-256 chain + MANIFEST), write the month to the vault mirror at the detail level the owner chose in the taxpayer profile (personal identifiers never — they stay in the secrets note), update the hub.
## Deadline gate (3 days before every deadline)
At every draft and at D−3 before each deadline, list the filings and payments due within 3 days and check each one: (a) the UPO is recorded (`file …`), (b) the payment is booked in the bank on or before the deadline, (c) the DRA for the period is submitted. Any «no» → the first line of the report says «ТРЕБУЕТ ВНИМАНИЯ», and the owner gets the concrete step in chat. A late payment is reported with the days late and the interest estimate.
## What the report must show
- PIT advance: recommended value + fork (without deduction / confirmed deduction / full deduction) with the article (art. 44 ust. 3, art. 26 ust. 1 pkt 2 lit. a).
- ZUS of the month (`zus_this_month`) and the health contribution for next month: base = income − social paid in the month (art. 81 ust. 2c); minimum from the rulebook (changes on 1 February).
- Deadlines (shifted), accounts from the secrets note (the dashboard masks them to the last 4 digits), and what is confirmed vs suspected.
## Checks
Negative control once per release (a deliberately wrong register must change the result); before `--final` the second, independent recomputation from the JSONL export must agree to the grosz; once a quarter restore the export into an empty ledger (`import-jsonl`) and compare.
