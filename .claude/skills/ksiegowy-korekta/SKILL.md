---
name: ksiegowy-korekta
description: Fix an error in an already filed period for a Polish JDG — corrected JPK_V7M within 14 days, corrected PIT advance or ZUS DRA, interest on the difference, and when to use czynny żal (KKS art. 16) or the 50 % interest reduction (Ordynacja art. 56a). Use for «ошибка в поданном», «korekta JPK», «czynny żal», «доплатить с процентами», «correction».
version: 0.1.0
---

# /ksiegowy-korekta — correcting a filed period

## When
A reviewer remark, a late document, a reconciliation difference or a counterparty's correcting invoice touches a period that already has a UPO or a payment.

## Steps
1. **Classify the cause** (decision record): error / obvious mistake → correct the original period; later event (discount, return, renegotiation) → period of the correcting invoice (art. 14 ust. 1m PIT, art. 29a VAT). Corrections of costs: period of receipt of the correcting invoice (art. 22 ust. 7c).
2. **Recompute** with the engine on the corrected register — never patch numbers by hand. Show old vs new per field.
3. **JPK_V7M correction**: `--purpose 2` with the correction reason; whole file again (records + declaration). Within **14 days** of discovering the error (art. 109 ust. 3e) — the 500 zł penalty after a summons does not apply when KKS liability exists, but do not rely on it.
4. **Money**: difference + late interest (`shramko_ksiegowy.interest.late_interest`, up to the payment day). Correction filed ≤ 6 months after the deadline and paid within 7 days → interest at 50 % (art. 56a), not after a notice of tax audit.
5. **Czynny żal** (KKS art. 16) only for a fiscal offence the authority does not know about yet; prepare the text, the owner files it. Correction + immediate payment (art. 16a) usually suffices.
6. **ZUS**: corrected DRA for the month; the health base changes when income changes.
7. Record: what changed, why, UPO of the correction, payments; add a regression test that fails on the old logic (`/ksiegowy-przeglad`).

## Never
Overwrite a filed period's data in the ledger (append a revision with a reason), or submit a correction without the owner's signature.
