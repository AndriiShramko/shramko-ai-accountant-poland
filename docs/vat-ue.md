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
The first form reads the close, the register, the filed forms and the open questions from the [ledger](ledger-and-dashboard.md). The second works without it; `--filings` then gives the forms already sent, a JSON list with `form`, `submitted_on` and `upo`. The taxpayer file is the one of [JPK_V7M](jpk-v7m.md); e-mail and phone are not written, the form has no place for them. Exit codes: `0` written or valid, `1` not valid (`--validate`), `2` refused, with the reason.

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
Exit code `2` and the reason:
- the close is a draft, rests on rules that are not verified, or is older than the register (from the ledger also: than the year state);
- a document of VAT-UE has a VAT ID that is not well formed or belongs to another country than the firm. The body of a number has 8 to 12 characters, in Romania 2 to 10 digits, for public bodies of Northern Ireland `GD` or `HA` and 3 digits;
- a service to Northern Ireland (`XI`): the code is for goods only;
- the supply of a triangular transaction (`TT_D`): the engine has no treatment for it; or `procedures` that is a text and not a list;
- the month has no EU lines: no VAT-UE is due, there is no empty one. EU documents outside the form are named here too;
- VAT-UE of the month was sent. With a UPO, a mistake is corrected with VAT-UEK. Without one yet, the status comes first, and only a rejected form is made again. The ledger takes a filing only with its UPO, so a form that waits for it is kept there as an open question whose topic begins with `VAT-UE`; a list of `--filings` may hold it without `upo`. An answer to that question frees the month only when it begins with `rejected`; after any other answer the form still counts as sent, and the output says what to do. A question about no form that went out is dropped (`ledger answer <id> --drop --text "…"`);
- the documents do not agree with `P_12`, `P_21`, `P_23` of the close or, with `--jpk`, with the rows of the JPK_V7M file, customer by customer, to the grosz. `--jpk` reads JPK_V7M(3), so months from February 2026.

After a refusal a VAT-UE of the same month that an earlier run left under the name of `--out` is renamed to `<name>.old-<first 8 characters of its SHA-256>`. It keeps its name when the month was sent, whatever the refusal was about, and when nobody could look whether it was: the ledger was not read, or `--close` came without `--filings`. The file of another month keeps its name too. The output names the file in every case.

## What is only a CHECK
The file is made, the command prints a line that begins with `CHECK`, and a person decides:
- a sale to a firm of another EU country that the register holds outside VAT-UE: no `vat_treatment`, `not_vat`, `no_deduction`, `exempt`, `domestic_…`, `export_goods` or `services_outside_pl`. The firm is known by the prefix of its number or by its country;
- a purchase from such a firm that is neither `wnt` nor an import of services, because it may be a WNT nobody recognised; accommodation and catering are left out;
- a document of such a firm with `pit: exclude` and no kind;
- documents from another EU country without a VAT number, all in one line; a sale marked `WSTO_EE` is left out;
- documents outside VAT-UE whose country is not a code of two letters (`Germany`, `DEU`) and whose number does not say it either, all in one line;
- a line below zero or 0;
- no `--jpk`, so nothing was compared with JPK_V7M;
- `--close` without `--filings`, so nobody looked whether the month was sent.

A service bought from an EU firm (`import_services_eu_28b`, `import_services_non_eu`) is never in VAT-UE and gets no line. Goods booked as such a service are not found.

## Hand it in
The page [e-Deklaracje, informacje podstawowe](https://podatki.gov.pl/e-deklaracje-zloz-deklaracje-podatkowa-online/informacje-podstawowe) of the Ministry of Finance answers «Jak wysłać eDeklaracje w formie .xml» with its own upload page: <https://klient-eformularz.mf.gov.pl/declaration-client/upload>. The first page says that VAT-UE and VAT-UEK need no qualified signature (status 418), and that the system gives every document a reference number, by which its status is read:

| Status | What the page says | What follows |
|---|---|---|
| 200 | accepted | save the UPO, the proof of filing |
| 301, 302, 303 | in processing | wait and read the status again |
| 4xx | an error, e.g. 401 against the schema, 403 the signature, 414 the tax data | mend it and send again |
| 411 | «w systemie jest już złożony dokument z takim identyfikatorem podatkowym» | one is already there: find it, do not repeat |

**Send it once.** Write the reference number down at once, beside the file. Until the status says the form was rejected, do not send it again and do not type it into e-Urząd Skarbowy.

Both pages were read on 31.12.2026. The upload page does not list its forms, and nobody has sent a file of this generator yet. When it does not take the file, the lines are typed into VAT-UE in e-Urząd Skarbowy from the output of `--validate`: country, number without the prefix, amount; compare every line with «Podgląd» before signing. The page of e-Deklaracje does not name Klient JPK_WEB, the client for JPK files, for this form.

## Not supported
Part F (call-off stock), the supply of a triangular transaction, and the correction VAT-UEK(5) ([its schema](http://crd.gov.pl/wzor/2021/01/26/10316/schemat.xsd)): it lists each wrong line as it was and as it should be.

## Sources
- Form and explanations: [Dz.U. 2022 poz. 332](https://api.sejm.gov.pl/eli/acts/DU/2022/332/text.pdf), the consolidated text of Dz.U. 2020 poz. 1138.
- Schema VAT-UE(5), version 2-0E: <http://crd.gov.pl/wzor/2021/01/12/10293/schemat.xsd>, kept byte for byte with the five files it imports in `rulebook/pl/schemas/VAT_UE_5/`.
- Formats of VAT numbers: VIES, [questions and answers](https://ec.europa.eu/taxation_customs/vies/#/faq), Q11, read on 31.12.2026.
- From 1.07.2028 call-off stock leaves the list (Dz.U. 2026 poz. 1509): expect a new form and a new schema.
