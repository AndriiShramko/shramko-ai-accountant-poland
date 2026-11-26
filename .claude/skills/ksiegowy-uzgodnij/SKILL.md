---
name: ksiegowy-uzgodnij
description: "Сверить книги JDG с банком и сальдо eZUS и e-US: долги, переплаты, платежи без документов, проценты. Вызывать при «сверка», «есть ли долги», «saldo ZUS», перед закрытием."
metadata:
  owner: andrii
  status: active
  version: "0.4.0"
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

1. **Payments and documents**: match by amount (± card FX difference), date window and counterparty name, and list matched, `payment_without_document`, `document_without_payment`. There is no script for this yet, so the bank text goes through a short throwaway script; only ambiguous pairs go to the default model, with both records. Card-funded transfers in credit-card statements may lack the recipient: only transfers labelled to ZUS or US are tax payments.
2. **Taxes and contributions, paid against due**: a table per obligation and period: **due** (books or accountant), **paid** (bank: date, amount, account, ZUS NRS or tax micro-account), **difference**, **interest**: `$KS interest --amount … --deadline … --paid … --kind tax|zus`, rates from `rulebook/pl/interest_rates.yaml`.
   - The no-charge thresholds differ: tax interest up to 3× the registered-letter fee (`ordynacja.interest_threshold_tax`), ZUS interest up to 1 % of the minimum wage (`sus.interest_threshold`). The 50 % rate of art. 56a never applies to ZUS (`sus.no_art_56a`).
   - Payment timing: take the date of the bank's execution confirmation, not the order date, and compare it with the deadline. A payment after the deadline is listed as late, with the days late and an interest estimate, until the official balance confirms the period.
   - Without bank access, the daily mBank e-mail «mBank - powiadomienie e-mail» (attachment `Powiadomienie e-mail z <date>.htm`, sent the next morning) lists every transfer of the day: download the attachments from the deadline week and look for ZUS and the tax micro-account. No such line by the deadline → «payment not seen», not «paid».
   - A suspected arrear from the bank scan stays suspected until the official balance confirms it, and it never enters the «to pay» total.
3. **Official balances**:
   - eZUS: «Stan rozliczeń», every DRA of the year with its submission date (the DRA for the previous month must be visible before the 20th), unread letters, RWS availability.
   - e-Urząd Skarbowy: tax balance and arrears, UPO of the last JPK_V7M (carry-over P_62), annual PIT status, e-Doręczenia address (`edoreczenia.ceidg`), refund account, active UPL-1 proxies, the tax office code used in JPK.

## Check the result
`<ledger_home>/<YYYY>/<MM>/reconciliation.json` and a short section in the month report: confirmed arrears with interest to today, overpayments, unmatched items with the action for each. Newly identified payees go on their counterparty cards.

## Pitfalls
- A bank scan over-estimates ZUS arrears (payments from other accounts or cards, ZUS allocation). ZUS credits a payment to the oldest debt first, so the eZUS saldo can show an overpayment where the scan suggests a debt.
- e-US «Rozliczenia → PIT» lists advances only as they are paid: the office cannot see unpaid self-assessed advances, so «no arrears» there is not proof. Compare the payments per period with the advances due from the books; the gap is a real arrear with interest.
- e-US «Raport podatnika» shows a former accountant's UPL-1 until it is revoked after handover.
- eZUS «Podstawa wymiaru składek MDG» shows the Mały ZUS Plus base and the previous-year income ZUS used: verify the social contribution against it.

## Files
- `references/lessons.md`: raw lessons, not read in normal work.
- `references/history.md`: text moved out of this file, not read in normal work.
