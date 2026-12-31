# The end of a year and the start of the next

## Before New Year
- **Stock-taking** (spis z natury): `kpir.spis_z_natury`; the sheet and its value, `kpir.spis_sheet`; other days of a year and an empty stock, `kpir.spis_days`.
- **Limits**, compared with the revenue of the year in the person's own program: `zus.maly_zus_plus.revenue_limit.YYYY`, `vat.exemption_limit.YYYY`.
- **Rules that end or start with the year.** Search the rules for the last day of the old year and the first day of the new one. Known cases: `ksef.outside_limit_2026`, `ksef.cash_register_invoices_until`, `vat.ksef_number_in_transfer`, `pit.art22p.white_list_until_2026`, `pit.internet_relief_ends_2027`, `vat.split_payment.list_2027`, `ceidg.pkd2007_until`.
- **Invoices around the date.** An invoice issued before New Year and paid after it can follow the old rule, as with `pit.art22p.white_list_until_2026`; the rule says which date decides.

## January and February
- December is closed like any month: ZUS, PIT advance, JPK_V7M, VAT-UE.
- Mały ZUS Plus: check first whether the person may use it, `sus.mzp.months` and `sus.mzp.min_days_previous_year`. Moving to it needs a new registration, `sus.mzp.registration_in_january`, and so does losing it, `sus.mzp.leaving`; the figures of the past year come later, `sus.mzp.data_in_january_dra`.
- New values: `minimum_wage.YYYY`, `forecast_average_wage.YYYY`, the ZUS rates, the tax scale. What is not `verified` yet is not a number to work with.
- The health contribution changes its minimum in February: `zus.health.skala.minimum_base.YYYY-MM-DD`.
- **Another form of taxation for the new year?** The choice is made once for a year: the day is `pit.form.flat_due_day` or `pit.form.ryczalt_due_day`, the way `pit.form.through_ceidg`; without a new choice the old form stays (`pit.form.stays_next_years`). Whether it pays off is a calculation for the engine or the accountant.

## Spring: the annual return
1. The book of the whole year is complete and agrees with the bank and KSeF.
2. `pit.return_deadline`: the return on the tax scale and on the flat tax; its note names the forms. On ryczałt PIT-28: `pit.ryczalt.return_deadline`.
3. `pit.jpk_pkpir_and_st`: who sends the book as a file, and for which year; its note says what is not sent.
4. On the tax scale and on the flat tax the tax still due is paid by the same day. On ryczałt the act names no day for it: each month or quarter had its own, so the rest is usually late already; pay it at once, with interest (`ordynacja.interest_self_counted`). The exception, the exempt year of a first business, is only for those who met all its conditions (employees in every month before it, a written statement to the office in time): the note of `pit.ryczalt.return_deadline`. An overpayment comes back to the account the person gave to the office.

## After the return
- `zdr.annual_settlement`: the health contribution of the year is settled in one DRA.
- Too much was paid: `zdr.refund_application`. The period is short; put it into the calendar when the return is sent.

## A pause: suspending the business
1. May the person do it? `suspension.who`, `suspension.shortest`, `suspension.start_and_end`. What is allowed meanwhile: `suspension.allowed`.
2. Which day? It may be earlier than the application, if the business really stood still: `suspension.start_and_end`. A month suspended in part still costs the whole health contribution, `suspension.zus_part_month`, and still needs the JPK file, `suspension.vat_return`. Suspend from the first day of a month when the work allows it.
3. What stops: `suspension.zus`, `suspension.pit_advances`, `suspension.depreciation`. What does not: the annual return, and JPK_V7M for the exceptions of its rule. Ask about foreign subscriptions that go on.
4. Before a long pause: `suspension.vat_register`, `suspension.health_cover`.
5. Starting again: `suspension.resume_zus`; look at the white list before the first invoice.

## Keep
`ordynacja.retention`, `sus.documents_retention`, `vat.ksef.retention`. A folder per year with the book, the invoices from outside KSeF, the bank statements, every UPO, and the confirmations of VIES and of the white list.

## Questions people ask in January
- "How much is ZUS now?" Give what is verified and name what is still missing: [zus.md](zus.md).
- "Did the tax scale change?" Only from `pit.skala.first_rate.YYYY` and its neighbours: [pit.md](pit.md).
- "What is new with KSeF?" [documents-ksef.md](documents-ksef.md).
