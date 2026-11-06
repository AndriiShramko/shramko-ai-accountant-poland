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
- **The exemption can be revoked** (real case: a granted RWS later replaced by a ZUS decision «obowiązek opłacenia składek») — for the free month, the DRA must be filed and the health contribution paid on time. Calendar both as «ПОСЛЕДНИЙ ДЕНЬ»: the RWS application (by the last day of the month before the free month, e.g. 30 November for December), and the DRA and health payment for the free month (the 20th of the following month, shifted).

## December → January: tax form for next year
Compare skala / liniowy / ryczałt on actual Jan–Nov data + forecast with **enacted** parameters only (drafts marked pending). Include ZUS consequences (health rules per form), the ryczałt rate by PKWiU of each service (8.5 % / 12 % / 15 % — mixed activities need separate records), deductions available per form. The owner decides; change is reported in CEIDG by the 20th of the month after the first revenue of the year (shifted to a working day).

## Annual filings
- **PIT-36** by 30 April (calendar as «ПОСЛЕДНИЙ ДЕНЬ»): income per KPiR, social ZUS deducted (only paid and not in costs), advances, reliefs (children, internet, IKZE) — ask the owner for family facts once a year.
- **Health contribution annual reconciliation** (by 20 May, last year's date; check the official schedule in PUE each spring): overpayment refund request / underpayment.
- **Mały ZUS Plus**: income of the previous year in DRA by 20 February (check the rule each year; shifted to the next working day when it falls on a weekend) (base = 50 % of average monthly income; costs-booked social contributions are added back, art. 18c ust. 4a).
- **JPK_PKPIR**: the start year and the frequency are disputed in secondary sources (2026 or 2027). Verify on podatki.gov.pl before adding a calendar entry.

## Output
A one-page yearly note in the vault (summary only) and reminders in the owner's calendar for each date above.
