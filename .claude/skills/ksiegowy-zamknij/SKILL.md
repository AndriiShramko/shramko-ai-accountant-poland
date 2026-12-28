---
name: ksiegowy-zamknij
description: "Закрыть месяц JDG в книгах: PIT, ZUS, VAT через движок, черновик, финал, UPO, архив. Вызывать при «закрой месяц», «посчитай PIT ZUS VAT», «zamknięcie miesiąca», статусе периода."
metadata:
  owner: andrii
  status: active
  version: "0.4.0"
  last_verified: "none"
  verify_result: "none"
  tested_models: "none"
---

# /ksiegowy-zamknij: the numbers of a month

The **ledger** is the source of truth: SQLite at `<ledger_home>/ledger.sqlite` (`SHRAMKO_LEDGER_HOME`, else `ledger_home` in `~/.shramko_ksiegowy.yaml`), outside any git worktree, one writer, append-only (a change is a new revision with a reason), the period is locked after `archive`. Files in `<ledger_home>/<YYYY>/<MM>/` are inputs and outputs, not the truth. The model never computes or retypes a number; the report quotes `close.json` or the ledger.

## When not to use
- Documents not classified yet: /ksiegowy-klasyfikuj.
- An error in a period with a UPO: /ksiegowy-korekta.
- Any tax form other than skala: the engine computes only skala.

## Steps
`KS="python ${CLAUDE_SKILL_DIR}/../ksiegowy/scripts/ks.py"`

1. Inputs, both private:
   - `register.json` from /ksiegowy-klasyfikuj (`number` or `id`, dates, `currency`, `net`, `vat` as strings, `pit`, `vat_treatment`, counterparty fields). Every collected document goes in, excluded ones with `pit: exclude` and a note, so nothing is left out silently.
   - `ksef-pull-<YYYY-MM>.json` in the month folder, from /ksiegowy-zbierz step 0. Without it, or with a KSeF invoice missing from the register, `close` prints `DRAFT, KSeF: …` and `close --final` is refused.
   - `state.yaml`: `period`, `cumulative_income_before`, `advances_due_before`, `social_deduction` (social ZUS paid this year, confirmed by the official balance, not booked as costs), `depreciation_month` (fixed-asset register), `vat_carryover` (P_62 of the previous JPK, from its UPO), `social_paid_this_month`; for the ZUS of the month `zus_social_base`, `zus_chorobowe`, `previous_month_income`, `social_paid_previous_month`; for the counters `revenue_ytd_before`. Optional for the cumulative health reading: `health_established_before`, `social_paid_ytd`, `social_deducted_before`, `health_cumulative`.
   - `close --final` refuses defaults: `vat_carryover` with `vat_carryover_source` (free text: `UPO <id> P_62`, `previous final close`, `assumed 0: <reason>`), `depreciation_month`, `advances_due_before` and, with `zus_social_base`, `zus_chorobowe` are written out, "0" included. A draft uses 0 / true and prints `DRAFT, default used: <key>`. When the ledger holds the previous period's final close or a filed JPK_V7M with its P_62 (`ledger file … --file <xml>` reads it, or `--p62`), `vat_carryover` must equal that P_62.
2. Load and compute:
```bash
$KS ledger import-register register.json --period 2026-10 --state state.yaml      # re-import after changes: add --reason "…"
$KS ledger question --period 2026-10 --topic VAT --text "…" --due 2026-10-23       # every doubt becomes a row
$KS ledger close --period 2026-10 --out close.json --jpk-input jpk_month.json      # draft
$KS ledger status
$KS dashboard --out <ledger_home>/dashboard    # refresh the owner's page
```
3. **Draft**, around the 8th: `close`, the numbers and open questions go to /ksiegowy-przeglad.
4. **Final**, 16th–17th: `close --final`. The ledger refuses it while the KSeF pull is missing or does not match the register, a document is unclassified, a question of the period is open, or a rule the period reads is not `verified`. Remarks of the reviewer are resolved first and `$KS test -m regression` is green. A document or a state added after the final close needs `--reason`, sets the period back to `classified` and makes the close stale: `presubmit` refuses the old file until a new `close --final`.
5. **Filed**: after submission record each UPO: `file --period … --form JPK_V7M --submitted-on … --upo … --file <xml>`, and `VAT-UE` when there are EU lines. Payments: `payment … --account tax|zus`, then `paid <id> --on <date>`.
6. **Archive**: `archive --period …`, only when every required form has a UPO (`required_forms`: JPK_V7M, VAT-UE with EU lines, DRA when the close computed ZUS), no payment row of the period is unpaid and no question is open; the database then refuses any further write for the period. Then `export-jsonl --period … --out <ledger_home>/export` (SHA-256 chain and MANIFEST), write the month to the owner's private notes at the detail level the owner chose in the taxpayer profile (personal identifiers never: they stay in the secrets note), update the month note `JDG <YYYY-MM>` and regenerate the status note with `$KS status_note`.

## Deadline gate
At every draft and 3 days before each deadline, list the filings and payments due within 3 days and check each one: the UPO is recorded, the payment is booked in the bank on or before the deadline, the DRA for the period is submitted. Any «no» → the first line of the report says «ТРЕБУЕТ ВНИМАНИЯ» and the owner gets the concrete step. A late payment is reported with the days late and the interest estimate.

## What the report shows
- Revenue, costs, depreciation, income of the month, cumulative income.
- PIT advance: recommended value and the fork (without deduction, confirmed deduction, full deduction) with PIT art. 44 ust. 3 and art. 26 ust. 1 pkt 2 lit. a.
- ZUS of the month (`zus_this_month`) and the health contribution for next month (`health_basis` says the method).
- VAT: P-fields, to pay or carry forward; VAT-UE lines.
- `revenue_counter`, when the state has `revenue_ytd_before`.
- `rulebook.draft`: true means the report says DRAFT and names `not_verified`.
- Deadlines (shifted), accounts from the secrets note (the dashboard masks them to the last 4 digits), what is confirmed and what is suspected.

## Check the result
- `close` prints the numbers and, for a draft with unverified rules, the line `DRAFT, rules not verified`; while the KSeF pull is missing or incomplete, the lines `DRAFT, KSeF: …`. A number from such a draft is never reported to the owner as final.
- `ledger status` shows the period at the expected stage.
- Negative control once per release: a deliberately wrong register must change the result.
- Once a quarter restore the export into an empty ledger (`import-jsonl`) and compare.

## Pitfalls
- Health base: the engine defaults to the monthly method (income of the month minus social paid in it). Health act art. 81 ust. 2c pkt 3–4 speaks of a running sum, and whether a loss month lowers later months is open (OQ-HEALTH-LOSS in `rulebook/pl/law.yaml`). With the cumulative fields in the state, `health_basis` shows both results; `health_cumulative: true` makes the cumulative one the value used. Unused social contributions carry forward in the cumulative reading only. This is an interpretation until the accountant answers.
- December reads the health rules of next year, so `rulebook/pl/<next year>.yaml` must exist.
- The second independent recomputation from the JSONL export is not built. Until then the reviewer's figures are the second check.
- `close` books revenue in the period of the register. The engine does not read `service_completion_date`, so the classifier puts a document in the right month.
- An import of services with no VAT on the invoice gets the standard rate. An exempt service needs `exempt_reverse_charge: true`, and that treatment is the accountant's call.

## Files
- Code and rules: `shramko_ksiegowy/ledger.py`, `close.py`, `dashboard.py`, `rulebook/pl/`. `docs/ledger-and-dashboard.md` when the guarantees or the export format matter.
- `references/lessons.md`: general lessons only, not read in normal work; what happened goes to the owner's private notes.
- `references/history.md`: text moved out of this file, not read in normal work.
