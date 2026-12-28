# Earlier text of SKILL.md, moved here word for word

Where it differs from SKILL.md, SKILL.md is right.

Дословно строки, которых нет в новом SKILL.md. При обычной работе не читать; часть строк заменена исправленным текстом по первоисточнику.

description: Fix an error in an already filed period for a Polish JDG — corrected JPK_V7M (the 14-day clock runs from a summons, not from the filing), corrected PIT advance or ZUS DRA, interest on the difference, and when to use czynny żal (KKS art. 16) or the 50 % interest reduction (Ordynacja art. 56a). Use for «ошибка в поданном», «korekta JPK», «czynny żal», «доплатить с процентами», «correction».
version: 0.2.0
# /ksiegowy-korekta — correcting a filed period
## When
A reviewer remark, a late document, a reconciliation difference or a counterparty's correcting invoice touches a period that already has a UPO or a payment.
1. **Classify the cause** (decision record): error / obvious mistake → correct the original period; later event (discount, return, renegotiation) → period of the correcting invoice (art. 14 ust. 1m PIT, art. 29a VAT). Corrections of costs: period of receipt of the correcting invoice (art. 22 ust. 7c).
2. **Recompute** with the engine on the corrected register — never patch numbers by hand. Show old vs new per field.
3. **JPK_V7M correction**: `--purpose 2` with the correction reason; whole file again (records + declaration). Secondary sources (verify on ISAP before quoting): when a file has errors that block verification, the office sends a summons, and the taxpayer has 14 days from the summons to correct or explain; a penalty of about 500 zł per error may follow. The 14 days do not run from discovery. A correction made before any summons, and before the authority learns of the error, is the protected route (step 5).
4. **Money**: difference + late interest (`shramko_ksiegowy.interest.late_interest`, up to the payment day). Correction filed ≤ 6 months after the deadline and paid within 7 days → interest at 50 % (art. 56a), not after a notice of tax audit. Secondary sources (2017–2024); check the current text of art. 56a on ISAP before advising.
5. **Czynny żal** (KKS art. 16): only before the authority or the prosecutor holds documented information about the offence. For a late VAT-UE or JPK (a petty fiscal offence, art. 80a KKS per secondary sources) it is the main protection; the agent prepares the text and the owner files it. Check the current wording of arts. 16–16a KKS before quoting them.
6. **ZUS**: corrected DRA for the month; the health base changes when income changes.
7. Record: what changed, why, UPO of the correction, payments; add a regression test that fails on the old logic (`/ksiegowy-przeglad`).
## Never
Overwrite a filed period's data in the ledger (append a revision with a reason), or submit a correction without the owner's signature.
