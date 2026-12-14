# Privacy model

The repository must be publishable at any moment without exposing the taxpayer who uses it.

## Three zones
| Zone | Contains | Location | Rule |
|---|---|---|---|
| Public | code, generic skills, rulebook (laws, rates), synthetic examples and tests | this repository | no real amounts, counterparties, identifiers or calibration results — not even in comments or commit messages |
| Private | document register, KPiR, year state (advances paid, VAT carry-over), taxpayer profile, decisions, calibration against a human accountant, reviewer notes | `SHRAMKO_LEDGER_HOME` (local) and a mirror in the owner's notes vault | never copied into the repo; examples are rewritten as synthetic data |
| Secrets | KSeF token/certificate, bank PDF password, API keys | the owner's secrets store (e.g. an ignored, encrypted note) | read by pointer at runtime, never printed, logged or committed |

## Gates
1. `.githooks/pre-commit` → `scripts/privacy_scan.py` on staged files.
2. `.githooks/pre-push` → `scripts/privacy_scan.py --all` on every tracked file. CI (`.github/workflows/tests.yml`) → `scripts/privacy_scan.py --all --no-denylist`: a public runner never holds the private denylist, so CI checks identifiers, secrets and file types and says that the term check was skipped; the term check stays in the owner's pre-push hook.
3. The scanner validates checksums (PESEL, NIP, Polish IBAN, Luhn card numbers), detects common token formats and reads a **private denylist** (names, clients, addresses) from a file outside the repo: `SHRAMKO_PRIVACY_DENYLIST` or the pointer file `~/.shramko_privacy_denylist_path`. In a Markdown file only the ```` ```denylist ```` block is read.
4. Before going public: enable GitHub secret scanning + push protection and a gitleaks job in CI; review the full history (`git log -p`) once by hand.

## Known blind spot
The scanner cannot know that a plain number (e.g. a monthly income) is private. Calibration numbers therefore live only in the private zone; tests use invented values.
