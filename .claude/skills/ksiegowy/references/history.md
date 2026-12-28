# Earlier text of SKILL.md, moved here word for word

Where it differs from SKILL.md, SKILL.md is right.

Дословно строки, которых нет в новом SKILL.md. При обычной работе не читать; часть строк заменена исправленным текстом по первоисточнику.

description: Entry point of the AI accountant for a Polish JDG — tells what is due now (PIT, ZUS, VAT/JPK, VAT-UE), routes to the right /ksiegowy-* step and produces the "how much, to which account, by which day" report. Use for «бухгалтерия», «что платить», «сколько заплатить в этом месяце», «zamknij miesiąc», «what taxes are due», «księgowość».
version: 0.2.0
# /ksiegowy — router and payment report
Public, generic skill of **Shramko AI Accountant** (repo `shramko-ai-accountant-poland`). Everything personal comes from the private config `~/.shramko_ksiegowy.yaml` (paths to the taxpayer profile, secrets note, ledger home, vault mirror). Never copy private values into this repo.
## Start of every run (2 minutes, scripts only)
1. Read `~/.shramko_ksiegowy.yaml`, then the **taxpayer profile** (tax form, VAT period, ZUS scheme, counterparties, owner decisions) and the project hub/status.
2. Today's deadlines: the engine's `calendar_pl` — PIT/ZUS on the 20th, JPK_V7M + VAT-7 + VAT-UE on the 25th, documents to the accountant on the agreed day (internal), shifted to the next working day (Ordynacja art. 12 §5). Pay/submit 1–2 working days earlier (payment date = debit day).
3. Watcher health: `<ledger_home>/watch/heartbeat.json` older than 36 h → flag it; open `changes-*.json` files → route to `/ksiegowy-przepisy`.
4. Rulebook gate: any `unverified|proposed|stale` entry used by this month's numbers → the report says DRAFT and nothing is submitted.
Every legal deadline lives in the owner's calendar, so nothing depends on memory:
- Title starts with «🔴 ПОСЛЕДНИЙ ДЕНЬ» (last day). The date is the legal last day after the working-day shift, not an internal target.
- Description (3–5 lines): what to file or pay; the steps (sign and submit 2 working days early, record the UPO in the vault); the consequence (interest per day late; for JPK_V7M and VAT-UE the petty fiscal offence fine, and the czynny żal option before the authority detects the error); accounts only as a link to the secrets note.
- Reminders: 3 days, 1 day and 1 hour before.
- Dedupe first: list events with «ПОСЛЕДНИЙ ДЕНЬ» in the window and create only what is missing. Never delete an event without the owner's word; when a filing is done, retitle it «✅ сдано — UPO …».
- Refresh at the start of each month and at each close, for the next 60 days. Dates come from `calendar_pl`, never typed by hand.
- Deadline set: 20th — ZUS and PIT advance; 25th — JPK_V7M, VAT-7 and VAT-UE; the agreed day — documents to the accountant (internal); 30 April — PIT-36; 20 May — health annual reconciliation (verify yearly); 20 February — Mały ZUS Plus check (verify yearly); RWS — applied for in the month before the free month, by its last day.
Filing gate (3 days before each deadline): is the UPO for JPK_V7M and VAT-UE recorded? Is the DRA for the period submitted in PUE? Is the payment booked in the bank on or before the deadline? Any «no» → one line to the owner in chat with the concrete step (the owner signs; the agent prepares). A late payment is reported with the days late and the interest estimate, never left out.
## Route
| new month, documents not collected | `/ksiegowy-zbierz` → `/ksiegowy-klasyfikuj` |
| documents classified | `/ksiegowy-uzgodnij` (payments ↔ documents, official balances) |
| ready to compute | `/ksiegowy-zamknij --draft` → `/ksiegowy-przeglad` → `--final` |
| final numbers | `/ksiegowy-deklaracje` (JPK_V7M XML, VAT-UE, ZUS DRA data sheet) |
| error in a filed period | `/ksiegowy-korekta` |
| law/rate changed | `/ksiegowy-przepisy` |
| December/January/April, thresholds | `/ksiegowy-rok` |
## Payment report (the owner's view — one table)
- Numbers only from `shramko_ksiegowy.close` output, never typed by the model.
- Separate **confirmed** (official balance, engine) from **suspected** (bank scan) — suspected items are not in the total.
- Every amount shows its source and the rule (article) in one line; a fork (e.g. with/without a deduction) is shown as a fork with the recommended value.
- The owner pays and signs himself. The agent never pays, never signs, never sends e-mail without the word «отправь»/«send».
## Owner involvement — one page at a time
When a step needs the owner (bank, PUE ZUS, e-Urząd Skarbowy, KSeF token, signature), open exactly that page in the browser and say in 2–3 lines what to click. Queue the rest. Never ask for passwords, PESEL or authorising data in chat; the owner types them into the page or into the secrets note.
## Records (always)
- Owner's words verbatim → the project brief note. Decisions → profile «journal of decisions». Results → hub + Daily note.
- Private numbers stay in the ledger home and the vault; this repo stays generic.
## Models
Scripts for every number. Router itself: Sonnet. Interpretation of law: Opus. Haiku only for closed labels with validators, never as a judge. ≤3 agents in parallel, no verification fan-out.
