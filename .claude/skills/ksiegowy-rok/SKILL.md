---
name: ksiegowy-rok
description: "Годовые дела JDG: счётчик przychód и Mały ZUS Plus, PIT-36, JPK_PKPIR, JPK_ST, годовое здоровье, выбор формы налогообложения. Вызывать при «годовая декларация», «лимит», «какую форму выбрать»."
metadata:
  owner: andrii
  status: active
  version: "0.4.0"
  last_verified: "none"
  verify_result: "none"
  tested_models: "none"
---

# /ksiegowy-rok: thresholds and annual decisions

The revenue counter comes first: crossing the Mały ZUS Plus limit in one year costs the full social base in the next. The owner decides and signs; the numbers come from the engine; the choice of tax form is prepared with the accountant, since it rests on interpretation and forecasts.

## When not to use
- Filing the free ZUS month: the application RWS in eZUS (rules `sus.rws.*`); this skill only picks the month and the calendar dates.
- A monthly close: /ksiegowy-zamknij.

## Steps
`KS="python ${CLAUDE_SKILL_DIR}/../ksiegowy/scripts/ks.py"`

**Every close, running counters**
- `$KS ledger revenue --year <year>`: revenue of the year against the Mały ZUS Plus limit of 120 000 zł (`zus.maly_zus_plus` in the year file), with an early warning at 100 000 zł. Report `missing` months: months booked outside the ledger enter through `revenue_ytd_before` in the state. Record the month of crossing. A limit that is exactly reached is not exceeded, and it shrinks with days in business (SUS art. 18c ust. 7).
- Months of Mały ZUS Plus used in the window: `sus.mzp.months`, 36 in each 60 (art. 18c ust. 11a–11c). eZUS shows the current count in the individual account.
- The limit is crossed: the cost for next year comes from `$KS zus compare --now-base <base paid now> --now-date <a day of this month> --next-date <1 January next year>` (default next base: the standard base). Report both rows, with and without voluntary chorobowe, and the row that matches what the owner pays now; Fundusz Pracy is inside whenever the base reaches the minimum wage. Then the options with their conditions (zawieszenie, the free month, employment elsewhere, keeping next year's revenue under the limit) and that the owner decides.
- VAT exemption limit from the year file, relevant only for a taxpayer not registered for VAT. Payments above 15 000 zł only through a payment account (`pit.art22p.cash_limit`); for an invoice issued until the end of 2026 also the white list, whenever it is paid (`pit.art22p.white_list_until_2026`).

**The free ZUS month**
Pick the month with the highest saving and check in eZUS that it is unused this year. Calendar both as «ПОСЛЕДНИЙ ДЕНЬ»: the application, within the month before the free month (`sus.rws.filing_month`; `$KS calendar_pl --rws <YYYY-MM>`), and the settlement documents and health payment for the free month, by the usual deadline (`sus.rws.settlement_documents`).

**December to January: tax form for next year**
Compare skala, liniowy and ryczałt on actual January–November data plus a forecast, with enacted parameters only (bills marked pending). Include the ZUS consequences (health rules per form), the ryczałt rate by PKWiU of each service (mixed activities need separate records) and the deductions available per form. The owner decides; a change is reported by the 20th of the month after the first revenue of the year (PIT art. 9a ust. 2), shifted to a working day.

**Spis z natury on 31 December** (`kpir.spis_z_natury`, rozporządzenie o PKPiR Dz.U. 2025 poz. 1299, § 20–22). The agent makes it on the day, the owner only signs:
- Stock: goods, materials, semi-products, work in progress, finished goods, waste (§ 20 ust. 1), including the owner's goods held elsewhere and foreign goods held by him (§ 21 ust. 3). Evidence: purchases of goods and materials in the books of the year (KPiR column for purchases of goods and materials), the opening remanent (last year's closing spis or the accountant's annual summary), the owner's answer on what is physically in stock. A pure service business usually has none: the spis is still made, with zero.
- The sheet (§ 21 ust. 2): owner name or firm, date, item numbers, description, unit, quantity, unit price in zł and gr, value, total, the clause «Spis zakończono na pozycji …», the owner's signature. Valued at purchase price or the lower market price (§ 22 ust. 1), within 14 days (§ 22 ust. 7).
- Filed nowhere: the value is entered in the book (§ 22 ust. 6) and becomes next year's opening remanent (§ 20 ust. 2); it feeds the annual income and JPK_PKPIR. The law sets no form of signature (§ 21 ust. 2): a pen signature on the printout is enough, so the owner is not sent to any login for it; the signed sheet stays with the books.
In December also check the PKD codes in CEIDG: PKD 2007 codes are allowed only until 31.12.2026 (law.yaml `ceidg.pkd2007_until`); a business registered earlier files a free CEIDG change to PKD 2025 codes, which the owner signs.

**Annual filings**
- **PIT-36** by 30 April (`pit.return_deadline`): income per KPiR, social ZUS deducted (only paid and not in costs), advances, reliefs (children, internet, IKZE). Ask the owner for family facts once a year.
- **JPK_PKPIR(3)** with the same deadline (`pit.jpk_pkpir_and_st`): a PIT taxpayer who sends JPK_V7M files the book for tax years from 2026; first file for 2026, by 30 April 2027 (PIT art. 24a ust. 1e, MF Q&A JPK_PD, questions 10 and 116). The fixed-asset register is kept, but JPK_ST(1) is not sent for 2026–2028 (`pit.jpk_st.exempt_years`). The book is kept in Polish and in PLN (`kpir.language_and_currency`).
- **Health annual settlement** (`zdr.annual_settlement`): in the DRA for April, due 20 May; a shortfall is paid by the same date. A refund goes through the application ZUS prepares on the eZUS profile, within a month of the PIT return deadline; a late application is left unexamined (`zdr.refund_application`). From 17.09.2027 ZUS refunds without an application when the settlement came in time (`zdr.refund_ex_officio`), so this is first used for the settlement for 2027.
- **Mały ZUS Plus base**: `$KS zus mzp --income … --days … --year <next year> --social-in-costs …` gives 0.5 × (annual income ÷ calendar days in business × 30), each step rounded to the grosz, with social contributions booked as costs added back, floor 30 % of the January minimum wage, ceiling 60 % of the forecast average wage (`sus.mzp.formula`). The data goes in the DRA for January, due 20 February, shifted (`sus.mzp.data_in_january_dra`).

**Keeping documents**
Books and documents stay until the tax obligation is time-barred: 5 years from the end of the year in which the payment deadline fell (`ordynacja.retention`), so documents of a tax year are kept to the end of the sixth year after it, unless the period was interrupted; the accountant confirms. KSeF holds structured invoices for 10 years (`vat.ksef.retention`). Copies of ZUS settlement documents: 5 years from sending (`sus.documents_retention`).

## Check the result
A one-page yearly note among the owner's private notes (summary only), a reminder in the owner's calendar for each date above, and `$KS ledger revenue` read at every close.

## Pitfalls
- A sum from notes is an estimate. The figure for the limit comes from the books of the whole year, corrections included; what counts as revenue here is a question for the accountant when corrections move between years.
- The engine has no generator for JPK_PKPIR and JPK_ST and no comparison of tax forms. The plan is in the project hub.
- Bills are not parameters: a pending PIT scale stays out of the comparison until it is in Dziennik Ustaw.
- A decided RWS application cannot be withdrawn or corrected (`sus.rws.no_withdrawal`).

## Files
- `rulebook/pl/law.yaml` in the repository root: quote and source of every rule above.
- `references/lessons.md`: general lessons only, not read in normal work; what happened goes to the owner's private notes.
- `references/history.md`: text moved out of this file, not read in normal work.
