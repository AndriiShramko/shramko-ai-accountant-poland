---
name: ksiegowy-klasyfikuj
description: "Разнести документы JDG: PIT, режим VAT для JPK, дата и курс, GTU, фирма или личное. Вызывать при «классифицируй», «jak zaksięgować», вопросе, как провести фактуру."
metadata:
  owner: andrii
  status: active
  version: "0.3.0"
  last_verified: "none"
  verify_result: "none"
  tested_models: "none"
---

# /ksiegowy-klasyfikuj: what each document is for tax

Input `register.collect.json`, output `register.json` (the format `shramko_ksiegowy.close` reads: `pit`, `vat_treatment`, `deductible`, `rate_date`, plus JPK fields). A choice that is not obvious becomes a row in the ledger: `ledger question --period … --doc … --topic … --text …`, closed with `ledger answer`, with the rule and who decided.

## When not to use
- Collecting documents: /ksiegowy-zbierz.
- A document of a period that already has a UPO: /ksiegowy-korekta.

## Steps
`KS="python ${CLAUDE_SKILL_DIR}/../ksiegowy/scripts/ks.py"`

Cheapest first:
1. **Known counterparty**: `$KS ledger history --counterparty "<part of name or tax id>"` shows how it was classified before; the card in the vault folder Контрагенты holds its VAT regime, GTU and KSeF need. Apply it. Script, zero tokens.
2. **New counterparty**: the default model with the rulebook excerpt → proposal and reason; stored after the reviewer or the owner confirms.
3. **Unclear law** (a new type of transaction, mixed use, corrections across periods): the strongest model, one agent, sources attached → a question row. Still unclear → a question to the reviewer, never a guess.

## Rules that are easy to get wrong
- PIT revenue date (art. 14 ust. 1c): service completion, not later than invoice or payment. KPiR cost date: invoice issue date (art. 22 ust. 6b).
- Rate (PIT art. 11a, VAT art. 31a): NBP table A, last working day before the event; a correction for an error uses the rate of the corrected invoice (`rate_date`).
- Corrections (art. 14 ust. 1m): error or obvious mistake → original period; later events → period of the correcting invoice.
- Import of services: K_29/K_30 only for art. 28b services bought from a VAT taxpayer of another EU Member State; every other import of services → K_27/K_28 (`vat.jpk.k29_only_eu_vat_taxpayers`). In the register: `import_services_eu_28b` and `import_services_non_eu`.
- Every line that feeds VAT-UE (`services_eu_28b`, WDT, WNT, `import_services_eu_28b`) needs `counterparty_vat_id`: the EU VAT ID with its two-letter prefix (EL for Greece, XI for Northern Ireland) matching `counterparty_country`. The close stops without it.
- Counterparty status at the time of the sale or purchase, not only the format: a new EU business buyer gets a VIES check when the sale is made and the consultation number is recorded (`vat.customer_status.vies`); a buyer outside the EU needs proof of business status, a VAT or similar business number (`vat.customer_status.non_eu`); a Polish seller whose VAT is deducted gets a white-list check on the invoice date, `Czynny` or `vat_status_override` with a reason (`vat.supplier_status.white_list`). `$KS counterparty_check period <YYYY-MM>` keeps the evidence in `checks/counterparty-checks-<YYYY-MM>.json`.
- A transaction with no output tax shows «0.00» in the tax field (`vat.jpk.zero_output_tax`): register flag `exempt_reverse_charge: true`, the accountant confirms the exemption.
- Foreign invoice in JPK: marker per the MF table (BFK for invoices outside KSeF, DI only without an invoice). The generator reads `rulebook/pl/jpk_v7m_fields.yaml`.
- GTU_12: intangible services, listed by PKWiU in the MF brochure (advisory, management, marketing and advertising 73.1, research and development 72, and others). Own sales of training or consulting need the code checked against the list. Reverse-charge rows carry no GTU.
- No buyer NIP on a domestic invoice → no VAT deduction; PIT cost at gross only if the business purpose is documented.
- Deduction follows `vat_treatment`: `no_deduction`, `not_vat` or null never deduct, so the VAT goes into the PIT cost; `deductible: false` only switches a purchase treatment off. `deductible: true` with a treatment that cannot deduct stops the close.
- Hotels, apartments, hostels, restaurants, catering, bars: set `cost_category` (`accommodation`, `catering`, `representation`, `other`). Input VAT on accommodation and catering is never deducted (`vat.no_deduction.accommodation_catering`): `vat_treatment: no_deduction`, PIT cost at gross. The only exceptions are named per document in `no_deduction_exception`: `passenger_meals` (a passenger carrier buying ready meals for passengers) or `accommodation_resale` (bought for resale, taxed under art. 8 ust. 2a). The close stops otherwise; extract flags such a record without `cost_category` as `no_deduction_candidate`.
- Platform income (Stripe, stock sites, marketplaces) is business revenue regardless of channel; date by the platform sales report, else the payout date.
- Digital files or apps sold through an EU platform that takes the buyer's payment or sets the terms: the platform is the supplier to the buyer (art. 9a ust. 1 of Reg. 282/2011), whatever its own terms say. The owner's sale is a B2B service to the platform: art. 28b, NP, VAT-UE part E with the platform's VAT ID checked in VIES, base = the payout (price minus commission), FX rate of the day before the sale. The owner must invoice the platform by the 15th of the next month (art. 106i ust. 1); until 31.12.2026 outside KSeF when invoiced sales of that month are ≤ 10 000 zł (art. 145m), marker BFK. Self-billing (Meta) replaces that invoice.
- Fiscal host (Open Collective, record kinds from /ksiegowy-zbierz): the collective's balance and bounties paid to others are not the taxpayer's. `sales_invoice_fiscal_host` is his own sale to the host: for the Belgian host `europe` art. 28b, reverse charge, K_11 and K_12, VAT-UE C (card in Контрагенты). `reimbursement_fiscal_host` is not booked if the item was bought privately; an item already in KPiR makes the reimbursement revenue, so a question row. A donation that reached him directly (`donation`) is a question row, never revenue by default. Open questions OQ-FISCAL-HOST, OQ-DONATION-DIRECT, OQ-HOST-REIMBURSEMENT in `rulebook/pl/law.yaml`.
- Private use (home internet, mixed subscriptions): default from the profile; never invent a business share.

## Check the result
`$KS ledger import-register register.json --period …`, then `$KS ledger status` shows `unclassified 0`. Records with doubts are rows under open questions and go to /ksiegowy-przeglad.

## Pitfalls
- A register entry with `pit` set but no `vat_treatment` key counts as unclassified; outside the VAT register it needs `vat_treatment: null` or `not_vat`.
- The ledger stores the counterparty name, tax id and country, not its treatment. The treatment is read from earlier documents with `ledger history`.
- The engine ignores `service_completion_date`, so the month of revenue is decided here.

## Files
- `rulebook/pl/jpk_v7m_fields.yaml` in the repository root: treatments and markers.
- `references/lessons.md`: raw lessons, not read in normal work.
- `references/history.md`: text moved out of this file, not read in normal work.
