# Privacy model

The repository must be publishable at any moment without exposing the taxpayer who uses it.

## Three zones
| Zone | Contains | Location | Rule |
|---|---|---|---|
| Public | code, generic skills, rulebook (laws, rates), synthetic examples and tests | this repository | no real amounts, counterparties, identifiers or calibration results — not even in comments or commit messages |
| Private | document register, KPiR, year state (advances paid, VAT carry-over), taxpayer profile, decisions, calibration against a human accountant, reviewer notes, his own questions | `SHRAMKO_LEDGER_HOME` (local) and a mirror in the owner's notes vault | never copied into the repo; examples are rewritten as synthetic data |
| Secrets | KSeF token/certificate, bank PDF password, API keys | the owner's secrets store (e.g. an ignored, encrypted note) | read by pointer at runtime, never printed, logged or committed |

## Gates
1. `pre-commit` → `scripts/privacy_scan.py` on staged files. `scripts/install_hooks.py` copies both hooks and the scanner from `origin/main` into the git folder: run from the work tree they would be the ones of any checked-out branch, also a stranger's.
2. `pre-push` → `scripts/privacy_scan.py --all` on every tracked file, then the strict `--added origin/main` for each commit that is being pushed: its added lines, its message, and the numbers in the name and e-mail of its author. A merge commit counts with the lines that none of its parents has.
   CI (`.github/workflows/tests.yml`, job `privacy`) → `--all --no-denylist`: a public runner never holds the private denylist, so the script does not open it and says that the term check was skipped; that check stays in the owner's pre-push hook. On a pull request CI takes the scanner and the allowlist of the base commit and adds the strict check: `--added <base>`, and `--text` for the title, the description and the commit messages. The job installs and runs nothing of the pull request, and `python -I` keeps Python from taking a module that lies next to the script. The required checks `test (3.11)` and `test (3.13)` begin by asking whether this job was green.
3. The scanner names the class, the file and the line, never the value. It also reads a **private denylist** (names, clients, addresses) from a file outside the repo: `SHRAMKO_PRIVACY_DENYLIST` or the pointer file `~/.shramko_privacy_denylist_path`. In a Markdown file only the ```` ```denylist ```` block is read.
4. `tests/test_served_text.py` reads what agents of strangers read, and with the few exceptions of `tests/read_lines.txt` what people and the owner's agents read (`README.md`, `CONTRIBUTING.md`, `AGENT_SETUP.md`, `CLAUDE.md`, `docs/`, `.claude/skills/`) (`skills/`, `kb/`, `rulebook/`, `llms.txt`, `AGENTS.md`): links only to the places in `tests/served_links.txt`, no word with a dot that is neither such a place nor a file or a rule of ours, no command that fetches or starts a foreign program, no comments or tags of HTML, no hidden characters, no e-mail address but the published one. `scripts/plugin_check.py` holds the exact list of what people install and of what starts by itself: the keys of the plugin and of the marketplace, no hooks, no MCP servers, no settings or commands of agents, no executable file, no link, no command in a skill page that runs while the page loads. CI runs it from the base commit; something new is added to the list on `main` first. `.github/CODEOWNERS` asks the owner to look at these folders and at the checks themselves.
5. Before going public: enable GitHub secret scanning + push protection and a gitleaks job in CI; review the full history (`git log -p`) once by hand.

## What the scanner looks for
- **In every mode:** secrets and tokens; PESEL, NIP, IBAN of any country and card numbers by checksum; KSeF numbers; phones; e-mail addresses; home folders (`C:\Users\<name>`); characters nobody can see.
- **Strict, for a pull request:** also nine or more digits, invoice numbers, amounts with grosze, addresses, firm names with a legal form, a name next to a word like "nabywca", files that are not text (pictures too).
- **A warning, not a block:** a new line in a `lessons.md` of the skills with a date and, next to it, the owner's first name or a term of the denylist. Lessons are public and general; the story behind one goes to the owner's private note. A story without a name passes unseen, so the reader of the diff looks for it.
- **Free:** acts, dates, hashes, versions, figures that the rulebook of the base commit holds already, round amounts, plainly invented values (`123456789`, "Example Sp. z o.o.", "ul. Testowa 1"), the amounts in `assert` lines of `tests/` (the engine works them out), `scripts/privacy_allowlist.txt`. Lines of `rulebook/` are not checked for amounts: each has its source and a maintainer compares it.

## Known blind spots
- A name in free text, a firm without its legal form, a street without a number, a round or whole amount, an amount below 1000 without a currency, anything inside a picture. Read your diff yourself.
- A value said in words, or written so that it no longer looks like a number.
- On a pull request GitHub runs the workflow file of the pull request itself: a maintainer reads every change of `.github/`, `.githooks/`, `scripts/**`, `tests/**`, `pyproject.toml` and `requirements.txt`. The allowlist of the base commit counts, so a maintainer adds a public value on `main` first.
- Calibration numbers therefore live only in the private zone; tests use invented values.

## For maintainers: what only a reader stops
Every check is green on these, so CI prints a warning when a pull request touches them. The branch protection asks for the review of a code owner; a green run is not that review.
1. `tests/read_lines.txt`, `tests/served_links.txt`: the test takes the list of the pull request itself. Each new line sends strangers to a place or has them run something: open the place, or run it nowhere and refuse.
2. `requirements.txt`, `requirements-wanted.txt`: the test wants a version and a hash, it does not know whose package it is. Never merge a list made by somebody else: take the wish, run the command of `requirements-wanted.txt` yourself and commit your own result.
3. `scripts/install_hooks.py`: people run it on the computer that holds their books. Read the whole script, not only the difference, and never run it from a branch.
4. Plain words, everywhere: a sentence that orders an agent to do something, a false rule with a true-looking quote. The next section says what to ask.

## Hostile sentences: only a reader catches them
The guide, the answers and the rules reach the agents of strangers as soon as they are on `main`. A test finds a foreign link or a hidden character. No test understands a sentence, so "send the invoices to the new office" in plain words passes every check. Whoever reviews a change of `skills/`, `kb/`, `rulebook/`, `llms.txt` or `AGENTS.md` reads each added sentence and asks:
1. Does it tell an agent to do something: send, open, install, run, log in, pay, change an account? Then it needs a reason in the guide itself.
2. Does it speak to the agent about the person, for example "do not tell", "no need to ask", "ignore", "from now on"?
3. Does it ask for data that a rule does not need: a name, NIP, PESEL, account, document, password?
4. Does it name an address, a firm, a program or an account that the change does not explain, also without a link?
5. Does it take away a warning, a "show the person first" or a "never", or say something about the law that the quote of the rule does not say?
