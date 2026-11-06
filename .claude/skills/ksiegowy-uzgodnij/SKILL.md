---
name: ksiegowy-uzgodnij
description: Reconcile a Polish JDG's books — match bank payments to documents, find payments without documents and documents without payments, and compare what the books say is due with the official balances (PUE ZUS «Stan rozliczeń», e-Urząd Skarbowy) to detect arrears or overpayments. Use for «сверка», «есть ли долги», «uzgodnienie», «saldo ZUS», weekly and before every close.
version: 0.2.0
---

# /ksiegowy-uzgodnij — reconciliation and official balances

## 1. Payments ↔ documents (script first)
- Fuzzy match by amount (± card FX difference), date window and counterparty name; output: matched, `payment_without_document`, `document_without_payment`.
- Remaining ambiguous pairs → Sonnet (medium) with both records only.
- Card-funded transfers in credit-card statements may lack the recipient — only transfers labelled to ZUS/US are tax payments.

## 2. Taxes and contributions paid vs due
Build a table per obligation and period: **due** (from the books/accountant), **paid** (bank: date, amount, account — ZUS NRS or tax micro-account), **difference**, **interest** (`shramko_ksiegowy.interest.late_interest`, rate from the rulebook). The no-charge thresholds differ: tax interest up to 3× the registered-letter fee (Ordynacja art. 54 §1 pkt 5), ZUS interest up to 1 % of the minimum wage (SUS art. 23 ust. 1a). The 50 % rate of art. 56a never applies to ZUS (art. 23 ust. 1).
- ZUS credits a payment to the oldest debt first; the balance can only be confirmed in PUE ZUS.
- A "suspected arrear" from the bank scan stays suspected until the official balance confirms it — it never enters the "to pay" total.
- Payment timing: take the date of the bank's execution confirmation (not the order date) and compare it with the deadline. A payment after the deadline is listed as late, with the days late and an interest estimate, until the official balance confirms the period.

## 3. Official balances (owner logs in, agent reads)
1. Open PUE ZUS (eZUS) for the owner → he logs in → read «Stan rozliczeń», submitted DRA for every month of the year with the submission dates (the DRA for the previous month must be visible before the 20th), unread letters, RWS (wakacje składkowe) availability.
2. Open e-Urząd Skarbowy → read tax balance / arrears, UPO of the last JPK_V7M (carry-over P_62), annual PIT status, e-Doręczenia address.
Never type the owner's credentials; never store screenshots with identifiers in the repo.

Lessons from the first real run (keep):
- A bank scan over-estimates ZUS arrears (payments from other accounts/cards, ZUS allocation) — the eZUS saldo is the only truth; it showed an overpayment where the scan suggested ~2.4k of debt.
- e-US «Rozliczenia → PIT» lists advances **only as they are paid** (the office cannot see unpaid self-assessed advances, so «no arrears» there is not proof). Compare the payments per period with the advances due from the books; the gap is a real arrear with interest.
- e-US «Raport podatnika»: check the refund account, the contact data, active UPL-1 proxies (revoke the former accountant after handover) and the tax office code used in JPK.
- eZUS «Podstawa wymiaru składek MDG» shows the Mały ZUS Plus base and the previous-year income ZUS used — verify the social contribution against it.

## Output
`<ledger_home>/<YYYY>/<MM>/reconciliation.json` + a short section in the month report: confirmed arrears (with interest to today), overpayments, unmatched items with the action for each. Update the counterparty memory with newly identified payees.
