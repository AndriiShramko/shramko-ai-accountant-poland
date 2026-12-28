# Earlier text of SKILL.md, moved here word for word

Where it differs from SKILL.md, SKILL.md is right.

Дословно строки, которых нет в новом SKILL.md. При обычной работе не читать; часть строк заменена исправленным текстом по первоисточнику.

description: Collect all accounting documents of a month for a Polish JDG — invoices and receipts from Gmail and Drive, KSeF invoices (read-only token), bank statements e-mailed as encrypted PDFs, NBP rates — into one register with sources, deduplicated. Use for «собери документы за месяц», «zbierz faktury», «collect invoices», step 1 of the monthly close.
version: 0.1.0
# /ksiegowy-zbierz — collect documents (adapters, not prose)
Output: `<ledger_home>/<YYYY>/<MM>/register.collect.json` — one record per document: `id, kind, counterparty, country, tax_id, number, issue_date, sale_date, currency, net, vat_rate, vat, gross, ksef, source, notes`. Amounts as strings in the document currency. Nothing is classified here (that is `/ksiegowy-klasyfikuj`).
## Adapters (run ≤3 in parallel; each is idempotent and re-runnable)
| Bank statements | Gmail search from the bank (`zestawienie operacji`, card statements) → `get_message` RAW (big result lands in a file) → `python scripts/collect/bank_statement_pdf.py RAW.json --out <ledger>/<YYYY>/<MM>/bank --secrets-md <secrets_note> --match "<statement_password_match>"` | password never printed; accounts and cards may have different statement days |
| KSeF | own thin client with a token having only `InvoiceRead` (token value only in the secrets note); incremental download by `acquisitionDate`; check Latarnia KSeF for outages | never give the token to third-party MCP servers |
| Gmail | queries per vendor and `faktura OR invoice OR rachunek OR receipt OR Rechnung has:attachment after:<1st> before:<+1 month>`; platform payouts (Stripe, PayPal, stock sites) | late invoices dated next month that concern this month: record the ISSUE date |
| Drive | the owner's monthly folder (profile says which); read every file | sales invoices PDFs |
| NBP | `shramko_ksiegowy.nbp.rate_for(code, event_day)` | cached; last working day before |
## Rules
- Dedup: proforma vs invoice, receipt vs invoice, PayPal receipt vs supplier invoice, KSeF XML vs PDF — keep the legal document, link the others as `duplicate_of`.
- Field extraction from text-layer PDFs: Sonnet with a JSON schema; Haiku only after a golden set shows ≥99 % on money fields. A script validates every record: NIP checksum, net + VAT = gross, dates, currency code. A failed record goes to the review queue, never guessed.
- Private items found on business cards are recorded as `private` — the owner's decision is in the profile.
- Payment found but no document → list "payment without document" with the action (download from portal X).
## Done
Register written, counts per source, list of missing documents, list of doubtful private/business items, files of the month under `<ledger_home>/<YYYY>/<MM>/`. Update the hub status.
