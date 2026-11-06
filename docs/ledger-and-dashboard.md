# Ledger and dashboard — the owner's own books, kept locally

**Shramko AI Accountant** keeps the books of a Polish JDG in a local SQLite ledger and shows them on a private page served from your own machine. There is no internet server and no cloud account.

## Where the books live
`SHRAMKO_LEDGER_HOME` (environment), else `ledger_home` in the private config `~/.shramko_ksiegowy.yaml`, else `~/ShramkoLedger`. The database is `<home>/ledger.sqlite`. The ledger **refuses to run inside a git worktree**, and the dashboard and export refuse to write there too, so a `git add .` can never pick up the books.

## Guarantees enforced by the database
| Rule | How |
|---|---|
| Append-only | `BEFORE UPDATE` / `BEFORE DELETE` triggers on every book table raise `ledger is append-only`. A changed document is a **new revision with a reason**; a payment is marked paid by a new row that supersedes the old one; an answer supersedes its question. |
| Period lock | After `archive` the triggers refuse any new document, revision, state, question, close, filing or status for that period. Payments stay possible (money moves after filing). |
| Money | Amounts are Decimal **text**. The register is read with `parse_float=Decimal`, so `1357.91` stays exactly `"1357.91"`; `payments.amount` has no column affinity, so a REAL is refused instead of being converted. |
| One writer | A lock file next to the database (OS byte-range lock, released when the process dies). Readers, the dashboard among them, open the file read-only. Journal mode WAL. |
| Verified rules | `close --final` is refused while a rule the period reads is not `verified` (`rulebook.close_rules`, December reads the next year's health rules). A draft says so in its output. |
| Filed = UPO | `file` needs the UPO number; a period becomes `filed` only when every required form (JPK_V7M, plus VAT-UE when there are EU lines) has one. `archive` needs `filed` and no open question. |

Tables: `documents`, `revisions`, `states` (year state per period), `decisions` (open questions and answers), `counterparties`, `closes` (stored engine results), `filings` (UPO), `payments`, `periods` (status events: collected → classified → closed → filed → archived).

## Commands
```bash
L="python -m shramko_ksiegowy.ledger"
$L import-register register.json --period 2026-09 --state state.yaml   # close.py register format
$L import-register register.json --period 2026-09 --reason "corrected invoice"   # changes need a reason
$L close --period 2026-09 [--final]
$L question --period 2026-09 --topic VAT --text "carry-over P_62?" --due 2026-10-23
$L answer 3 --text "0 zł, UPO of August checked"
$L payment --period 2026-03 --kind pit --label "PIT 03 arrears" --amount 401 --due 2026-10-21 --account tax
$L paid 5 --on 2026-10-21
$L file --period 2026-09 --form JPK_V7M --submitted-on 2026-10-22 --upo <number> --file JPK.xml
$L archive --period 2026-09
$L revenue --year 2026                                  # revenue of the year against the Mały ZUS Plus limit, read-only
$L export-jsonl --out ~/ShramkoLedger/export          # every period; --period to choose
$L import-jsonl ~/ShramkoLedger/export                 # into an empty ledger: restore test
```

## Canonical export
One `YYYY-MM.jsonl` per period, one row per line, keys sorted, each line `{"prev", "row", "sha256", "table"}` where `sha256 = SHA-256(canonical({"prev", "row", "table"}))` and `prev` is the hash of the previous line (the first line uses 64 zeros). `MANIFEST.json` records for each file the line count, the head of the chain and the file hash. Import checks the manifest, then the chain, then restores the rows with their original ids; rows shared by several periods (counterparties, global questions) must be identical. The export is deterministic, so two exports of the same ledger are byte-identical. Tests: `import(export(db)) == db`, and editing one amount is caught even when the attacker also fixes the file hash in the manifest.

## Dashboard
```bash
python -m shramko_ksiegowy.dashboard --out ~/ShramkoLedger/dashboard [--serve --port 8765] [--lang ru|en]
```
One page: **deadlines this month**, **how much, where, by when**, **status of each period**, **open questions**. Obligations recorded with `payment` win; otherwise the PIT advance, the ZUS of the month and the VAT come from the latest close (a stale close is recomputed on the fly and marked as such). PIT follows the year state: with the social-ZUS deduction when `social_deduction` is set, and the page always shows both values of the fork.

Account numbers are read from the owner's secrets note through the private config:
```yaml
secrets_note: /path/to/secrets.md
accounts:            # key -> text of the first cell of the table row that holds the number
  tax: Mikrorachunek podatkowy
  zus: ZUS (NRS
language: ru
```
Only `•••• 1234` (the last 4 digits) ever reaches the page. `--serve` binds to **127.0.0.1 only** (there is no option for another address) and rebuilds the page on every reload. The page sets `Content-Security-Policy: default-src 'none'` and has no scripts, so it loads nothing from the internet.

## Later
A stdio MCP server over the same ledger (read and `propose_*` only, writes go to a reviewed queue), a second independent recomputation from the JSONL export, Beancount export. Remote access, if ever, over Tailscale/WireGuard, never a public server.
