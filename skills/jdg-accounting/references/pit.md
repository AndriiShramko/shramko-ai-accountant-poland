# PIT

## Which form of tax
Say what each form takes and gives, never which one is better: that depends on numbers the person counts with their program or accountant.
- Nothing chosen: `pit.form.scale_by_default`. The choice stays: `pit.form.stays_next_years`.
- By when: `pit.form.flat_due_day`, `pit.form.ryczalt_due_day`; how: `pit.form.through_ceidg`; later in the year: `pit.form.change_before_due_day`.
- Flat tax: `pit.flat.rate`, `pit.flat.what_lowers_income`, `pit.flat.health_deduction_limit_2027`; lost: `pit.flat.lost_former_employer`. A very high income, here and on the scale: `pit.solidarity_levy`.
- Lump sum (ryczałt): paid by `pit.ryczalt.payment_due_day`, the return PIT-28 by `pit.ryczalt.return_deadline`; `pit.form.ryczalt_due_day` is only the day for choosing it. `pit.ryczalt.on_revenue`, `pit.ryczalt.revenue_limit_2027`, `pit.ryczalt.not_for`; lost: `pit.ryczalt.lost_former_employer`; new: `pit.ryczalt.related_rent_2027`. The rates by activity are not in the base: art. 12 of its act.
- Tax card (karta): `pit.karta.only_continued`, `pit.karta.leave_by`.
- Only on the scale: `pit.child_relief_scale_only`. A joint return: `pit.joint_return_not_with`. The health contribution differs too: [zus.md](zus.md).

What follows is the tax scale (skala). The other forms are counted differently: say so and do not carry these steps over.

## Not a business yet
Small sales can go without registration. May the person do it: `unregistered.who`. How much: `unregistered.quarter_limit.YYYY`, from `unregistered.limit_share`. Too much: `unregistered.limit_passed`. What is still owed: `unregistered.pit`, `unregistered.vat`, `unregistered.zus`.

## The rules of a year
- `pit.skala.first_rate.YYYY`, `pit.skala.threshold.YYYY`, `pit.skala.second_rate.YYYY`
- `pit.skala.tax_reducing_amount.YYYY`

Around the New Year the scale of the new year may not be confirmed yet. Then give no number: say that it waits for the published act, and explain the steps below without amounts.

## How the monthly advance is made
It is counted from the start of the year, not from the month alone (PIT act, art. 44 ust. 3):
1. Revenue minus costs, from the start of the year to the end of this month.
2. Minus the social contributions the owner paid in that time, if they were not booked as a cost. On the scale the health contribution lowers neither the income nor the tax.
3. The tax by the scale, minus the tax-reducing amount.
4. Minus the advances due for the earlier months. What is left is the advance of this month.

So one good month raises it, and a weak month can bring it to zero.

The day: `pit.advance_due_day`, also for December (art. 44 ust. 6); on ryczałt `pit.ryczalt.payment_due_day`, also for December (art. 21 ust. 1 of its act). No monthly form is sent, only a transfer to the person's own tax micro-account.

## Which month
- Revenue: the day the goods were handed over or the service was done, not later than the invoice or the payment (art. 14 ust. 1c).
- Without an invoice, in periods, a prepayment: `pit.revenue_day.done`, `pit.revenue_day.no_invoice`, `pit.revenue_day.periods`, `pit.revenue_day.prepayment`. VAT on a prepayment comes earlier: `vat.prepayment_day`.
- Only when paid, if the person chose it in time: `pit.revenue_day.cash_method`, `pit.revenue_day.cash_method_day`.
- Cost in the KPiR: the day on which the invoice was issued (art. 22 ust. 6b).
- Foreign currency: `exchange_rates.pit.YYYY`.

## Is it a cost?
The column of the book: `kpir.cost_columns`.
Ask three questions:
1. Was it bought to earn, or to keep the source of the income (art. 22 ust. 1)?
2. Is there a document?
3. Is it outside the list of what is never a cost (art. 23)?

Then:
- VAT that was deducted is not a cost.
- An expensive thing used for longer than a year is as a rule written off over time (art. 22a and the next ones). The base has no rule for it yet.
- Something used privately too: only the business part, with a reason that can be shown.
- Paid the wrong way: `pit.art22p.cash_limit`; for invoices of the old year also `pit.art22p.white_list_until_2026`, `pit.art22p.split_payment_until_2026`. Money collected for another seller: `pit.collected_payment.white_list_until_2026`.
- Another depreciation rate for the year: `pit.depreciation_rate_change_2027`. The internet relief: `pit.internet_relief`, `pit.internet_relief_ends_2027`.

## A car
First ask whose car it is, how it is driven and since when the firm has it. No plate number, no price.
- In the assets of the firm, or leased: the value counts up to a limit, `pit.car.limit_electric`, `pit.car.limit_low_emission` or `pit.car.limit_other`; an older one: `pit.car.limit_before_2026`. The proof: `pit.car.co2_proof`. Lease and rent: `pit.car.lease_limit`. Insurance: `pit.car.insurance_limit`.
- Fuel and service of such a car, driven privately too: `pit.car.mixed_use_share`; without a log: `pit.car.log_for_full_cost`.
- The owner's private car: `pit.car.private_car_share`.
- VAT that was not deducted: `pit.car.vat_not_deducted`. The VAT of a car: [vat-jpk.md](vat-jpk.md).

Doubtful costs are the person's decision or their accountant's. Say what the article says and what an inspector would ask.

## The year
`pit.return_deadline`, on ryczałt `pit.ryczalt.return_deadline`, and `pit.jpk_pkpir_and_st`: [year.md](year.md).

## Let the engine count
On the person's computer: `python -m shramko_ksiegowy.close` counts the income from the start of the year, the advance and the next health contribution from a sorted register. It refuses a final result while a rule of that year is not verified.
