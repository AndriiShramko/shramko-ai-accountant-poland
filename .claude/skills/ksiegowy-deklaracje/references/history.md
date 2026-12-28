# Earlier text of SKILL.md, moved here word for word

Where it differs from SKILL.md, SKILL.md is right.

Дословно строки, которых нет в новом SKILL.md. При обычной работе не читать; часть строк заменена исправленным текстом по первоисточнику.

description: Prepare a Polish JDG's monthly filings — JPK_V7M(3) XML validated against the official XSD, VAT-UE lines, and the ZUS DRA data sheet — and guide the owner to sign and submit them himself (Klient JPK_WEB / e-Urząd Skarbowy, PUE ZUS). Use for «подготовь JPK», «JPK_V7M», «VAT-UE», «DRA», «deklaracja», «złóż JPK».
version: 0.2.0
# /ksiegowy-deklaracje — files ready to sign
## JPK_V7M(3)
`python -m shramko_ksiegowy.jpk_v7m --input jpk_month.json --taxpayer <private taxpayer file> --out JPK_V7M_<YYYY-MM>.xml`  
`python -m shramko_ksiegowy.jpk_v7m --validate JPK_V7M_<YYYY-MM>.xml`  
- The taxpayer file (name, birth date, e-mail, tax office code) is generated at run time from the secrets note into the ledger home and deleted after the build; the XML stays in `<ledger_home>/<YYYY>/<MM>/` (outside git — it contains personal data).
- `KodUrzedu`: the office from the taxpayer profile (it follows the registered address — check CEIDG after a move).
- Carry-over `P_39` = `P_62` from the previous period's UPO, never from memory.
- XSD-valid ≠ accepted: the period counts as filed only with a UPO (status 200).
- Legal deadline: the **25th** of the following month, moved to the next working day when it falls on a weekend or a public holiday (Ordynacja art. 12 §5). Internal target: the **23rd** (or two working days before the legal date), to leave time to fix a rejection. Calendar the legal date as «ПОСЛЕДНИЙ ДЕНЬ» (see /ksiegowy). The 14-day window for JPK corrections runs from a summons, not from filing; see /ksiegowy-korekta.
## VAT-UE
One line per EU customer of art. 28b services (part C) / WDT (A) / WNT (B): VAT-ID and PLN value (full złoty). VAT-UE is monthly and due with the JPK_V7M on the 25th in every month with EU lines; for a month without EU lines, confirm with the accountant before skipping. The agent prepares the exact lines; the owner signs and submits; the UPO is checked 2 days before the deadline (see /ksiegowy, filing gate).
## ZUS DRA data sheet
Previous month income, health base (income − social paid), contribution amounts, scheme codes (e.g. Mały ZUS Plus), RWS month if used. The owner enters it in PUE ZUS (one line for a self-employed person paying only for himself) — KEDU generator is phase 2.
## Owner step (one page)
Open the submission page (Klient JPK_WEB at e-mikrofirma.mf.gov.pl/jpk-client, or the e-Urząd Skarbowy form; PUE ZUS for DRA). The owner picks the file and signs with Profil Zaufany. **The agent never types authorising data** (NIP + birth date + previous-years income) and never stores it. After submission the agent reads the status and saves the UPO number in the month report. The DRA for each month is due on the 20th of the following month, together with the contribution payment; a missing DRA shows up in the filing gate.
## Payments
List each transfer: account (from the secrets note, NRB checksum verified), form symbol, period (e.g. `26M09`), amount. The owner pays.
