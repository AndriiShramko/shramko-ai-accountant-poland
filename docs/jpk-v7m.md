# JPK_V7M(3) generator — monthly VAT file that validates against the official XSD

`shramko_ksiegowy.jpk_v7m` builds the **JPK_VAT with declaration (JPK_V7M, structure version 3)** that Polish VAT taxpayers file for settlement periods **from February 2026** (KSeF era), and validates it against the Ministry of Finance schema **offline**.

> Alpha. Not tax advice. A qualified human reviews every period before anything is filed. The generator produces and checks the *file*; signing and sending it (e-Urząd Skarbowy / authorisation data) is out of scope.

## Questions this answers
- How do I generate a JPK_V7M(3) XML for February 2026 and later in Python, with `Decimal` money?
- How do I validate a JPK_V7M(3) file against the official XSD without internet access?
- Which marker goes where: `NrKSeF`, `OFF`, `BFK`, `DI`, `IMP`? What do WNT and import of services take?
- Which `K_xx` fields do an art. 28b service sale (`K_11`/`K_12`), import of services (`K_27`/`K_28`, `K_29`/`K_30`) and WNT go to, and how does the input VAT appear in `K_42`/`K_43`?
- How do the control sums `PodatekNalezny` and `PodatekNaliczony` relate to the declaration `P_38` / `P_48`?

## Install and run
```bash
python -m pip install -r requirements.txt          # pyyaml, lxml, pytest
python -m shramko_ksiegowy.jpk_v7m --input month.json --taxpayer taxpayer.yaml --out JPK.xml
python -m shramko_ksiegowy.jpk_v7m --validate JPK.xml        # validate any JPK_V7M(3) file (also one from another program)
```
| Option | Meaning |
|---|---|
| `--input month.json` | the month: period, sales, purchases, optional declaration fields (format below) |
| `--taxpayer taxpayer.yaml` | **private** taxpayer data; keep this file outside the repository |
| `--out JPK.xml` | output; the file is checked against the XSD before the command succeeds |
| `--purpose 1\|2` | 1 = first filing (default), 2 = correction (needs `correction_reason` in `month.json`) |
| `--generated-at ISO` | fixed `DataWytworzeniaJPK` (default: now, UTC) — makes the output reproducible |
| `--validate FILE` | only validate an existing XML file |

Exit codes: `0` ok, `1` the file is invalid (`--validate`), `2` input error. After a successful build, `WARNING:` lines on stderr list business-rule mismatches that the XSD cannot express (see *Consistency checks*).

Python API: `build_jpk_v7m(period, taxpayer, sales, purchases, declaration_fields, purpose=1, ...) -> bytes`, `validate(xml) -> list[str]` (empty = valid), `consistency_issues(xml) -> list[str]`.

## `month.json`
Working example (synthetic): [`examples/jpk_v7m_month.example.json`](../examples/jpk_v7m_month.example.json). Money is a **string** (`"1000.00"`) — floats are rejected; JSON number literals are read as `Decimal`.

```json
{
  "period": "2026-10",
  "purpose": 1,
  "correction_reason": null,
  "carryover_from_previous": "150",
  "sales": [ { "number": "FS/2026/10/001", "vat_treatment": "domestic_23", "issue_date": "2026-10-05",
               "counterparty_name": "...", "counterparty_vat_id": "...", "ksef_number": "...",
               "net_pln": "1000.00", "vat_pln": "230.00" } ],
  "purchases": [ { "number": "INV-US-0001", "vat_treatment": "import_services_non_eu", "issue_date": "2026-10-08",
                   "counterparty_name": "...", "counterparty_country": "US", "net_pln": "2000.00", "vat_pln": "460.00" } ],
  "declaration_fields": { "P_19": 1000 }
}
```
`declaration_fields` is optional. When absent, the declaration is computed by the engine (`vat.declaration`, rounded to full złoty under Ordynacja art. 63) from `sales` + `purchases` and `carryover_from_previous` (→ `P_39`). Invoices marked `FP` are left out of it. `P_37` (total tax base) is added when missing, as the XSD defines it: the sum of `P_10, P_11, P_13, P_15, P_17, P_19, P_21, P_22, P_23, P_25, P_27, P_29, P_31`.

### Register entry (one document)
| Key | Meaning → JPK element |
|---|---|
| `number` (required) | document number → `DowodSprzedazy` / `DowodZakupu` |
| `vat_treatment` (required) | decides the `K_xx` fields — table below |
| `issue_date` (required) | `DataWystawienia` / `DataZakupu` |
| `sale_date` / `receipt_date` | `DataSprzedazy` / `DataWplywu`; written only when different from `issue_date` (MF brochure) |
| `counterparty_name` | `NazwaKontrahenta` / `NazwaDostawcy` (`brak` if empty) |
| `counterparty_vat_id`, `counterparty_country` | `NrKontrahenta` / `NrDostawcy` without the country prefix, plus `KodKrajuNadaniaTIN`. `DE123456789` is split automatically; `GR` becomes `EL` (as the XSD requires); no number → `brak` |
| `net_pln`, `vat_pln` | amounts in PLN (already converted at the correct NBP rate) |
| `deductible` | purchases: `false` → the document is not recorded (same rule as the engine) |
| `ksef_number` | → `NrKSeF` (pattern-checked by the XSD; its checksum is *not* verified) |
| `ksef_marker` | `OFF` / `BFK` / `DI` for a document without a KSeF number |
| `document_kind` | reverse-charge entries only: `invoice` (default), `internal`, `customs` — see *Markers* |
| `doc_type` | sales: `RO`, `WEW`, `FP` → `TypDokumentu`; purchases: `MK`, `VAT_RR`, `WEW` → `DokumentZakupu` |
| `gtu`, `procedures` | sales: `["GTU_12", 13]` → `GTU_xx`; `["TP", "WSTO_EE", ...]` → procedure markers. Not allowed on reverse-charge rows |
| `import_of_goods` | purchases: `true` → `IMP` (set automatically for `import_goods_33a`) |

A domestic document must carry **either** `ksef_number` **or** `ksef_marker`; the generator never guesses.

### `vat_treatment` → fields (`rulebook/pl/jpk_v7m_fields.yaml`)
`K_nn` in the records are the declaration fields `P_nn` with the prefix renamed.

| List | Treatment | Records | Declaration |
|---|---|---|---|
| `sales` | `domestic_23` / `domestic_8` / `domestic_5` | `K_19,K_20` / `K_17,K_18` / `K_15,K_16` | `P_19,P_20` / `P_17,P_18` / `P_15,P_16` |
| | `domestic_0`, `exempt` | `K_13`, `K_10` | `P_13`, `P_10` |
| | `services_eu_28b` (art. 28b, EU business) | `K_11` and `K_12` | `P_11`, `P_12` |
| | `services_outside_pl` (non-EU) | `K_11` | `P_11` |
| | `wdt`, `export_goods` | `K_21`, `K_22` | `P_21`, `P_22` |
| `purchases` | `fixed_assets`, `other` | `K_40,K_41`, `K_42,K_43` | `P_40,P_41`, `P_42,P_43` |
| | `wnt` | sales row `K_23,K_24` + purchase row `K_42,K_43` | `P_23,P_24` + `P_42,P_43` |
| | `import_goods_33a` | sales row `K_25,K_26` + purchase row `K_42,K_43`, `IMP` | `P_25,P_26` + `P_42,P_43` |
| | `import_services_non_eu` | sales row `K_27,K_28` + purchase row `K_42,K_43` | `P_27,P_28` + `P_42,P_43` |
| | `import_services_eu_28b` | sales row `K_29,K_30` + purchase row `K_42,K_43` | `P_29,P_30` + `P_42,P_43` |

A reverse-charge purchase is entered **once**, in `purchases`: it produces the output-VAT row in `SprzedazWiersz` and, when `deductible`, the input-VAT row in `ZakupWiersz`.

## Markers (`NrKSeF`, `OFF`, `BFK`, `DI`, `IMP`)
Source: Ministry of Finance, *JPK_VAT z deklaracją – stosowanie w części ewidencyjnej znaczników … zestawienie przypadków* ([PDF](https://ksef.podatki.gov.pl/media/vumdgkoe/jpk_vat-z-deklaracja-stosowanie-znacznikow.pdf), April 2026) and the MF brochure *JPK_VAT z deklaracją od 1 lutego 2026* (podatki.gov.pl).

| Situation | Marker |
|---|---|
| invoice has a KSeF number on the filing day | `NrKSeF` |
| invoice issued in KSeF failure mode, no number yet | `OFF` |
| electronic or paper invoice issued outside KSeF (consumer invoice, invoice from before the KSeF duty, …) | `BFK` |
| document other than an invoice (internal document, cash-register report, offline24 invoice without a number yet) | `DI` |
| **WNT / import of services documented by the foreign invoice** — sales row and purchase row | `BFK` |
| WNT / import of services with **no** invoice from the counterparty (internal document) | `DI` + `WEW` in `TypDokumentu` / `DokumentZakupu` |
| import of goods under art. 33a, customs document | `DI`; the purchase row also `IMP` |

Defaults live in the rulebook (`markers:`), so a rule change is a data change. Each entry can override them with `document_kind` / `ksef_marker`.
**Note:** an early reading of the guidance (and some commentary) put foreign invoices under `DI`; the MF table above says `BFK` for a foreign invoice and `DI` only for a non-invoice basis.

## What is generated
`Naglowek` (`KodFormularza` JPK_VAT, `kodSystemowy="JPK_V7M (3)"`, `WariantFormularza` 3, `CelZlozenia`, `KodUrzedu`, `Rok`, `Miesiac`, `NazwaSystemu` "Shramko AI Accountant"), `Podmiot1` (natural person: `NIP`, `ImiePierwsze`, `Nazwisko`, `DataUrodzenia`, `Email`, `Telefon`; or `full_name` for a company), `Deklaracja` (VAT-7 (23), `PozycjeSzczegolowe`, `Pouczenia` = 1), `Ewidencja` (`SprzedazWiersz`…`SprzedazCtrl`, `ZakupWiersz`…`ZakupCtrl`).
Element names and their order are **read from the XSD at run time**; `tests/test_jpk_v7m.py` checks that every field in the rulebook exists in the schema and that the control-sum formulas equal the XSD documentation.

Taxpayer file (private; synthetic example: [`examples/taxpayer.example.yaml`](../examples/taxpayer.example.yaml)): `nip` (checksum verified), `first_name`, `last_name`, `birth_date`, `email`, `phone` (optional), `tax_office_code` (4 digits, checked against the schema's list).

## Validation and consistency
* `validate()` uses `lxml` with the official XSD. The schema imports three crd.gov.pl schemas by URL; `rulebook/pl/schemas/JPK_V7M_3/catalog.json` maps exactly those URLs to the local copies, the parser forbids network access, and the `.xsd` files are stored byte-for-byte.
* `consistency_issues()` checks what the XSD cannot: row counts and control sums; each `P_nn` equals the sum of the `K_nn` rows rounded to full złoty; `P_37`, `P_38`, `P_48` equal the sums given in the XSD documentation.
* The tests include a **negative control**: seven deliberately broken documents (missing element, wrong order, year before the schema, malformed KSeF number, three decimals, two markers, unknown element) must fail.

## Not supported yet
Margin scheme (`SprzedazVAT_Marza`, `ZakupVAT_Marza`), bad-debt relief (`KorektaPodstawyOpodt`, `P_68`/`P_69`), `K_33`–`K_36`/`K_360` and `K_44`–`K_47` rows, `RO` collective receipts, VAT-UE (a separate file), group VAT, refund choices `P_54`–`P_61` (they can be passed in `declaration_fields`). Periods before February 2026 use the previous structure (JPK_V7M(2)).

## Privacy
All values come from the caller's private files. The repository holds only synthetic examples; the invented NIP `1234563218` is allowlisted in the privacy gate on purpose. Generated `*.xml` files are git-ignored.
