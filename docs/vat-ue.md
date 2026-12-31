# VAT-UE(5) generator — the monthly EU list as an XML that validates against the official XSD

`shramko_ksiegowy.vat_ue` turns the documents of a final close into the lines of the form **VAT-UE** and writes them as an XML, checked **offline** against the schema of the Ministry of Finance. It signs and sends nothing.

> Alpha. Not tax advice. A qualified human reviews every period before anything is filed.

## Questions this answers
- Why does VAT-UE take one line per customer and not one per invoice, and how are the amounts rounded?
- Which part takes what: C, D, E, and which field of JPK_V7M has to agree with it?
- How do I hand in a VAT-UE that I have as an XML file?

## Run
```bash
python -m shramko_ksiegowy.vat_ue --period 2026-09 --taxpayer taxpayer.yaml --jpk JPK_V7M_2026-09.xml --out VAT-UE_2026-09.xml
python -m shramko_ksiegowy.vat_ue --close close.json --register register.json --taxpayer taxpayer.yaml --out VAT-UE_2026-09.xml
python -m shramko_ksiegowy.vat_ue --validate VAT-UE_2026-09.xml        # checks any VAT-UE(5) file and shows its lines
```
The first form reads the close and the filed forms from the [ledger](ledger-and-dashboard.md), the second works without it. The taxpayer file is the one of [JPK_V7M](jpk-v7m.md); e-mail and phone are not written, the form has no place for them. Exit codes: `0` written or valid, `1` not valid (`--validate`), `2` refused, with the reason.

## One line per customer and kind
| Part | What | `vat_treatment` | Same sum in JPK_V7M |
|---|---|---|---|
| C | goods supplied (WDT) | `wdt` | `K_21` |
| D | goods acquired (WNT) | `wnt` | `K_23` |
| E | services sold, art. 28b | `services_eu_28b` | `K_12` |

The VAT act wants the total value «w odniesieniu do poszczególnych kontrahentów» (art. 100 ust. 8 pkt 4), and the XSD refuses a second line with the same country and number in one part. In parts C and D the mark of a triangular transaction makes a line of its own.

`vat_ue` in `close.json` stays a list of documents. Invented month:

| In the close | On the form |
|---|---|
| E, customer 1: `100.25` and `200.25` | E, customer 1: `301` |
| D, supplier 2: `300.00` and `0.49` | D, supplier 2: `300` |

**Rounding.** The documents are summed first, the total is rounded once, from 50 gr up. The column says «w zł» and the XSD takes only an integer. *How* to round is not written for this form: Ordynacja podatkowa art. 63 §1 names tax bases, taxes and interest, not an information, so its rule is used here by practice. The rounded lines may add up to a złoty more or less than `P_12`, `P_21` or `P_23`; that is not a mistake.

**Corrections.** A correcting document counts in the month whose register holds it. A line may then be below zero or 0; the schema takes both, and the command prints a `CHECK` line, because an error of an earlier month belongs in VAT-UEK for that month.

## When no file is made
- the close is a draft, rests on rules that are not verified, or is older than the register;
- a document has no kind of transaction, or a VAT ID that is not well formed or belongs to another country than the firm;
- a service to Northern Ireland (`XI`): the code is for goods only;
- the supply of a triangular transaction (`TT_D`): the engine has no treatment for it;
- the month has no EU lines: no VAT-UE is due, there is no empty one;
- the ledger already has a UPO of VAT-UE for the month: a mistake is corrected with VAT-UEK;
- the documents do not agree with `P_12`, `P_21`, `P_23` of the close or, with `--jpk`, with the rows of the JPK_V7M file, customer by customer, to the grosz. `--jpk` reads JPK_V7M(3), so months from February 2026.

## Hand it in
The page [e-Deklaracje, informacje podstawowe](https://podatki.gov.pl/e-deklaracje-zloz-deklaracje-podatkowa-online/informacje-podstawowe) of the Ministry of Finance answers «Jak wysłać eDeklaracje w formie .xml» with its own upload page: <https://klient-eformularz.mf.gov.pl/declaration-client/upload>. The taxpayer signs there: Profil Zaufany, a qualified signature or tax data. The reference number (32 characters) is shown once: write it down, it gives the status and the UPO.

Read on 31.12.2026; the page does not list its forms, and nobody has sent a file of this generator yet. When it does not take the file, the lines are typed into VAT-UE in e-Urząd Skarbowy from the output of `--validate`: country, number without the prefix, amount; compare every line with «Podgląd» before signing. The page of e-Deklaracje does not name Klient JPK_WEB, the client for JPK files, for this form.

## Not supported
Part F (call-off stock), the supply of a triangular transaction, and the correction VAT-UEK(5) ([its schema](http://crd.gov.pl/wzor/2021/01/26/10316/schemat.xsd)): it lists each wrong line as it was and as it should be.

## Sources
- Form and explanations: [Dz.U. 2022 poz. 332](https://api.sejm.gov.pl/eli/acts/DU/2022/332/text.pdf), the consolidated text of Dz.U. 2020 poz. 1138.
- Schema VAT-UE(5), version 2-0E: <http://crd.gov.pl/wzor/2021/01/12/10293/schemat.xsd>, kept byte for byte with the five files it imports in `rulebook/pl/schemas/VAT_UE_5/`.
- From 1.07.2028 call-off stock leaves the list (Dz.U. 2026 poz. 1509): expect a new form and a new schema.
