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
- How can an AI agent issue a KSeF FA(3) sales invoice and keep the UPO?
- How do I move a Polish tax deadline that falls on a weekend or public holiday?
- How can Claude skills stay up to date with Polish tax law instead of going stale?
- How do I publish AI accounting tools without leaking my own tax data to GitHub?
- How can I keep the books of a Polish JDG in a local, append-only SQLite ledger with a tamper-evident export, instead of a cloud accounting service?
- Is there a private, local dashboard that shows which Polish taxes (PIT, ZUS, VAT) to pay, to which account and by which day?

## Use it from your own AI agent
You do not need to run anything from this repository. Connect the knowledge to the AI you already talk to (Claude, ChatGPT, Codex, Cursor and others) and ask in your language: "until when do I send JPK_V7M?", "do I have to use KSeF?". Your agent gets the rules of a JDG in Polish, English, Spanish, Ukrainian and Russian, each with its official source, the words of the act and the day of the check, the calendar of deadlines, and a guide it follows step by step. It does not ask for your NIP, PESEL or bank account, and it does not sign, file or pay.

| | Live connection | Copy from git |
|---|---|---|
| How | open <https://skills.flyreelstudio.eu>, choose your program, one step | the commands below |
| E-mail | needed, you sign in with it | not needed |
| Fresh | always the current rules | as of the day you installed it; you update it yourself |
| What your agent can do | search the rules, take the dates of a month, prepare a correction for you to send | follow the guide and read the rules from the files on GitHub |

```bash
# Claude Code
claude plugin marketplace add AndriiShramko/shramko-ai-accountant-poland
claude plugin install jdg-accounting@shramko-accountant

# Codex
codex plugin marketplace add AndriiShramko/shramko-ai-accountant-poland
codex plugin add jdg-accounting@shramko-accountant

# other agents (needs Node.js 22.20 or newer)
npx skills add AndriiShramko/shramko-ai-accountant-poland --skill jdg-accounting
```

Everything the live connection serves lies open here: the guide in [`skills/jdg-accounting/`](skills/jdg-accounting/SKILL.md), the names of the rules in five languages and the answers in [`kb/`](kb/), the rules in [`rulebook/pl/`](rulebook/pl/). Found a wrong or missing rule? You can correct it [without git](CONTRIBUTING.md#you-know-the-rules-but-do-not-use-git).

## What is inside
| Part | What it does |
|---|---|
| `rulebook/pl/<year>.yaml` | Rates and thresholds as data, each with `effective_from`, legal source and verification status. `interest_rates.yaml` holds the interest history, `law.yaml` the deadlines and penalties with a quote from the primary text, `watch_items.yaml` the bills that are not law yet. |
| `shramko_ksiegowy/` | Deterministic engine (Python, `Decimal` money): Ordynacja art. 63 rounding, deadline calendar with Polish public holidays, NBP rates, PIT skala advances, ZUS, VAT declaration aggregation. Arithmetic is never left to a language model. |
| `shramko_ksiegowy/jpk_v7m.py` | JPK_V7M(3) XML generator (`python -m shramko_ksiegowy.jpk_v7m`) with offline validation against the official Ministry of Finance XSD (stored in `rulebook/pl/schemas/`), record markers and consistency checks. See [`docs/jpk-v7m.md`](docs/jpk-v7m.md). |
| `shramko_ksiegowy/close.py` | Monthly close: classified register + year state → income, PIT advance (with/without the social-ZUS deduction), next month's health contribution, VAT fields and the JPK input (`python -m shramko_ksiegowy.close`). |
| `shramko_ksiegowy/ksef_pull.py` | KSeF pull of a month: the FA XML exported from the KSeF app become a manifest, compared with the register. Without a pull, or with a KSeF invoice missing from the register, the close is a draft, the final close is refused and `presubmit` blocks the JPK_V7M. |
| `shramko_ksiegowy/fa3.py`, `ksef_send.py` | Sales invoices through KSeF: an FA(3) XML built from a short spec and checked against the official XSD, sent with the taxpayer's own KSeF certificate, both UPOs kept, the invoice downloaded back and compared by SHA-256. |
| `shramko_ksiegowy/jpk_send.py`, `auth_store.py` | JPK_V7M sent to the Ministry of Finance gateway without e-US: the file is zipped and encrypted as the JPK interface specification says, signed with the taxpayer's authorising data (a natural person: NIP or PESEL, name, birth date, the revenue from the return of two years before), and the UPO is saved and compared with the file. The taxpayer types those data once in the program's window; Windows keeps them encrypted for their account (DPAPI), the program never prints them, and before every production send it shows the sums and waits for «Wyślij». The test gateway runs first. |
| `shramko_ksiegowy/counterparty_check.py` | Counterparty status with the evidence kept in the books: VIES for EU buyers, the Ministry of Finance white list for sellers whose VAT is deducted. |
| `shramko_ksiegowy/reconcile.py`, `presubmit.py`, `findings.py` | The gates: bank lines matched to documents with every amount counted once, the JPK_V7M file read back and compared with the close and the ledger before it is signed, and a check of every finding before the owner sees it. |
| `shramko_ksiegowy/crosscheck.py` | A PIT advance and a ZUS total that somebody else worked out: which way of counting gives them (social contributions taken off once, not at all or twice, an earlier loss taken off or not), or that none does and by how much (`python -m shramko_ksiegowy.crosscheck --help`). |
| `shramko_ksiegowy/thresholds.py` | Yearly revenue counter against the Mały ZUS Plus limit, with an early warning. |
| `shramko_ksiegowy/ledger.py` | The books as a **local SQLite ledger**: one writer, WAL, append-only (database triggers forbid UPDATE/DELETE; a change is a new revision with a reason), period lock after `archive`, money as Decimal text, UPOs and payments recorded; refuses to live inside a git worktree. Canonical JSONL export per month with a SHA-256 chain and MANIFEST, restore tested as `import(export(db)) == db` (`python -m shramko_ksiegowy.ledger`). See [`docs/ledger-and-dashboard.md`](docs/ledger-and-dashboard.md). |
| `shramko_ksiegowy/dashboard.py` | The owner's own accounting page: deadlines of the month, *how much, where, by when* (accounts masked to the last 4 digits), status of each period (collected, classified, closed, filed with UPO, archived), open questions. Static HTML, served on 127.0.0.1 only, nothing loaded from the internet (`python -m shramko_ksiegowy.dashboard --out DIR --serve`). |
| `.claude/skills/ksiegowy*` | Eleven small Claude Code skills, one per stage of the month: `/ksiegowy` (router and "what to pay, where, by when"), `-zbierz` (collect), `-klasyfikuj` (classify), `-uzgodnij` (reconcile with bank and official balances), `-zamknij` (close), `-deklaracje` (JPK_V7M, VAT-UE, ZUS DRA sheet), `-faktura` (issue a sales invoice through KSeF), `-korekta` (corrections), `-przeglad` (human-review loop: every remark becomes a rule fix and a regression test), `-przepisy` (law watcher triage), `-rok` (thresholds and annual decisions). |
| `.claude/skills/ksiegowy/scripts/ks.py` | Runs any engine module from any folder, so the skills work outside the repository. |
| `shramko_ksiegowy/status_note.py` | The owner's status note in his notes vault, generated from the ledger and the month notes. |
| `scripts/tick/` | Zero-token daily gate: a Telegram message 5 and 3 days before a deadline. See [`docs/ksiegowy-tick.md`](docs/ksiegowy-tick.md). |
| `scripts/watch/` | Zero-token change detector for official sources (ELI Dziennik Ustaw/Monitor Polski, ZUS, podatki.gov.pl, KSeF, JPK structures) — runs daily from the OS scheduler and feeds `/ksiegowy-przepisy`. |
| `scripts/collect/` | Collect adapters, e.g. bank statements e-mailed as password-protected PDFs (password read from a private note, never printed). |
| `scripts/privacy_scan.py` | Privacy gate for commits and pushes: PESEL, NIP and IBAN (checksum-validated), card and KSeF numbers, contacts, API tokens, plus a private denylist that never enters the repo; a stricter check for pull requests. |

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
python -m pip install -r requirements.txt   # exact versions with hashes
python -m pytest -q
python -I scripts/install_hooks.py    # enable the privacy gate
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
