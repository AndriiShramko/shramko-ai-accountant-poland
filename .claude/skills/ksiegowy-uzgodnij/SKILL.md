---
name: ksiegowy-uzgodnij
description: "Сверить книги JDG с банком и сальдо eZUS и e-US: долги, переплаты, платежи без документов, проценты. Вызывать при «сверка», «есть ли долги», «saldo ZUS», перед закрытием."
metadata:
  owner: andrii
  status: active
  version: "0.5.0"
  last_verified: "none"
  verify_result: "none"
  tested_models: "none"
---

# /ksiegowy-uzgodnij: reconciliation and official balances

The official balance decides. A bank scan gives suspicions; only eZUS and e-Urząd Skarbowy confirm an arrear or an overpayment. The owner logs in, the agent reads. Never type the owner's credentials, and never store screenshots with identifiers in the repository.

## When not to use
- Fixing a filed period after a difference is found: /ksiegowy-korekta.
- Computing the month: /ksiegowy-zamknij.

## Steps
`KS="python ${CLAUDE_SKILL_DIR}/../ksiegowy/scripts/ks.py"`

1. **Payments and documents**: `$KS reconcile match --bank bank.json --docs docs.json [--decisions decisions.json] --out <ledger_home>/<YYYY>/<MM>/reconciliation.json`. Tiers in order: reference (invoice or KSeF number in the title), exact amount in a date window, card FX tolerance, batch. Exit 4: ambiguous pairs; only these go to the default model with both records, and its choice goes into decisions.json with `by`, then the command runs again. Exit 3: open items (`payment_without_document`, `document_without_payment`, `amount_breaks`), each with its hypothesis (fee, transposition) and an action. The thresholds are policy, not law: the output records the values used. From `vat.ksef_number_in_transfer` a transfer to an active Polish VAT payer for a KSeF invoice carries the KSeF number in the title, so the payment report gives the owner that number with each such payment, and incoming payments match on it first. Card-funded transfers in credit-card statements may lack the recipient: only transfers labelled to ZUS or US are tax payments.
2. **Taxes and contributions, paid against due**: a table per obligation and period: **due** (books or accountant), **paid** (bank: date, amount, account, ZUS NRS or tax micro-account), **difference**, **interest**: `$KS interest --amount … --deadline … --paid … --kind tax|zus`, rates from `rulebook/pl/interest_rates.yaml`.
   - The no-charge thresholds differ: tax interest up to 3× the registered-letter fee (`ordynacja.interest_threshold_tax`), ZUS interest up to 1 % of the minimum wage (`sus.interest_threshold`). The 50 % rate of art. 56a never applies to ZUS (`sus.no_art_56a`).
   - Payment timing: take the date of the bank's execution confirmation, not the order date, and compare it with the deadline. A payment after the deadline is listed as late, with the days late and an interest estimate, until the official balance confirms the period.
   - The amounts an accountant named are checked in the same way every month: a figure in a letter is not a payment. With no access to the account, the bank's own notices of transfers count as documents; a payment that no document shows by its deadline is «payment not seen», never «paid» and not yet «not paid».
   - Taking the books over, and every arrear or return the portal does not explain: «not filed» and «not paid» pass the gate of /ksiegowy first (Self-check, item 3), with the papers and mail of the previous accountant and the bank searched beside the portal.
   - A suspected arrear from the bank scan stays suspected until the official balance confirms it, and it never enters the «to pay» total.
3. **Official balances**:
   - eZUS: «Stan rozliczeń», every DRA of the year with its submission date (the DRA for the previous month must be visible before the 20th), unread letters, RWS availability.
   - e-Urząd Skarbowy: tax balance and arrears, UPO of the last JPK_V7M (carry-over P_62), annual PIT status, e-Doręczenia address (`edoreczenia.ceidg`), refund account, active UPL-1 proxies, the tax office code used in JPK.

## Check the result
`<ledger_home>/<YYYY>/<MM>/reconciliation.json` and a short section in the month report: confirmed arrears with interest to today, overpayments, unmatched items with the action for each. An arrear is shown with what happens without paying and the lawful ways beside paying (/ksiegowy «A demand for payment»). Newly identified payees go on their counterparty cards.

## Pitfalls
- A bank scan over-estimates ZUS arrears (payments from other accounts or cards, ZUS allocation). ZUS credits a payment to the oldest debt first, so the eZUS saldo can show an overpayment where the scan suggests a debt.
- e-US «Rozliczenia → PIT» lists advances only as they are paid: the office cannot see unpaid self-assessed advances, so «no arrears» there is not proof. Compare the payments per period with the advances due from the books; the gap is an arrear with interest once the bank statement shows no payment either and the finding passed the gate.
- e-US «Raport podatnika» shows every active UPL-1: one that is no longer needed stays valid until it is revoked.
- eZUS «Podstawa wymiaru składek MDG» shows the Mały ZUS Plus base and the previous-year income ZUS used: verify the social contribution against it.

## Files
- `references/lessons.md`: general lessons only, not read in normal work; what happened goes to the owner's private notes.
- `references/history.md`: text moved out of this file, not read in normal work.
