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

The owner logs in once per site and confirms the signature when the portal asks; the agent prepares the files, submits them only when the task asked for filing (step 4), reads the status and records the UPO. It never types authorising data and never reads, prints or copies the stored set (`auth_store`) or its revenue figure. One exception, set by the owner of the project, for JPK_V7M through `jpk_send` (`vat.jpk.auth_data_signature`): the taxpayer types the set in the program's window (identity once, the revenue of the return two years back each January); Windows DPAPI keeps it in their account only, outside every repository, the owner's notes and the ledger. The agent runs only the `jpk_send` commands `send`, `status`, `auth set` and `auth status`, never imports `auth_store` or `jpk_send` into its own code, never sets `SHRAMKO_AUTH_STORE`, never screenshots or operates the program's windows, and starts a PRODUCTION send only when the task asked for filing; the taxpayer sees the sums and presses «Wyślij». TEST only with invented data. A period counts as filed only with a UPO (status 200): XSD-valid is not accepted.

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
2. **VAT-UE**: one line per EU customer of art. 28b services (part E), WDT (part C), WNT (part D) of the VAT-UE(5) form: VAT-ID and PLN value in full złoty, from `vat_ue` in `close.json`. Due on the 25th for every month in which such a transaction arose; a month without them needs no VAT-UE (`vat.ue.only_months_with_transactions`). Filing late is a petty fiscal offence (`kks.vat_ue_late`).
3. **ZUS DRA data**: previous-month income, health base, contribution amounts from `zus_this_month`, scheme codes (for example Mały ZUS Plus), RWS month if used. The agent enters them in eZUS after the owner's login, one line for a self-employed person paying only for himself. The DRA is due with the payment (`sus.due_day`), and a missing one shows up in the filing gate of /ksiegowy.
4. **One login per site, then the agent submits what the task asked to file**: open the login page of the portal (e-Urząd Skarbowy for JPK_V7M and VAT-UE, eZUS for the DRA) in the owner's visible browser tab; the owner logs in, and confirms a Profil Zaufany signature with his SMS code when the portal asks. Everything else on that site the agent does itself when the task asked for filing: upload the validated XML or fill the form, submit, read the status. Older fallback: Klient JPK_WEB at e-mikrofirma.mf.gov.pl/jpk-client, where the owner picks the file and signs with Profil Zaufany. Then read the status and save the UPO with `$KS ledger file …`.
   - **JPK_V7M without e-US**: after any change of the sender, first `$KS jpk_send send <file> --auth-test <invented yaml>` (TEST gateway); then `$KS jpk_send send <file> --env prod --prod`. The window shows the NIP of the file, the period and the sums, and the bytes sent are the bytes shown. Exit 0: the UPO lies next to the file (`vat.jpk.upo_is_the_proof`), then `$KS ledger file …`. Exit 3: still processing, later `$KS jpk_send status <reference> --xml <file> --env prod`. Exit 4: refused (the gateway already holds the document, no data for the year, another NIP, not confirmed). Status 419: the stored data do not match the tax records, the taxpayer runs `auth set` again. A send stops until the revenue for the year of sending is typed (`vat.jpk.auth_data_income_year`); from 26 December `auth set` asks for the next year.
5. **Payments**: each transfer with the account from the secrets note (NRB checksum verified), form symbol, period (for example `26M09`) and amount. The owner pays.

## Check the result
`$KS jpk_v7m --validate` passes, and after submission `$KS ledger status` shows the UPO for JPK_V7M and, with EU lines, for VAT-UE. The UPO check runs 2 days before the deadline.

## Pitfalls
- A close with `rulebook.draft: true` or `mode: draft` is a draft: no declaration is prepared from it, and `presubmit` refuses it (exit 4). Only `ledger close --final` writes `mode: final`; the standalone `close.py` is always a draft.
- The KEDU generator does not exist, so the DRA is entered by hand in eZUS.
- VAT-UE, PIT-36, JPK_PKPIR and JPK_ST have no generator here; VAT-UE lines are entered in the e-Urząd Skarbowy form by the agent after the owner's login. `jpk_send` sends JPK_V7M only, not e-Deklaracje forms.

## Files
- `docs/jpk-v7m.md` in the repository root: read for the input format, markers and treatment table.
- `references/lessons.md`: general lessons only, not read in normal work; what happened goes to the owner's private notes.
- `references/history.md`: text moved out of this file, not read in normal work.
