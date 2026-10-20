# CLAUDE.md — Shramko AI Accountant (keep this file short: it loads every session)

Public, generic repository. The taxpayer's data never enters it.

## Hard rules
1. **Numbers come from code.** PIT, ZUS, VAT, interest, rates, dates and XML are computed by `shramko_ksiegowy` (Decimal). A model never computes or retypes an amount in a report.
2. **Private stays private.** Real amounts, counterparties, documents, calibration and the taxpayer profile live outside this repo: paths in `~/.shramko_ksiegowy.yaml` (profile, secrets note, ledger home `~/ShramkoLedger`, vault mirror). Tests and examples use invented data only.
3. **Secrets only in the owner's secrets note**, read by pointer, never printed or logged (KSeF token, bank PDF password, authorising data).
4. **The owner pays, signs and sends.** The agent prepares files, opens the page and explains in 2–3 lines; e-mails are drafts until the owner says «отправь»/«send»; the agent never types passwords or authorising data.
5. **Record the owner's words verbatim** in the project brief note in the vault; decisions into the taxpayer profile journal.
6. **Done = verified.** A period is filed only with a UPO; a number is final only when the second recomputation agrees and the rulebook entries it uses are `verified`.
7. **Before every commit/push** the privacy gate runs (`.githooks`, `git config core.hooksPath .githooks`); never bypass it. Never `--force`. Use `git -C <repo>` for commands.
8. **Tokens:** scripts first; Sonnet by default; Opus for law interpretation and planning; Haiku only for closed labels with validators, never as a judge; ≤3 agents in parallel; no verification fan-out.

## Map
`shramko_ksiegowy/` engine (+ `ledger.py` the books: SQLite outside git, append-only; `dashboard.py` the owner's page on 127.0.0.1) · `rulebook/pl/` rules as data (+ schemas, watch sources) · `.claude/skills/ksiegowy*` skill family (canon; copy to `~/.claude/skills/`) · `scripts/` collect adapters, watcher, privacy gate · `docs/` · `tests/` (`pytest -q`).
