# Shramko AI Accountant (AI Księgowy) — open-source AI bookkeeping for a Polish sole proprietorship (JDG)

**Claude Code skills + a deterministic tax engine that keep the books of a Polish one-person business (jednoosobowa działalność gospodarcza):** KPiR, monthly PIT advances on the progressive scale, ZUS social and health contributions, VAT with JPK_V7M and VAT-UE, KSeF e-invoices, NBP exchange rates and statutory deadlines. The rules live in a versioned, sourced *rulebook*, so the system can stay up to date when Polish law changes.

> **Status: alpha, under active development.** The engine is tested on synthetic data and calibrated privately against a professional accountant's results. It is **not** tax advice. During the first months every period is reviewed by a qualified human (doradca podatkowy / biuro rachunkowe) before anything is filed.

## Questions this answers
- How can an AI agent keep the books (KPiR) of a Polish JDG and calculate the PIT advance, ZUS and VAT every month?
- How do I compute the monthly PIT advance on *skala podatkowa* (12% / 32%, kwota zmniejszająca 3600 zł) from cumulative income?
- How is the ZUS health contribution (*składka zdrowotna*) on the progressive scale calculated in 2026, and what is the minimum?
- Which JPK_V7M fields do services to EU businesses (art. 28b), import of services, WNT and domestic 23% sales go to?
- Which NBP exchange rate do I use for an invoice in EUR (art. 11a PIT, art. 31a VAT)?
- How do I generate a JPK_V7M(3) XML (from February 2026, with KSeF markers `NrKSeF` / `BFK` / `DI`) that validates against the official XSD? See [`docs/jpk-v7m.md`](docs/jpk-v7m.md).
- How do I move a Polish tax deadline that falls on a weekend or public holiday?
- How can Claude skills stay up to date with Polish tax law instead of going stale?
- How do I publish AI accounting tools without leaking my own tax data to GitHub?
- How can I keep the books of a Polish JDG in a local, append-only SQLite ledger with a tamper-evident export, instead of a cloud accounting service?
- Is there a private, local dashboard that shows which Polish taxes (PIT, ZUS, VAT) to pay, to which account and by which day?

## What is inside
| Part | What it does |
|---|---|
| `rulebook/pl/<year>.yaml` | Rates and thresholds as data, each with `effective_from`, legal source and verification status. `interest_rates.yaml` holds the interest history, `law.yaml` the deadlines and penalties with a quote from the primary text, `watch_items.yaml` the bills that are not law yet. |
| `shramko_ksiegowy/` | Deterministic engine (Python, `Decimal` money): Ordynacja art. 63 rounding, deadline calendar with Polish public holidays, NBP rates, PIT skala advances, ZUS, VAT declaration aggregation. Arithmetic is never left to a language model. |
| `shramko_ksiegowy/jpk_v7m.py` | JPK_V7M(3) XML generator (`python -m shramko_ksiegowy.jpk_v7m`) with offline validation against the official Ministry of Finance XSD (stored in `rulebook/pl/schemas/`), record markers and consistency checks. See [`docs/jpk-v7m.md`](docs/jpk-v7m.md). |
| `shramko_ksiegowy/close.py` | Monthly close: classified register + year state → income, PIT advance (with/without the social-ZUS deduction), next month's health contribution, VAT fields and the JPK input (`python -m shramko_ksiegowy.close`). |
| `shramko_ksiegowy/ksef_pull.py` | KSeF pull of a month: the FA XML exported from the KSeF app become a manifest, compared with the register. Without a pull, or with a KSeF invoice missing from the register, the close is a draft, the final close is refused and `presubmit` blocks the JPK_V7M. |
| `shramko_ksiegowy/thresholds.py` | Yearly revenue counter against the Mały ZUS Plus limit, with an early warning. |
| `shramko_ksiegowy/ledger.py` | The books as a **local SQLite ledger**: one writer, WAL, append-only (database triggers forbid UPDATE/DELETE; a change is a new revision with a reason), period lock after `archive`, money as Decimal text, UPOs and payments recorded; refuses to live inside a git worktree. Canonical JSONL export per month with a SHA-256 chain and MANIFEST, restore tested as `import(export(db)) == db` (`python -m shramko_ksiegowy.ledger`). See [`docs/ledger-and-dashboard.md`](docs/ledger-and-dashboard.md). |
| `shramko_ksiegowy/dashboard.py` | The owner's own accounting page: deadlines of the month, *how much, where, by when* (accounts masked to the last 4 digits), status of each period (collected, classified, closed, filed with UPO, archived), open questions. Static HTML, served on 127.0.0.1 only, nothing loaded from the internet (`python -m shramko_ksiegowy.dashboard --out DIR --serve`). |
| `.claude/skills/ksiegowy*` | Ten small Claude Code skills, one per stage of the month: `/ksiegowy` (router and "what to pay, where, by when"), `-zbierz` (collect), `-klasyfikuj` (classify), `-uzgodnij` (reconcile with bank and official balances), `-zamknij` (close), `-deklaracje` (JPK_V7M, VAT-UE, ZUS DRA sheet), `-korekta` (corrections), `-przeglad` (human-review loop: every remark becomes a rule fix and a regression test), `-przepisy` (law watcher triage), `-rok` (thresholds and annual decisions). |
| `.claude/skills/ksiegowy/scripts/ks.py` | Runs any engine module from any folder, so the skills work outside the repository. |
| `shramko_ksiegowy/status_note.py` | The owner's status note in his notes vault, generated from the ledger and the month notes. |
| `scripts/tick/` | Zero-token daily gate: a Telegram message 5 and 3 days before a deadline. See [`docs/ksiegowy-tick.md`](docs/ksiegowy-tick.md). |
| `scripts/watch/` | Zero-token change detector for official sources (ELI Dziennik Ustaw/Monitor Polski, ZUS, podatki.gov.pl, KSeF, JPK structures) — runs daily from the OS scheduler and feeds `/ksiegowy-przepisy`. |
| `scripts/collect/` | Collect adapters, e.g. bank statements e-mailed as password-protected PDFs (password read from a private note, never printed). |
| `scripts/privacy_scan.py` | Privacy gate for commits and pushes: PESEL, NIP and IBAN (checksum-validated), card numbers, API tokens, plus a private denylist that never enters the repo. |

## Privacy model
Three zones: **public** (this repo: code, generic skills, rulebook, synthetic examples), **private** (your books, documents, taxpayer profile and calibration — outside the repo, mirrored to your own notes vault) and **secrets** (KSeF token, bank PDF password, API keys — in your secrets store, read by pointer, never printed). See [`docs/privacy-model.md`](docs/privacy-model.md).

## For people and AI agents
- [`AGENT_SETUP.md`](AGENT_SETUP.md): install, private config `~/.shramko_ksiegowy.yaml`, privacy hook, tests, update, uninstall.
- [`AGENTS.md`](AGENTS.md): hard rules for any coding agent working in this repository.
- [`llms.txt`](llms.txt): a map of the project for language models.
- [`docs/warnings.md`](docs/warnings.md): what this tool is not, and what stays your responsibility. Read before you rely on it.
- [`SECURITY.md`](SECURITY.md): report a vulnerability or a data leak privately.
- [`CONTRIBUTING.md`](CONTRIBUTING.md): DCO sign-off, sourced rule changes, a ready prompt for your AI coding agent.

## Quick start (engine)
```bash
python -m pip install -r requirements.txt   # pyyaml, lxml, pytest
python -m pytest -q
git config core.hooksPath .githooks   # enable the privacy gate
```

## Author & working together

<img src="docs/assets/andrii-shramko.webp" alt="Andrii Shramko" width="120" height="120" align="left">

**Andrii Shramko** — filmmaker, drone and 360°/volumetric capture specialist and builder of AI-agent tools, running a Polish JDG myself. I started this because I wanted my own AI accountant: agents that keep the books, explain every number and get checked by a human until they are trustworthy.

**Open to interesting people and ready to help teams build ambitious projects** — accounting firms, KSeF/ERP vendors, tax advisers who want AI agents, partnerships, licensing or funding. Get in touch:

- 📅 Book a call: <https://calendar.app.google/Ff729HqGk4RpzPNDA>
- 💼 LinkedIn: <https://www.linkedin.com/in/andrii-shramko/>
- ✉️ Email: zmei116@gmail.com
- 🐙 GitHub: <https://github.com/AndriiShramko>

<br clear="left">

## License
Code: MIT. Skills, rulebook commentary and documentation: CC BY 4.0. © 2026 Andrii Shramko — please keep the attribution. See `LICENSE`, `LICENSE-docs` and `NOTICE`.
