---
name: ksiegowy-klasyfikuj
description: Classify each collected document of a Polish JDG — PIT revenue/cost/cost-gross/exclude, VAT treatment for JPK_V7M (domestic rates, art. 28b, import of services EU/non-EU, WNT, import of goods), tax date and NBP rate date, business vs private — using the counterparty memory and the rulebook. Use for «классифицируй документы», «jak zaksięgować», «VAT treatment», step 2 of the close.
version: 0.1.0
---

# /ksiegowy-klasyfikuj — what each document is for tax

Input `register.collect.json` → output `register.json` (the format `shramko_ksiegowy.close` reads: `pit`, `vat_treatment`, `deductible`, `rate_date`, plus JPK fields). Every non-obvious choice writes a **decision record** (`decisions.yaml` in the ledger: document, choice, rule + article, confidence, who decided).

## Order (cheapest first)
1. **Counterparty memory** (`counterparties.yaml` in the private ledger; seeded from the taxpayer profile): known supplier/customer → apply its stored treatment. Script, zero tokens.
2. **New counterparty**: Sonnet (medium) with the rulebook excerpt in a cached prefix → proposal + reason; stored in memory after the reviewer or owner confirms.
3. **Unclear law** (new type of transaction, mixed use, corrections across periods): Opus (high), one agent, sources attached → decision record; still unclear → reviewer question, never a guess.

## Rules that are easy to get wrong (from the research notes; cite the article)
- PIT revenue date (art. 14 ust. 1c): service completion, not later than invoice/payment → keep `service_completion_date`; KPiR cost date = invoice issue date (art. 22 ust. 6b).
- Rate (art. 11a PIT, art. 31a VAT): NBP table A, last working day before the event; a correction for an error uses the corrected invoice's rate (`rate_date`).
- Corrections (art. 14 ust. 1m): error/obvious mistake → original period; later events → period of the correcting invoice.
- Import of services (MF brochure JPK_VAT from 01.02.2026): K_29/K_30 only for art. 28b services bought from a VAT taxpayer of another EU Member State; every other import of services → K_27/K_28. A transaction with no output tax shows «0.00» in the tax field.
- Foreign invoice in JPK: marker per the MF table (BFK for invoices outside KSeF, DI only without an invoice) — the generator reads `rulebook/pl/jpk_v7m_fields.yaml`.
- No buyer NIP on a domestic invoice → no VAT deduction; PIT cost at gross only if the business purpose is documented.
- Platform income (Stripe, stock sites, marketplaces) is business revenue regardless of channel; date by platform sales report, else payout date.
- Private use (home internet, mixed subscriptions): default from the profile; never invent a business share.

## Output check (script)
Every record has `pit` and `vat_treatment`; totals by treatment; list of records with confidence < threshold → `/ksiegowy-przeglad` queue.
