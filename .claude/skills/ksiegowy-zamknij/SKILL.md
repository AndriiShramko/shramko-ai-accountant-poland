---
name: ksiegowy-zamknij
description: Close a month for a Polish JDG on skala podatkowa — run the engine on the classified register and the year state to get KPiR income, the PIT advance (with and without the social-ZUS deduction), next month's health contribution, the VAT declaration fields and the JPK input; modes draft, final, archive. Use for «закрой месяц», «посчитай PIT ZUS VAT», «zamknięcie miesiąca», «monthly close».
version: 0.1.0
---

# /ksiegowy-zamknij — the numbers (engine only)

## Inputs (private, in `<ledger_home>/<YYYY>/<MM>/`)
- `register.json` from `/ksiegowy-klasyfikuj`.
- `state.yaml`: `period`, `cumulative_income_before`, `advances_due_before`, `social_deduction` (social ZUS paid this year and confirmed by the official balance, not booked as costs), `depreciation_month` (fixed-asset register), `vat_carryover` (P_62 of the previous JPK, from its UPO), `social_paid_this_month`.

## Run
```bash
python -m shramko_ksiegowy.close --register register.json --state state.yaml --out close.json --jpk-input jpk_month.json
```
The model never computes or retypes a number; the report quotes `close.json`.

## Modes
- `--draft` (around the 8th): numbers + list of open questions → `/ksiegowy-przeglad` pack.
- `--final` (16–17th): only after reviewer remarks are resolved and `pytest -m regression` is green; rulebook entries used by the month must be `verified` (otherwise the report is marked DRAFT and declarations are not prepared).
- `--archive` (after submission and UPO): lock the period in the ledger, write the month to the vault mirror at the detail level the owner chose in the taxpayer profile (full books or summary only; personal identifiers never — they stay in the secrets note), update the hub.

## What the report must show
- Revenue, costs, depreciation, income of the month, cumulative income.
- PIT advance: recommended value + fork (without deduction / confirmed deduction / full deduction) with the article (art. 44 ust. 3, art. 26 ust. 1 pkt 2 lit. a).
- Health contribution for next month: base = income − social paid in the month (art. 81 ust. 2c); minimum from the rulebook (changes on 1 February).
- VAT: P-fields, to pay or carry forward; VAT-UE lines.
- Deadlines (shifted), accounts from the secrets note, and what is confirmed vs suspected.

## Checks
Negative control once per release (a deliberately wrong register must change the result); the second, independent recomputation from the JSONL export must agree to the grosz before `--final`.
