# VAT-UE: the list of EU transactions

A separate list sent next to JPK_V7M. When and by which day: `vat.ue.only_months_with_transactions`. Nothing from the next list in a month: nothing is sent, there is no "zero" VAT-UE.

## What goes in (VAT act, art. 100 ust. 1)
- Services sold to firms in other EU countries, when the buyer accounts for the VAT (art. 28b).
- Goods sold to firms in other EU countries (WDT).
- Goods bought from firms in other EU countries (WNT), also in a month without any sales.
- Less often: triangular transactions and goods moved to a call-off stock.

## What stays out
- **Services bought from EU firms** (software, advertising). They go only into JPK_V7M. This is the most frequent confusion.
- Goods sold by a business exempt from VAT because its sales are small (art. 113): it has no WDT, except a new means of transport, `vat.ue.wdt_zero_rate`.
- Sales to private persons: see the next chapter.
- Anything with firms outside the EU.

## Sales to private persons in the EU
Ask what is sold: goods sent there, an electronic service, a live lesson or show over the internet, or other work done by a person? `oss.which_sales`.
1. Goods and electronic services, all countries together: `oss.limit`; which goods count by the new rule: `oss.limit_goods_from_poland_2027`.
2. Below it: Polish VAT, in JPK_V7M with the mark WSTO_EE. Above it: `oss.over_limit` (also a small firm's exemption abroad), `oss.what_it_is` with the day by which OSS still covers the first sale.
3. In OSS: `oss.return` (its day does not move from a weekend), `oss.not_in_jpk`, `oss.records`.
4. Before joining OSS early: `oss.own_choice`, `oss.registration_is_choice_2027`.

## Before the first transaction
The person registers for EU VAT in the tax office with the form VAT-R, before the first sale or purchase (art. 97). From then on they use the number with the prefix PL. Not sure whether they are registered? They look themselves up in VIES: https://ec.europa.eu/taxation_customs/vies/.

## Check the buyer
`vat.customer_status.vies`: the number the buyer gave must be confirmed.
1. The person checks the number on the day of the sale.
2. They save the confirmation next to the invoice: later nobody can prove what VIES showed that day.
3. The number is not valid: do not treat the buyer as a firm yet. Ask them to correct it, or take the question to an accountant before the invoice goes out.

## Compare with JPK_V7M
| VAT-UE | Field in JPK_V7M |
|---|---|
| services sold | K_12 |
| goods sold | K_21 |
| goods bought | K_23 |

The sums of the month must agree. When they do not, the usual reasons are an invoice in another month, a service booked as goods, or a purchase of services that got into the list by mistake.

## A car or another vehicle from the EU
The day of the VAT and the information on the vehicle: `vat.vehicle_from_eu.until_2026`, `vat.vehicle_from_eu.from_2027`.

## A mistake or a delay
- A wrong list is corrected with the form VAT-UEK, for the month where the mistake is.
- A list seems forgotten: look the same day for its UPO, also with whoever did the books. No UPO that day: the list is sent at once, without waiting for an answer.
- Goods sold (WDT) were missing or wrong in the list: the zero rate is lost unless the seller properly explains the failure in writing to the head of the tax office. The explanation goes together with the list or the correction: `vat.ue.wdt_zero_rate`.
- What the law says about it: `kks.vat_ue_late`, `kks.vat_ue_false`.
- The order of the steps: [fix-an-error.md](fix-an-error.md).

## Let the engine check
On the person's computer: `python -m shramko_ksiegowy.counterparty_check` asks VIES and keeps the answer with its date; `python -m shramko_ksiegowy.close` marks which documents of the month belong to VAT-UE.
