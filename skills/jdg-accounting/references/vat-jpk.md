# VAT and JPK_V7M

JPK_V7M is one file with the sales and purchases of a month and the VAT return. An active VAT payer sends it for every month, also without sales. The day is `vat.declaration.due_day`; the VAT is paid by the same day, `vat.payment_due_day`.

## First: payer or exempt?
`vat.exemption_limit.YYYY` is the limit for small sellers, `vat.exemption_started_during_year` for a firm that starts during the year. Some sales take the exemption away whatever the amount: `vat.exemption_not_for`. What is not counted: `vat.exemption_not_counted`; counted too: `vat.exemption_own_goods_abroad_2027`. The limit is crossed: `vat.exemption_lost_from`, with `vat.exemption_register_before`. By choice: `vat.exemption_give_up`. Back again: `vat.exemption_return_after`. Struck off VAT: `vat.registration.refused_overdue_2027`; off CEIDG: `vat.registration.ends_with_ceidg_2027`. As a rule an exempt person sends no JPK_V7M, but buying services from abroad can still bring duties: not covered here, ask the tax office.

## Sales
| Buyer | What happens |
|---|---|
| anyone in Poland | Polish VAT; standard rate `vat.standard_rate_percent.YYYY`, a lower one or an exemption only for what the act lists |
| firm in another EU country, a service | as a rule no Polish VAT, the buyer accounts for it (art. 28b); needs `vat.customer_status.vies`; goes into VAT-UE too |
| firm outside the EU, a service | as a rule no Polish VAT (art. 28b); needs `vat.customer_status.non_eu` |
| goods sent abroad, private persons abroad | own rules, not covered: ask an accountant |

"As a rule": services tied to a place, such as land, events, meals or passenger transport, follow other articles (art. 28e and the next ones).

## Cash register (kasa fiskalna)
Ask whom the person sells to, not how much they earn. Only businesses as buyers: no cash register.
- The duty: `vat.cash_register.duty`. Without one: `vat.cash_register.exempt_up_to`, `vat.cash_register.paid_by_bank` or `vat.cash_register.exempt_kinds`; read all of them before you say that a cash register is needed.
- Look at the list before the amount: `vat.cash_register.first_sale_goods`, `vat.cash_register.first_sale_services`. One such sale: `vat.cash_register.lost_at_once`.
- The amount is crossed: `vat.cash_register.months_after_crossing`; no way back by the amount: `vat.cash_register.no_return_after_duty`. Selling without it: `vat.cash_register.penalty_input_vat`.
- Receipts and invoices: `vat.cash_register.receipt_only_2027`, `vat.cash_register.invoice_needs_nip_on_receipt`, and [documents-ksef.md](documents-ksef.md).
- The end of a cash register: `vat.cash_register.deregister_days`, `vat.cash_register.deregister_fine_2027`.

## Purchases
- VAT can be deducted when the purchase serves taxed sales of the business and there is an invoice.
- Not from hotels and restaurants, apart from the exceptions the rule names: `vat.no_deduction.accommodation_catering`.
- A car driven privately too: `vat.car.half`. For the business only: `vat.car.full`, with the log `vat.car.log` and the notice VAT-26 by `vat.car.vat26_due`; late: `vat.car.vat26_late`.
- Before deducting, check the seller: `vat.supplier_status.white_list`. Paying by split payment: [documents-ksef.md](documents-ksef.md).
- VAT of another country on a foreign invoice is not Polish VAT. It is not deducted in JPK_V7M.

## Services from abroad (import usług)
Software, advertising or hosting from a foreign firm: the buyer accounts for the Polish VAT. The same amount is usually output and input VAT in one file.
- Which field: `vat.jpk.k29_only_eu_vat_taxpayers`. What decides is whether the seller is a VAT payer of another EU country, not the language or the address of its web page.
- No VAT due: `vat.jpk.zero_output_tax`.
- A common trap: the account at the service has no VAT number, so the invoice carries foreign VAT as for a private person. The person enters their EU VAT number in the settings of the service.

## An invoice nobody paid
Bad debt relief (ulga na złe długi). Ask first who did not pay: the client or the person.
- **The client:** a right. VAT: `vat.bad_debt.seller_days`, `vat.bad_debt.seller_conditions`, for the cash method `vat.bad_debt.small_taxpayer_cash_2027`. PIT: `pit.bad_debt.seller_days`, `pit.bad_debt.advances`, `pit.bad_debt.conditions`, on ryczałt `pit.bad_debt.ryczalt`. The client pays later: `vat.bad_debt.paid_later`.
- **The person:** a duty, also when the seller does nothing: `vat.bad_debt.buyer_days`, `pit.bad_debt.buyer`.

## Check the file before the person signs
1. Every sales invoice of the month is there, none twice, and with its KSeF number when it has one.
2. Every purchase has its document and a checked seller, and nothing from hotels and restaurants is deducted outside those exceptions.
3. Import of services stands on the output side, and on the input side when the VAT can be deducted.
4. Sales to EU firms agree with VAT-UE: [vat-ue.md](vat-ue.md).
5. The sums of the return equal the sums of the list, and a surplus from the month before is carried over.
6. After sending, the UPO is saved. Without the UPO the file has not arrived.

## Errors
`vat.jpk.correction_14d`, `vat.jpk.summons_14d`, `vat.jpk.penalty_per_error`, `vat.jpk.penalty_not_with_kks`. The steps are in [fix-an-error.md](fix-an-error.md).

## Let the engine build it
On the person's computer: `python -m shramko_ksiegowy.jpk_v7m` writes the file and checks it against the official schema, `python -m shramko_ksiegowy.counterparty_check` asks VIES and the white list and keeps the answer. Without the engine: the person's invoicing program, or the free form of the tax office reached from https://www.podatki.gov.pl.

`python -m shramko_ksiegowy.jpk_send` sends it to the MF gateway without e-US, signed with the authorising data (`vat.jpk.auth_data_signature`, `vat.jpk.auth_data_income_year`). The person types them once in its window, Windows keeps them encrypted, and they press «Wyślij» after seeing the sums; you never type or read them. Proof: the UPO saved next to the file (`vat.jpk.upo_is_the_proof`).
