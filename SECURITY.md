# Security policy

Shramko AI Accountant handles a taxpayer's books, identifiers and secrets on the taxpayer's own machine. A flaw here can leak tax data or produce a wrong filing, so please report it privately.

## How to report
1. Open the repository on GitHub → **Security** tab → **Report a vulnerability** (GitHub private vulnerability reporting). Only the maintainer sees the report.
2. If that button is not available, write to the maintainer through the contact e-mail in [README.md](README.md) with the subject `SECURITY` and ask for a private channel first. Send no exploit details in the first message.

**Never post real tax data** anywhere: not in a report, an issue, a pull request, a discussion or a log excerpt. No real NIP, PESEL, account number, amount, name, address, invoice, token or password. Reproduce with invented data; the tests show how (`tests/test_privacy_scan.py` builds identifier-shaped values at runtime).

Please give: what you found, the file and function, a minimal reproduction on invented data, and the impact. The maintainer aims to answer within 7 days. A fix is released before the details are published, and you are credited unless you ask not to be.

## In scope
- **Leak of taxpayer data**: anything that lets books, documents, identifiers, the private config or the ledger reach the repository, a log, a page served beyond `127.0.0.1`, the internet or a language model in full.
- **Secrets handling**: a KSeF token, bank PDF password, API key or account number printed, logged, written to disk in clear or sent anywhere other than its own service.
- **Privacy gate bypass**: a PESEL, NIP, IBAN, card number or token format that `scripts/privacy_scan.py` misses, or a way to commit past the hooks without `--no-verify`.
- **XML generation**: JPK_V7M output that passes the XSD check but carries wrong or injected content, XML injection from register fields, unsafe XML parsing (external entities).
- **Rule gate bypass**: a final close, or a number reported as final, while a rule it uses is not `verified`; a way to change a rule without its source quote; a ledger change that escapes the append-only triggers or the period lock.
- **Supply chain**: the CI workflow, the git hooks and the dependencies in `requirements.txt`.

## Out of scope
- A wrong tax interpretation with no security impact: open a **Rule change** issue with the primary-source quote instead.
- Problems on a machine already controlled by an attacker, and social engineering of the maintainer.

## Supported versions
Only the latest `main` gets fixes while the project is in alpha.
