---
name: ksiegowy-korekta
description: Fix an error in an already filed period for a Polish JDG — corrected JPK_V7M within 14 days of finding the error or of a summons (VAT art. 109 ust. 3e, 3g), corrected PIT advance or ZUS DRA, interest on the difference, and when to use the correction route (KKS art. 16a), czynny żal (art. 16) or the 50 % interest reduction (Ordynacja art. 56a). Use for «ошибка в поданном», «korekta JPK», «czynny żal», «доплатить с процентами», «correction».
version: 0.2.0
---

# /ksiegowy-korekta — correcting a filed period

## When
A reviewer remark, a late document, a reconciliation difference or a counterparty's correcting invoice touches a period that already has a UPO or a payment.

## Steps
1. **Classify the cause** (decision record): error / obvious mistake → correct the original period; later event (discount, return, renegotiation) → period of the correcting invoice (art. 14 ust. 1m PIT, art. 29a VAT). Corrections of costs: period of receipt of the correcting invoice (art. 22 ust. 7c).
2. **Recompute** with the engine on the corrected register — never patch numbers by hand. Show old vs new per field.
3. **JPK_V7M correction**: `--purpose 2` with the correction reason; whole file again (records + declaration, VAT art. 99 ust. 11c). VAT art. 109 has two separate 14-day clocks:
   - ust. 3e: within 14 days of the day the taxpayer finds errors or data inconsistent with the facts in the sent record, or of a change of that data, he must send a correction. No summons is needed: the clock starts at his own discovery, so the decision record holds the discovery date.
   - ust. 3f–3g: when the office finds errors that block verification, it sends a summons; within 14 days of delivery the taxpayer sends a corrected record or explains that the record has no such errors.
   - ust. 3h: no reply, a late reply, or explanations that do not show the absence of errors → the office may impose, by decision, 500 zł per error.
   - ust. 3i: ust. 3h does not apply to a natural person running a business who bears liability for the same act for a petty fiscal offence or a fiscal offence.
4. **Money**: difference + late interest (`shramko_ksiegowy.interest.late_interest`, up to the payment day). Interest at 50 % (Ordynacja art. 56a §1): a legally effective correction filed no later than 6 months after the deadline for the declaration, and the arrears paid within 7 days of filing it. It is not available (§3) after delivery of a notice of intent to start a tax audit (where no notice is used, after the audit ends), after delivery of an authorisation for a customs-tax control, or when the correction results from czynności sprawdzające. It never applies to ZUS: SUS art. 23 ust. 1 excludes art. 56a. A correction showing an overpayment above 10 000 zł goes with a written justification (Ordynacja art. 81 §2b, in force from 01.10.2026).
5. **Correction as protection** (KKS art. 16a): no penalty when a legally effective correction of the declaration or book was filed after the act (§1); if a public amount was short-paid, only when it is paid immediately, at the latest within the term set by the authority (§2); not when preparatory proceedings started, or the offence came to light in pending ones, before the correction (§3). For a JPK or tax error, correction plus immediate payment usually suffices (interpretation: the accountant confirms in each case).
6. **Czynny żal** (KKS art. 16): a notification with the essential circumstances, in writing, orally to the record or through e-Urząd Skarbowy (§4, §4a); a short-paid amount is paid within the term set by the authority (§2). It is ineffective (§5) once the authority holds clearly documented knowledge of the offence, or after it has started an official action (search, czynność sprawdzająca, control) aimed at revealing it, unless that action gave no grounds for proceedings. For a late VAT-UE, a petty fiscal offence (art. 80a §2), it is the main protection, since no correction undoes lateness. False data in VAT-UE: art. 80a §1, a fine of up to 240 daily rates. The agent prepares the text, the owner files it.
7. **ZUS**: corrected DRA for the month; the health base changes when income changes. Interest on contributions follows the Ordynacja without art. 56a (SUS art. 23 ust. 1) and is not charged when it would not exceed 1 % of the minimum wage (ust. 1a). This threshold is separate from the tax one (Ordynacja art. 54 §1 pkt 5).
8. Record: what changed, why, UPO of the correction, payments; add a regression test that fails on the old logic (`/ksiegowy-przeglad`).

## Never
Overwrite a filed period's data in the ledger (append a revision with a reason), or submit a correction without the owner's signature.
