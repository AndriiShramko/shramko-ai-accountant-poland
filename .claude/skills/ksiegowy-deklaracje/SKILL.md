---
name: ksiegowy-deklaracje
description: "Подготовить JPK_V7M, VAT-UE и данные DRA к подписи владельца и список переводов. Вызывать при «подготовь JPK», «VAT-UE», «DRA», «złóż deklarację», после финального закрытия."
metadata:
  owner: andrii
  status: active
  version: "0.3.0"
  last_verified: "none"
  verify_result: "none"
  tested_models: "none"
---

# /ksiegowy-deklaracje: files ready to sign

The owner logs in once per site and confirms the signature when the portal asks; the agent prepares the files, submits them only when the task asked for filing (step 4), reads the status and records the UPO. It never types authorising data (NIP, birth date, previous-year income) and never stores it. A period counts as filed only with a UPO (status 200): XSD-valid is not accepted.

## When not to use
- Numbers not final: /ksiegowy-zamknij.
- A correction of a filed period: /ksiegowy-korekta.
- JPK_PKPIR, JPK_ST and PIT-36: /ksiegowy-rok.

## Steps
`KS="python ${CLAUDE_SKILL_DIR}/../ksiegowy/scripts/ks.py"`

1. **JPK_V7M(3)**
```bash
$KS counterparty_check period <YYYY-MM>   # VIES and white list, before the final close and presubmit
$KS jpk_v7m --input jpk_month.json --taxpayer <private taxpayer file> --out JPK_V7M_<YYYY-MM>.xml
$KS jpk_v7m --validate JPK_V7M_<YYYY-MM>.xml
$KS presubmit check --xml JPK_V7M_<YYYY-MM>.xml --period <YYYY-MM> [--previous <filed XML>] --out presubmit-<YYYY-MM>.json
$KS presubmit same --xml JPK_V7M_<YYYY-MM>.xml --report presubmit-<YYYY-MM>.json   # right before upload
```
   - `counterparty_check period` asks VIES for every VAT-UE line and the white list for every deducted Polish purchase, only what the evidence file does not hold yet, and appends the answers. `presubmit check` gives exit 4 when a VAT-UE line has no VIES record valid at the time of the sale or a deducted purchase has no `Czynny` record on its issue date (no `vat_status_override` with a reason); a VIES record made after the sale is a warning: check at the time of the sale next time.
   - `presubmit check` reads the file back against the close and the ledger. Exit 4 stops the filing: the close is not `mode: final` or has `rulebook.draft: true`; the close is stale (the register or the year state changed after it; with `--close` give `--register`, optionally `--state`); no KSeF pull of the period on record or a KSeF invoice missing from the register (with `--close` give `--ksef-pull` and `--register`), a P_ field differs from the close, another period, an empty file while the books have documents, or a first filing (CelZlozenia 1) when the period already has a UPO, which needs a correction instead. Exit 3 (a correction with no filing on record) is checked in e-Urząd Skarbowy first. With `--previous` the owner sees which fields change. `presubmit same` proves the uploaded file is the checked one.
   - The taxpayer file (name, birth date, e-mail, tax office code) is generated at run time from the secrets note into the ledger home and deleted after the build. The XML stays in `<ledger_home>/<YYYY>/<MM>/`, outside git, since it holds personal data.
   - `KodUrzedu`: the office from the taxpayer profile; after a change of address the competent office follows Ordynacja art. 18 and 18a, and the accountant confirms the period of the change.
   - Carry-over `P_39` = `P_62` from the UPO of the previous period, never from memory. `presubmit` gives exit 4 when `P_39` differs from the P_62 the ledger holds for the previous period (filed JPK_V7M, else its final close). Record each JPK_V7M with `--file <xml>` (or `--p62`) so the next month can be checked.
   - Legal deadline: `vat.declaration.due_day`, the 25th of the following month, shifted to the next working day. Internal target: two working days earlier, to leave time to fix a rejection. An error found after filing starts its own 14 days (/ksiegowy-korekta).
2. **VAT-UE(5)**, for every month with EU transactions; a month without them needs none (`vat.ue.only_months_with_transactions`). Run it every month all the same, after JPK_V7M and from the same final close: a sale to an EU firm booked under a wrong kind is named only here.
```bash
$KS vat_ue --period <YYYY-MM> --taxpayer <private taxpayer file> --jpk JPK_V7M_<YYYY-MM>.xml --out VAT-UE_<YYYY-MM>.xml &&
$KS vat_ue --validate VAT-UE_<YYYY-MM>.xml   # the schema, and the lines to compare with the preview
```
   - The form takes one line per customer and kind (part C WDT, D WNT, E services of art. 28b), in whole złoty. `vat_ue` in `close.json` is a list of documents: never type from it.
   - Exit 2 names what stops the file: a draft or stale close, a VAT ID, no EU lines, a UPO of the month that is already there (then VAT-UEK, /ksiegowy-korekta), an open question about a VAT-UE that was sent (step 4), or a difference from JPK_V7M by customer. Mend the register, close again; never edit the XML. A file of an earlier run is renamed to `….old-…`: never send it.
   - Every `CHECK` line, also after «no VAT-UE is due»: a total below zero or 0, a sale to an EU firm or goods bought from one that are outside VAT-UE, an EU buyer without a VAT number. Decide each document again with /ksiegowy-klasyfikuj, then show the owner what stays.
   - A month before February 2026 has an older JPK_V7M: leave `--jpk` out and compare by hand.
   - Due on the 25th. Filing late is a petty fiscal offence (`kks.vat_ue_late`).
3. **ZUS DRA data**: previous-month income, health base, contribution amounts from `zus_this_month`, scheme codes (for example Mały ZUS Plus), RWS month if used. The agent enters them in eZUS after the owner's login, one line for a self-employed person paying only for himself. The DRA is due with the payment (`sus.due_day`), and a missing one shows up in the filing gate of /ksiegowy.
4. **One login per site, then the agent submits what the task asked to file**: open the login page of the portal (e-Urząd Skarbowy for JPK_V7M and VAT-UE, eZUS for the DRA) in the owner's visible browser tab; the owner logs in, and confirms a Profil Zaufany signature with his SMS code when the portal asks. Everything else on that site the agent does itself when the task asked for filing: upload the validated XML or fill the form, submit, read the status. Older fallback: Klient JPK_WEB at e-mikrofirma.mf.gov.pl/jpk-client, where the owner picks the file and signs with Profil Zaufany. Then read the status and save the UPO with `$KS ledger file …`.
   **The VAT-UE file** goes to <https://klient-eformularz.mf.gov.pl/declaration-client/upload>, the page the Ministry names for an e-Deklaracja in XML. It is sent **once**:
   - Before the first sending of a month, look in e-Urząd Skarbowy whether the owner already filed it by hand; if so, save that UPO and send nothing.
   - Before the owner signs: `$KS ledger question --period <YYYY-MM> --topic "VAT-UE sent" --text "VAT-UE_<YYYY-MM>.xml, no UPO yet"`. While this question is open, and after any answer that does not begin with `rejected`, `vat_ue` makes no new file for the month: the ledger takes a filing only with its UPO, so nothing else there says that the form is out.
   - The agent adds the file, the owner signs, the page gives a reference number. Write it at once into `VAT-UE_<YYYY-MM>.reference.txt` beside the XML. No number on the page counts as sent: look for the form in e-Urząd Skarbowy first.
   - Read the status by that number. 200: save the UPO with `$KS ledger file … --form VAT-UE`, then `$KS ledger answer <id> --text "UPO saved"`. 301 to 303: wait and read again. An error of the 400s: `$KS ledger answer <id> --text "rejected, status <code>"`, mend the cause, make the file again. 411 is not a rejection to repeat: a document with this tax number is already there, so find it first.
   - Until the status says rejected, nothing is sent again and nothing is typed into e-Urząd Skarbowy, also in a new conversation that finds the question open.
   - Not tried with our file yet. When the page does not take the file, before any signature: type the lines of `--validate` into VAT-UE in e-Urząd Skarbowy and compare every line on «Podgląd»; the same question stays open until the UPO.
5. **Payments**: each transfer with the account from the secrets note (NRB checksum verified), form symbol, period (for example `26M09`) and amount. The owner pays.

## Check the result
`$KS jpk_v7m --validate` and, with EU lines, `$KS vat_ue --validate` pass, and after submission `$KS ledger status` shows the UPO for JPK_V7M and, with EU lines, for VAT-UE. The UPO check runs 2 days before the deadline.

## Pitfalls
- A close with `rulebook.draft: true` or `mode: draft` is a draft: no declaration is prepared from it, and `presubmit` refuses it (exit 4). Only `ledger close --final` writes `mode: final`; the standalone `close.py` is always a draft.
- The KEDU generator does not exist, so the DRA is entered by hand in eZUS.
- VAT-UEK, PIT-36, JPK_PKPIR and JPK_ST have no generator here. `vat_ue` does not know call-off stock and refuses the supply of a triangular transaction: such a month is filled in by hand.

## Files
- `docs/jpk-v7m.md` in the repository root: read for the input format, markers and treatment table; `docs/vat-ue.md` for the lines, the rounding and the refusals of VAT-UE.
- `references/lessons.md`: general lessons only, not read in normal work; what happened goes to the owner's private notes.
- `references/history.md`: text moved out of this file, not read in normal work.
