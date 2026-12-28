# Agent setup: install, configure, test, update, remove

Written for a person and for the AI coding agent (Claude Code or another) that sets the project up for that person. Every step is a command. Nothing here needs a real tax number: your data goes only into files **outside** the clone.

## 1. Requirements
- Python 3.11 or newer. CI runs 3.11 and 3.13; the code uses nothing newer than 3.9, but older versions are not tested.
- git.
- Claude Code for the skills `/ksiegowy*`. The engine and the tests run without it.

## 2. Install
```bash
git clone https://github.com/AndriiShramko/shramko-ai-accountant-poland.git
cd shramko-ai-accountant-poland
python -m venv .venv                              # optional; .venv/ is ignored by git
# Windows: .venv\Scripts\activate   macOS/Linux: source .venv/bin/activate
python -m pip install -r requirements.txt         # engine, tests, KSeF sending, PDF
```
Every package has an exact version and the SHA-256 of its files, so a changed or a new release is not installed by itself. [`requirements-wanted.txt`](requirements-wanted.txt) names what is wanted and the one command that renews the list.

## 3. Turn on the privacy gate
```bash
python -I scripts/install_hooks.py                # on the branch main
```
It copies the hooks and the scanner from `origin/main` into the git folder and tells git to use them there. Do not point git at `.githooks` itself (`core.hooksPath .githooks`, as older instructions said): git would run the hooks of any branch that you check out, also a stranger's, on the computer that holds your books. The script replaces that setting. It stops when it is not itself the script of `origin/main`. Pull requests of other people: [CONTRIBUTING.md](CONTRIBUTING.md), "Looking at the pull request of somebody else".

`pre-commit` scans the staged files, `pre-push` scans every tracked file and, more strictly, every commit you push that is not in `origin/main` yet (`scripts/privacy_scan.py`). Both check numbers of people and firms, contacts, tokens and keys; the list of classes is in [docs/privacy-model.md](docs/privacy-model.md). The full scan also needs your **private denylist**: a text file outside the repo with your own terms (your name, company, clients, street), one per line, `#` for comments. Point to it with an environment variable or a one-line pointer file:
```bash
export SHRAMKO_PRIVACY_DENYLIST=/path/outside/the/repo/denylist.txt
# or: write that path into ~/.shramko_privacy_denylist_path
```
Without a denylist the push is blocked on purpose: a full scan with no list is not a real check. Never bypass the hook (`--no-verify`).

## 4. Private config `~/.shramko_ksiegowy.yaml`
The engine reads this file from your home folder (another location: environment variable `SHRAMKO_KSIEGOWY_CONFIG`). It never goes into the repo. Every key is optional. Use absolute paths; only `ledger_home` expands `~`. Invented example:

```yaml
# ~/.shramko_ksiegowy.yaml — invented example, replace the paths with yours
ledger_home: ~/ShramkoLedger                   # the books (SQLite); must be outside any git folder
language: en                                   # dashboard language: en or ru
secrets_note: /path/to/private/secrets.md      # your secrets note; read by pointer, never printed
accounts:                                      # text in the first cell of the table rows of the
  tax: "Tax micro-account"                     # secrets note that hold the tax and ZUS accounts;
  zus: "ZUS account"                           # the dashboard shows only the last 4 digits
invoice_prefix: "FV/"                          # your sales invoices are FV/<number>/<month>/<year>
telegram_env: /path/to/private/telegram.env    # TELEGRAM_BOT_TOKEN=... and TELEGRAM_CHAT_ID=... (daily reminder)
finance_years: /path/to/notes/Finance          # folder with <year>/JDG YYYY-MM.md month notes
finance_status: /path/to/notes/Finance/Status.md   # status note generated from the ledger
# Read by the skills (the model reads this file), not by the engine:
taxpayer_profile: /path/to/notes/Finance/Taxpayer profile.md   # tax form, VAT period, ZUS scheme, decisions
finance_start_note: /path/to/notes/Finance/Start.md
knowledge_search: python /path/to/notes-search.py   # command that searches the owner's own notes (clients, agreements, decisions); run before any verdict of error
```

Environment variables that override or add to it:

| Variable | Meaning | Default |
|---|---|---|
| `SHRAMKO_LEDGER_HOME` | folder of the ledger | `ledger_home`, else `~/ShramkoLedger` |
| `SHRAMKO_KSIEGOWY_CONFIG` | path of the private config | `~/.shramko_ksiegowy.yaml` |
| `SHRAMKO_KSIEGOWY_REPO` | the clone, when the skills were copied instead of linked | found through the skill link |
| `SHRAMKO_KSIEGOWY_CACHE` | cache of NBP exchange rates | `~/.cache/shramko_ksiegowy` |
| `SHRAMKO_PRIVACY_DENYLIST` | your private denylist (step 3) | `~/.shramko_privacy_denylist_path` |

Taxpayer data for the JPK_V7M header: copy `examples/taxpayer.example.yaml` to a private folder and fill it in there, never in the clone.

## 5. Skills in Claude Code
Claude Code started inside the clone loads the project skills `.claude/skills/ksiegowy*`. To use them from any folder, link each one into `~/.claude/skills`:
```bash
# macOS / Linux
for d in "$PWD"/.claude/skills/ksiegowy*; do ln -s "$d" ~/.claude/skills/; done
```
```powershell
# Windows PowerShell
Get-ChildItem .claude\skills -Directory -Filter 'ksiegowy*' | ForEach-Object {
  New-Item -ItemType Junction -Path "$HOME\.claude\skills\$($_.Name)" -Target $_.FullName }
```
Then `/ksiegowy` says what to pay, where and by when, and routes the month. If you copy the skills instead of linking them, set `SHRAMKO_KSIEGOWY_REPO` to the clone.

## 6. Check
```bash
python -m pytest -q                              # all tests pass on synthetic data
python scripts/privacy_scan.py --all             # needs your denylist from step 3
python -m shramko_ksiegowy.calendar_pl --days 60 # statutory deadlines of the next 60 days
```
Optional: the daily deadline reminder (`docs/ksiegowy-tick.md`), the local dashboard and ledger (`docs/ledger-and-dashboard.md`).

## 7. Update
```bash
git switch main
git pull --ff-only
python -I scripts/install_hooks.py               # the copies of the hooks do not change by themselves; also after moving the clone
python -m pip install -r requirements.txt
python -m pytest -q
git log --oneline -10 -- rulebook/               # what changed in the rules
```
Linked skills update with the clone. Copied skills must be copied again.

## 8. Uninstall
1. Remove the scheduled tasks you installed, e.g. `Unregister-ScheduledTask -TaskName 'ShramkoAIAccountant-Tick'` on Windows, or the cron line.
2. Remove the skill links, not their targets: `rm ~/.claude/skills/ksiegowy*` (symlinks, no `-r`) or, on Windows, `cmd /c rmdir "%USERPROFILE%\.claude\skills\ksiegowy"` for each link.
3. Delete the clone. The hooks and their setting live in the clone and go with it.
4. Delete `~/.shramko_ksiegowy.yaml`, `~/.shramko_privacy_denylist_path` and `~/.cache/shramko_ksiegowy` if you no longer need them.
5. **Keep the ledger** (`ledger_home`) and your documents: they are your books, and the law sets how long you must keep them. See the rules `ordynacja.retention` and `sus.documents_retention`: `python -m shramko_ksiegowy.rules show ordynacja.retention`.
