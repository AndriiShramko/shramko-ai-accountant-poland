---
name: ksiegowy
description: Entry point of the AI accountant for a Polish JDG — tells what is due now (PIT, ZUS, VAT/JPK, VAT-UE), routes to the right /ksiegowy-* step and produces the "how much, to which account, by which day" report. Use for «бухгалтерия», «что платить», «сколько заплатить в этом месяце», «zamknij miesiąc», «what taxes are due», «księgowość».
version: 0.1.0
---

# /ksiegowy — router and payment report

Public, generic skill of **Shramko AI Accountant** (repo `shramko-ai-accountant-poland`). Everything personal comes from the private config `~/.shramko_ksiegowy.yaml` (paths to the taxpayer profile, secrets note, ledger home, vault mirror). Never copy private values into this repo.

## Start of every run (2 minutes, scripts only)
1. Read `~/.shramko_ksiegowy.yaml`, then the **taxpayer profile** (tax form, VAT period, ZUS scheme, counterparties, owner decisions) and the project hub/status.
2. Today's deadlines: `python -c "from shramko_ksiegowy import calendar_pl as c; ..."` — PIT/ZUS on the 20th, JPK_V7M + VAT-UE on the 25th, shifted to the next working day (Ordynacja art. 12 §5). Pay/submit 1–2 working days earlier (payment date = debit day).
3. Watcher health: `<ledger_home>/watch/heartbeat.json` older than 36 h → flag it; open `changes-*.json` files → route to `/ksiegowy-przepisy`.
4. Rulebook gate: any `unverified|proposed|stale` entry used by this month's numbers → the report says DRAFT and nothing is submitted.

## Route
| Situation | Next step |
|---|---|
| new month, documents not collected | `/ksiegowy-zbierz` → `/ksiegowy-klasyfikuj` |
| documents classified | `/ksiegowy-uzgodnij` (payments ↔ documents, official balances) |
| ready to compute | `/ksiegowy-zamknij --draft` → `/ksiegowy-przeglad` → `--final` |
| final numbers | `/ksiegowy-deklaracje` (JPK_V7M XML, VAT-UE, ZUS DRA data sheet) |
| error in a filed period | `/ksiegowy-korekta` |
| law/rate changed | `/ksiegowy-przepisy` |
| December/January/April, thresholds | `/ksiegowy-rok` |

## Payment report (the owner's view — one table)
| Deadline | What | Amount | Where (account from the secrets note) | Confidence |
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
