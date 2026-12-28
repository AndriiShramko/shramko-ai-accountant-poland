---
name: ksiegowy-faktura
description: "Issue a sales invoice of the JDG through KSeF without the owner: number, buyer check (VIES), FA(3) build and XSD, send, UPO, KSeF number, PDF with KOD I for the buyer, KSeF certificate renewal. Use for «выставь фактуру», «wystaw fakturę», «invoice the client», «KSeF send», «сертификат KSeF»."
metadata:
  owner: andrii
  status: active
  version: "0.1.1"
  last_verified: "none"
  verify_result: "none"
  tested_models: "none"
---

# /ksiegowy-faktura: a sales invoice through KSeF

From 2027 every sales invoice of the JDG goes through KSeF. The owner takes a KSeF certificate of type «Uwierzytelnienie w systemie KSeF» once for this purpose; with it the engine logs in (XAdES), sends the FA(3), keeps the UPOs and renews the certificate itself before it expires. The owner is not needed for an ordinary invoice.

`KS="python ${CLAUDE_SKILL_DIR}/../ksiegowy/scripts/ks.py"` runs the engine from any folder (modules `fa3` and `ksef_send`).

Always:
- Amounts come from `fa3 build`. The agent writes the spec (what was sold, to whom, quantity, net unit price, rate), never a total, a VAT amount or the XML by hand.
- An issued invoice file is never edited or rebuilt. A mistake after the KSeF number exists is a correction invoice (/ksiegowy-korekta), not a second send; `send` refuses a file that has a `.ksef.json` record with a number.
- TEST (`api-test.ksef.mf.gov.pl`) until the owner's certificate is in the config. PROD only with `--env prod --prod`; nothing else in the family calls PROD.
- The key password, tokens and the certificate subject (it carries a PESEL or NIP) are never printed, pasted or written to a note; the password is read by the engine from the secrets note row «KSeF key password».
- The PDF goes to the buyer by e-mail as a draft until the owner says «отправь» or «send», unless the profile records a standing instruction for that buyer.

## When not to use
- Purchase invoices, the monthly KSeF pull: /ksiegowy-zbierz.
- What a sale is for PIT and VAT (rate, place of supply, art. 9a platforms, P_18 outside the EU): /ksiegowy-klasyfikuj decides first, this skill issues.
- A correction of an issued invoice (FA KOR): /ksiegowy-korekta (not built by `fa3` yet).
- JPK and VAT-UE from the issued invoices: /ksiegowy-deklaracje.

## Steps

### 1. Is an invoice due, and when
- The tax point and the date of supply come from the documents (order, delivery, platform report). The invoice for a service to a business is issued by the 15th of the month after the month of supply (art. 106i ust. 1); the sale date `sale_date` (P_6) is the day of supply or completion, the issue date `issue_date` (P_1) is the day of sending.
- Electronic services sold through a platform that takes the buyer's payment (art. 9a of Reg. 282/2011): the buyer of the owner is the platform, not the end customer. Read the rule in /ksiegowy-klasyfikuj; the invoice goes to the platform (EU business, VAT ID checked in VIES), base = the payout. A platform that self-bills (its own invoice in the owner's name) gets no invoice from us.
- Until 31.12.2026 an invoice may still be issued outside KSeF (art. 145m relief); from 01.01.2027 KSeF only, except the offline modes below.

### 2. Number
`$KS fa3 next-number --date <issue date>` gives `<prefix>{n}/{MM}/{YYYY}` with the prefix of the own sales in the register (or `invoice_prefix` of the private config): one above the highest own sale (`pit: revenue`) numbered in that month in the register (the month before and after are read too). A number used outside the register (an invoice not yet imported) must be added to the register first, or the number repeats.

It stops when the register shows no series or several of them. Then ask the owner which series his invoices have, write the answer into the config, and never choose it or copy the example of AGENT_SETUP: a second series would begin. A note that no own invoice has the prefix of the config is a question too: a new series, or a slip in the config?

### 3. Buyer
| Buyer | Spec `buyer` | What the invoice gets |
|---|---|---|
| Polish business | `kind: pl`, `nip` | P_12 = rate; P_13_1/P_14_1 (23 %), P_13_2/P_14_2 (8 %), P_13_3/P_14_3 (5 %); PLN only |
| EU business (art. 28b) | `kind: eu`, `vat_id` (prefix optional) | KodUE + NrVatUE without prefix, np II, P_13_9, P_18 = 1 «odwrotne obciążenie» |
| outside the EU | `kind: non_eu`, `country`, `tax_id` or none (BrakID), `reverse_charge: true/false` | KodKraju + NrID or BrakID = 1, np I, P_13_8, P_18 as decided |

`JST` and `GV` are 2 for every buyer. `reverse_charge` outside the EU has no default: the decision comes from /ksiegowy-klasyfikuj and goes into the decision journal.
- EU buyer: `send` asks VIES itself on the day of the send and keeps the answer (`<stem>.vies.json`; on PROD also in `checks/counterparty-checks-<period>.json` of the month of the sale date, the evidence `presubmit` reads). An invalid number stops the send: ask the buyer for the right VAT ID, never send without it. VIES down: the send waits and is retried, the invoice date may stay.
- Polish buyer: `$KS counterparty_check whitelist <NIP> --date <issue date>` before the first invoice to a new buyer; `Zwolniony` or no subject → a question to the owner (he may not be a VAT payer; the invoice is still valid, the note is for the books).
- A gross above 15 000 zł to a Polish business: `fa3` refuses until split payment (art. 106e ust. 1 pkt 18a) is decided.

### 4. Build and validate
Spec (YAML or JSON) next to the month's documents in the ledger home, e.g. `<ledger_home>/<YYYY>/<MM>/sales/TEST-5-03-2030.yaml`:
```yaml
number: TEST/5/03/2030
issue_date: 2030-03-20
sale_date: 2030-03-15
currency: EUR
buyer: {kind: eu, vat_id: DE123456789, name: Example GmbH, address: {line1: Beispielweg 1, line2: 10000 Musterstadt, country: DE}}
lines:
  - {description: consulting, unit: szt., quantity: 1, unit_price: 100.00}
notes: [Payment by bank transfer within 14 days]
```
The seller block comes from the private config: NIP `own_vat_id`, name **ksef.seller_name**, address from the secrets-note row named by **ksef.seller_address_row** (the CEIDG address of the firm). `$KS fa3 build <spec> --out <same name>.xml` computes the amounts, validates against the MF XSD (**ksef.xsd_dir**) and refuses to overwrite. Exit 4 = the spec is wrong (message says which field); exit 2 = config or XSD missing (`python scripts/fetch_fa3_xsd.py --out <folder>`).

### 5. Send
- TEST: `$KS ksef_send send <xml>` (synthetic seller from `ksef.test_*`; a synthetic EU buyer needs `--skip-vies`, TEST only).
- PROD, once the owner's certificate is in the config: first `$KS ksef_send ping --env prod --prod` once (login and an empty session: proves the certificate has rights in the firm's NIP context; KSeF answers the empty session with 440 «Sesja anulowana», which is expected), then `$KS ksef_send send <xml> --env prod --prod`.
- Output: the KSeF number, the KOD I URL, `<stem>.upo.xml` (UPO of the invoice), `<stem>.session-upo-0.xml`, `<stem>.ksef.json` (record; it also blocks a second send). The engine downloads the invoice back by its KSeF number and compares SHA-256; a mismatch is exit 4 with the downloaded copy kept: stop and report, the KSeF number stays valid.
- Exit 4 «rejected»: the reason is in `.ksef.json` (`invoice_status`); fix the spec, build a new file under the same number (the rejected one never got a KSeF number), send again.
- Exit 2: network, config, certificate. «no certificate is valid now» or «expired»: see step 8.

### 6. PDF to the buyer
`$KS ksef_send pdf <xml> --ksef-number <N>` writes `<stem>.pdf`: bilingual invoice, KOD I QR with the KSeF number under it (art. 106gb ust. 4–5: an invoice given outside KSeF carries the code). The e-mail with the PDF (and the XML on request) is a draft until the owner says «отправь».

### 7. Register
The sale goes into the register of the month of the tax point with `number`, `issue_date`, `sale_date`, amounts as `fa3` printed them, `ksef_number` and `pit: revenue`, `vat_treatment` per /ksiegowy-klasyfikuj; then `$KS ledger import-register <register.json> --period <YYYY-MM> --reason "invoice <number> issued in KSeF"`. The monthly KSeF pull (/ksiegowy-zbierz) later finds it by `ksef_number`.

### 8. Certificate upkeep
- `$KS ksef_send cert status --env prod --prod` lists the local pairs (validity, days left, no subject) and the KSeF list. `--local` skips the login.
- `$KS ksef_send cert renew --env prod --prod`: within 30 days of expiry it enrolls a successor from a certificate session, `validFrom` = one day before the old expiry (the two overlap, so no moment is without a valid certificate), key made locally under the same password, written as `<name>.from-YYYY-MM-DD.crt/.key` next to the old pair (never overwritten). Every command then uses a pair that is valid now; the config does not change.
- Run `cert status` at least monthly; `renewal_due: true` → `cert renew` the same day.
- Expired without a successor, key or password lost: only the owner can take a new certificate in Aplikacja Podatnika (Certyfikaty → Wnioskuj o certyfikat). Suspected key leak: the owner revokes it there (or `POST /certificates/{serial}/revoke`).

## Offline modes (described, not implemented)
Source: CIRFMF `tryby-offline.md`, VAT act. Not built: an invoice in these modes is a decision for the owner and his accountant.
- **offline24** (art. 106nda): the taxpayer's choice; the invoice is issued with KOD I and KOD II (KOD II signed with a KSeF certificate of type `Offline`) and sent to KSeF by the next working day (`offlineMode: true`).
- **KSeF unavailable, announced in BIP** (art. 106nh): same marking, sent by the next working day after the end of the unavailability.
- **awaria** (art. 106nf): an announced failure; sent within 7 working days after its end.
- **awaria całkowita**: invoices in any form, not sent to KSeF afterwards.

## Config keys (`~/.shramko_ksiegowy.yaml`)
| Key | What |
|---|---|
| **ksef.cert**, **ksef.key** | PROD pair from Aplikacja Podatnika, outside the repository |
| `secrets_note` row «KSeF key password» | the key password in backticks |
| `own_vat_id` | the seller NIP (PROD context) |
| **ksef.seller_name**, **ksef.seller_address_row** | seller name; label of the secrets-note row with the firm's address |
| **ksef.xsd_dir** | FA(3) XSD (fetched with pinned SHA-256) |
| **ksef.test_cert**, **ksef.test_key**, **ksef.test_nip**, **ksef.test_secrets_note** | synthetic TEST seller (`scripts/ksef_test_seller.py`) |

Lessons: `references/lessons.md` (general ones only, not read in ordinary work; what happened goes to the owner's private notes).
