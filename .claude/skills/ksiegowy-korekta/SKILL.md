---
name: ksiegowy-korekta
description: "Исправить ошибку в поданном периоде JDG: корректа JPK, PIT, DRA, проценты, czynny żal. Вызывать при «ошибка в поданном», «korekta», «доплатить с процентами», вызове из урзенда."
metadata:
  owner: andrii
  status: active
  version: "0.4.0"
  last_verified: "none"
  verify_result: "none"
  tested_models: "none"
---

# /ksiegowy-korekta: correcting a filed period

A reviewer remark, a late document, a reconciliation difference or a counterparty's correcting invoice touches a period that already has a UPO or a payment. An error found by the owner starts a 14-day clock on the day of discovery, so the first step is to record that date. The owner signs and sends. This is bookkeeping support: the choice of route in a real case belongs to the accountant.

## When not to use
- A period that was never filed, once this passed the gate (/ksiegowy Self-check, item 3): re-import the register, /ksiegowy-zamknij. A ledger with no UPO and no payment is not yet «not filed».
- The month of a new event (discount, return): it goes to the period of the correcting invoice, step 1.

## Steps
`KS="python ${CLAUDE_SKILL_DIR}/../ksiegowy/scripts/ks.py"`

**First, is it so?** A correction or a czynny żal is prepared only after its finding passed `$KS findings check` and an independent agent tried to refute it (/ksiegowy «Self-check before the owner», items 3 and 4). For «not filed» and «not paid» the order is: the papers and the mail of the previous accountant (for a payment the bank statement), the UPO, the portal once more, and only then the draft. A czynny żal for a return that was filed in time admits an offence that did not happen. The check does not stop the 14 days of step 3, so it is done on the day of discovery.

1. **Classify the cause** (a question row in the ledger): error or obvious mistake → correct the original period; later event (discount, return, renegotiation) → period of the correcting invoice (PIT art. 14 ust. 1m, VAT art. 29a). Corrections of costs: period of receipt of the correcting invoice (PIT art. 22 ust. 7c).
2. **Recompute** with the engine on the corrected register, never by hand. Show old and new per field.
3. **JPK_V7M correction**: `$KS jpk_v7m … --purpose 2` with the correction reason; the whole file again, records and declaration (VAT art. 99 ust. 11c). VAT art. 109 has two separate clocks:
   - ust. 3e (`vat.jpk.correction_14d`): within 14 days of the day the taxpayer finds errors or data inconsistent with the facts in the sent record, or of a change of that data, he must send a correction. No summons is needed.
   - ust. 3f–3g (`vat.jpk.summons_14d`): when the office finds errors that block verification it sends a summons; within 14 days of delivery the taxpayer sends a corrected record or explains that the record has no such errors.
   - ust. 3h (`vat.jpk.penalty_per_error`): no reply, a late reply, or explanations that do not show the absence of errors → the office may impose, by decision, 500 zł per error.
   - ust. 3i (`vat.jpk.penalty_not_with_kks`): ust. 3h does not apply to a natural person running a business who bears liability for the same act for a petty fiscal offence or a fiscal offence.
4. **Money**: difference and late interest, `$KS interest --amount … --deadline … --paid … --kind tax|zus`, up to the payment day.
   - Interest at 50 % (Ordynacja art. 56a §1, `ordynacja.reduced_interest_share`): a legally effective correction filed no later than 6 months after the deadline for the declaration, and the arrears paid within 7 days of filing it.
   - It is not available (§3, `ordynacja.reduced_interest_exclusions`) after delivery of a notice of intent to start a tax audit (where no notice is used, after the audit ends), after delivery of an authorisation for a customs-tax control, or when the correction results from czynności sprawdzające.
   - It never applies to ZUS (`sus.no_art_56a`).
   - A correction showing an overpayment above 10 000 zł goes with a written justification (`ordynacja.correction_overpayment_justification`).
   - Not enough money for the whole sum: the lawful ways, with their rules, are in /ksiegowy «A demand for payment».
5. **Correction as protection** (KKS art. 16a, `kks.correction_protection`): no penalty when a legally effective correction of the declaration or book was filed after the act (§1); if a public amount was short-paid, only when it is paid immediately, at the latest within the term set by the authority (§2); not when preparatory proceedings started, or the offence came to light in pending ones, before the correction (§3). For a JPK or tax error, correction plus immediate payment usually suffices. This is an interpretation: the accountant confirms in each case.
6. **Czynny żal** (KKS art. 16): a notification with the essential circumstances, in writing, orally to the record or through e-Urząd Skarbowy (§4, §4a); a short-paid amount is paid within the term set by the authority (§2). It is ineffective (§5, `kks.czynny_zal_ineffective`) once the authority holds clearly documented knowledge of the offence, or after it has started an official action (search, czynność sprawdzająca, control) aimed at revealing it, unless that action gave no grounds for proceedings. For a late VAT-UE, a petty fiscal offence (`kks.vat_ue_late`), it is the main protection, since no correction undoes lateness. False data in VAT-UE: `kks.vat_ue_false`, a fine of up to 240 daily rates. The agent prepares the text, only after the check at the head of these steps; the owner files it.
7. **ZUS**: corrected DRA for the month; the health base changes when income changes. Interest on contributions follows the Ordynacja without art. 56a and is not charged when it would not exceed 1 % of the minimum wage (`sus.interest_threshold`), a threshold separate from the tax one (`ordynacja.interest_threshold_tax`).
8. **Record**: what changed, why, the UPO of the correction, payments. A regression test that fails on the old logic: /ksiegowy-przeglad.

## Check the result
The ledger shows the new revision with a reason, the old and new fields are in the report, the discovery date and the 14-day date are recorded, and the UPO of the correction is filed with `ledger file`.

## Pitfalls
- A filed period's data is never overwritten: the ledger takes a revision with a reason.
- A correction goes out only with the owner's signature.
- The 14 days run from the taxpayer's own discovery as well as from a summons. Waiting for a summons misses the first clock.

## Files
- `rulebook/pl/law.yaml` in the repository root: quote and source of every rule above; `$KS rules show <rule_id>` prints one.
- `references/lessons.md`: general lessons only, not read in normal work; what happened goes to the owner's private notes.
- `references/history.md`: text moved out of this file, not read in normal work.
