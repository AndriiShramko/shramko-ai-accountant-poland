---
name: ksiegowy-rok
description: Yearly duties of a Polish JDG — threshold counters (Mały ZUS Plus 120 000 zł, ryczałt, VAT), the free ZUS month (wakacje składkowe), annual PIT-36 and health reconciliation, Mały ZUS Plus base, and the December–January comparison of skala vs liniowy vs ryczałt. Use for «годовая декларация», «PIT-36», «какую форму налога выбрать», «wakacje składkowe», «limit».
version: 0.2.0
---

# /ksiegowy-rok — thresholds and annual decisions

## Running counters (every close)
- Revenue YTD vs **120 000 zł** (Mały ZUS Plus eligibility next year) — warn at 100 000; record the month of crossing. Losing it means the full social base next year (rulebook value).
- Revenue vs ryczałt limit, VAT-related limits, payments > 15 000 zł only by bank (PIT art. 22p).
- Months of Mały ZUS Plus used in the 60-month window (36 allowed).

## Wakacje składkowe (one month per year without social contributions)
Application RWS in PUE ZUS **in the month before** the free month (e.g. for November by the end of October). Check in PUE whether it was used this year (eZUS → Sprawy płatnika → Wakacje składkowe); propose the month with the highest saving; the owner submits.
- The form has statements under criminal liability and a de minimis block (previous RWS months count as de minimis aid) — the agent prepares the facts and saves a draft; the owner ticks the statements and signs.
- A decided application cannot be withdrawn or corrected (SUS art. 36e ust. 3). ZUS issues a decision when it does not grant the application in full, or when an inquiry or control finds that the conditions of art. 17a or 17b were not met (ust. 4). For the free month the settlement documents are filed by the usual deadline (art. 47 ust. 2fa) and the health contribution is paid on time. Calendar both as «ПОСЛЕДНИЙ ДЕНЬ»: the RWS application (by the last day of the month before the free month, e.g. 30 November for December), and the DRA and health payment for the free month (the 20th of the following month, shifted).

## December → January: tax form for next year
Compare skala / liniowy / ryczałt on actual Jan–Nov data + forecast with **enacted** parameters only (drafts marked pending). Include ZUS consequences (health rules per form), the ryczałt rate by PKWiU of each service (8.5 % / 12 % / 15 % — mixed activities need separate records), deductions available per form. The owner decides; change is reported in CEIDG by the 20th of the month after the first revenue of the year (shifted to a working day).

## Annual filings
- **PIT-36** by 30 April (calendar as «ПОСЛЕДНИЙ ДЕНЬ»): income per KPiR, social ZUS deducted (only paid and not in costs), advances, reliefs (children, internet, IKZE) — ask the owner for family facts once a year.
- **Health contribution annual reconciliation** (art. 81 ust. 2k–2o of the health act): shown in the settlement document for the month in which the PIT return deadline falls, so the DRA for April, due 20 May. A shortfall is paid by the same date (ust. 2l). A refund goes through the application ZUS prepares on the eZUS profile (ust. 2m), filed within a month of the PIT return deadline (ust. 2n); a late application is left unexamined (ust. 2o).
- **Mały ZUS Plus** (SUS art. 18c): base = 0.5 × (annual income ÷ calendar days in business × 30), each step rounded to the grosz (ust. 3–4), with social contributions booked as costs added back to income (ust. 4a); floor 30 % of the January minimum wage, ceiling 60 % of the forecast average wage (ust. 2). The revenue limit shrinks in proportion to days in business (ust. 7). The data goes in the DRA for January (ust. 9), due 20 February, shifted to the next working day when needed.
- **JPK_PKPIR(3) and JPK_ST(1)**: a PIT taxpayer who sends JPK_V7M files the book and the fixed-asset register for tax years starting after 31.12.2025 (MF Q&A JPK_PD, questions 10 and 116), by the PIT return deadline (PIT art. 24a ust. 1e). First files: for 2026, by 30.04.2027. The engine has no generator for them yet.

## Output
A one-page yearly note in the vault (summary only) and reminders in the owner's calendar for each date above.
