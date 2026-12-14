# CLAUDE.md — Shramko AI Accountant (keep this file short: it loads every session)

Generic public repository (github.com/AndriiShramko/shramko-ai-accountant-poland). The taxpayer's data never enters it: not in code, tests, docs, issues or commit messages. Rules for any coding agent: `AGENTS.md`.

## Hard rules
1. **Numbers come from code.** PIT, ZUS, VAT, interest, rates, dates and XML are computed by `shramko_ksiegowy` (Decimal). A model never computes or retypes an amount in a report.
2. **Private stays private.** Real amounts, counterparties, documents, calibration and the taxpayer profile live outside this repo: paths in `~/.shramko_ksiegowy.yaml` (profile, secrets note, ledger home `~/ShramkoLedger`, vault mirror). Tests and examples use invented data only.
3. **Secrets only in the owner's secrets note**, read by pointer, never printed or logged (KSeF token, bank PDF password, authorising data).
4. **The owner logs in and pays; the agent files.** Portal work is queued and the owner is called once per site: he logs in himself (password, Profil Zaufany or bank login, SMS code), then the agent does the rest on that site (reads balances, uploads, submits on the owner's word in the task, saves the UPO). Exception (owner's decision 2026-12-14): `ksef_send` logs in to KSeF with the owner's KSeF certificate to send sales invoices, download invoices and renew the certificate (`AGENTS.md` rule 7). The agent never types passwords, codes or authorising data and never moves money; e-mails are drafts until the owner says «отправь»/«send».
5. **Record the owner's words verbatim** in the project brief note in the vault; decisions into the taxpayer profile journal.
6. **Done = verified.** A period is filed only with a UPO; a number is final only when the rulebook entries it uses are `verified` (the ledger refuses a final close otherwise). A rule changes only with a quote from the primary text: `docs/rulebook-policy.md`.
7. **Before every commit/push** the privacy gate runs (`.githooks`, `git config core.hooksPath .githooks`); never bypass it. Never `--force`. Use `git -C <repo>` for commands.
8. **Tokens:** scripts first; Sonnet by default; Opus for law interpretation and planning; Haiku only for closed labels with validators, never as a judge; ≤3 agents in parallel; no verification fan-out.

## Map
`shramko_ksiegowy/` engine (+ `ledger.py` the books: SQLite outside git, append-only; `dashboard.py` the owner's page on 127.0.0.1) · `rulebook/pl/` rules as data (+ schemas, watch sources) · `.claude/skills/ksiegowy*` skill family (canon; `~/.claude/skills/ksiegowy*` are junctions to it) · `scripts/` collect adapters, watcher, privacy gate · `docs/` · `tests/` (`pytest -q`).
