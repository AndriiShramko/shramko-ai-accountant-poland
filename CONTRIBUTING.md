# Contributing

Thank you for helping. This project keeps the books of real Polish sole proprietors, so every change follows five rules:

1. **Sign off every commit (DCO).** `git commit -s` adds `Signed-off-by: Your Name <you@example.com>`, your statement under the [Developer Certificate of Origin](https://developercertificate.org/) that you may submit the change under the project licenses (code MIT, docs, skills and rulebook commentary CC BY 4.0). A pull request without sign-off is not merged. Forgot it: `git commit --amend -s` or `git rebase --signoff main`.
2. **Privacy gate on.** `python -I scripts/install_hooks.py` once per clone, on `main`. The full scan before a push needs your own private denylist (your name, company, clients, street) outside the repo; see [AGENT_SETUP.md](AGENT_SETUP.md) step 3. Never `--no-verify`.
3. **Invented data only.** No real person, amount, NIP, PESEL, account number, address, invoice or company in code, tests, examples, issues, commit messages or screenshots. Build identifier-shaped values at runtime, as `tests/test_privacy_scan.py` does.
4. **Rule changes need the source.** A rate, threshold, deadline or penalty changes only with the law article, a quote from the primary text (ELI PDF of the act, official ZUS or Ministry of Finance table) and its link, per [docs/rulebook-policy.md](docs/rulebook-policy.md). A blog, forum or AI answer is not a source.
5. **Tests pass and PRs are small.** `python -m pytest -q` is green; a new test fails on the old code. One topic per pull request, a few hundred lines at most; split bigger work.

### The privacy check of a pull request
The check reads every line you add, in each commit and in each merge, the title, the description, the commit messages, and the numbers in the name and e-mail of the author. The hook runs it before every push; by hand: `python -I scripts/privacy_scan.py --added origin/main`.

- **It stops:** NIP, PESEL, IBAN, card and KSeF numbers, any nine digits, phones, e-mail addresses, home folders, invoice numbers, amounts with grosze, addresses, firms with a legal form, a name next to a word like "nabywca", hidden characters, tokens, files that are not text.
- **Write instead:** `1000.00`, `FV/TEST/1`, `Example Sp. z o.o.`, `ul. Testowa 1, 00-001 Warszawa`, `name@example.com`, `+48 000 000 000`. The result in an `assert` line of a test may have grosze.
- **It cannot see** a name in free text, a firm without its legal form, a round amount or the inside of a picture. Read your diff yourself.
- **Pushed something real?** A new commit does not remove it. Close the pull request, delete the fork branch and write to us through <https://skills.flyreelstudio.eu/share> without repeating the data.

Rules for AI agents working in the repo: [AGENTS.md](AGENTS.md). Not sure where to start: open an issue first.

### Looking at the pull request of somebody else
A branch can bring its own git hooks, tests and scripts, and each of them is a program that runs as you.

- **Read it without a checkout:** `gh pr diff <number>`, or the page on GitHub. This is enough for a rule, a text and most code.
- **Never check it out, run its tests or its scripts on the computer that holds your books**, the private config or the KSeF certificate.
- **Need to run it?** Another computer or a virtual machine without them, a separate clone, and no hooks: `git -c core.hooksPath=/dev/null checkout <branch>`.
- **Never `git config core.hooksPath .githooks`.** Git would then run the hooks of whatever branch is checked out. `scripts/install_hooks.py` copies them from `origin/main` into the git folder, where a branch cannot change them, and replaces that old setting.

## You know the rules but do not use git
For accountants, tax advisers and owners who found a wrong, outdated or missing rule. Nothing to install.

1. **Find the rule.** Its name in Polish, English, Spanish, Ukrainian and Russian is in [`kb/titles.yaml`](kb/titles.yaml), its value and the words of the act in [`rulebook/pl/law.yaml`](rulebook/pl/law.yaml) or in the file of the year.
2. **Open the form** [Rule change](https://github.com/AndriiShramko/shramko-ai-accountant-poland/issues/new?template=rule-change.yml) (a free GitHub account is enough) and fill in five fields: the rule, what is wrong, the article with its words and link, from which day, an invented example. Polish is fine. Or tell your AI agent, if it is connected to <https://skills.flyreelstudio.eu>: it prepares the text, you read it and send it yourself.
3. **What happens next.** A maintainer opens the act, compares the words and changes the rule in public; your issue shows it. Whoever points out a fault, in an issue or on <https://skills.flyreelstudio.eu/share>, or confirms a rule against the act, is named in [CONTRIBUTORS.md](CONTRIBUTORS.md) if they wish, with one link of their choice: say so there.

The page is public: no client, no firm, no real amount, no scan of a document.

## Path A: you are not a programmer, you have an AI coding agent
You can contribute with a Claude Code, Codex or similar subscription. Fork the repository on GitHub, then give your agent this prompt, filling in the two lines at the top:

```text
Task: <what you want to fix or add, in one or two sentences>
Source (for a rule change): <law article, exact quote from the primary text, link to the ELI PDF or official table>

You work in my fork of https://github.com/AndriiShramko/shramko-ai-accountant-poland.
1. Clone it, read AGENTS.md, CONTRIBUTING.md and AGENT_SETUP.md, and follow them.
2. Install with `python -m pip install -r requirements.txt` and run
   `python -I scripts/install_hooks.py`. Help me create my private denylist outside the repo.
   Then create a branch.
3. Make the smallest change that does the task. Use invented data only; never put my name,
   amounts, NIP, PESEL, accounts or documents into any file, test or commit message.
4. If the task changes a rate, threshold, deadline or penalty: edit the rulebook record with the
   law article, the exact quote and the link, add a test, and do not change it without the quote.
5. Add a test that fails without the change. Run `python -m pytest -q` until it passes.
6. Commit with `git commit -s`, push the branch and open a pull request that fills in the template.
   Never use --no-verify or --force. Show me the diff before you push.
```

Check the diff yourself before the pull request: no word of it should be about your own business.

## Path B: you are a programmer
Setup: [AGENT_SETUP.md](AGENT_SETUP.md). Entry points:

| Area | Where | Tests |
|---|---|---|
| Money, rounding | `shramko_ksiegowy/money.py` (`Decimal` only) | `tests/test_engine.py` |
| PIT, ZUS, VAT, interest | `pit.py`, `zus.py`, `vat.py`, `interest.py` | `tests/test_engine.py` |
| Monthly close | `close.py` | `tests/test_close.py` |
| JPK_V7M XML | `jpk_v7m.py`, field map `rulebook/pl/jpk_v7m_fields.yaml`, XSD in `rulebook/pl/schemas/` | `tests/test_jpk_v7m.py` |
| Rules and the close gate | `rulebook.py`, `rules.py`, `rulebook/pl/*.yaml` | `tests/test_rulebook_policy.py`, `tests/test_rules_and_gates.py` |
| Ledger, dashboard, status note | `ledger.py`, `dashboard.py`, `status_note.py` | `tests/test_ledger.py`, `tests/test_dashboard.py`, `tests/test_status_note.py` |
| Deadline reminder, watcher | `scripts/tick/`, `scripts/watch/` | `tests/test_tick.py`, `tests/test_rules_and_gates.py` |
| Privacy gate | `scripts/privacy_scan.py` | `tests/test_privacy_scan.py` |
| Skills | `.claude/skills/ksiegowy*/SKILL.md` | `tests/test_rulebook_policy.py` (amounts and `rule_id`s cited in skills) |

### Definition of done
- [ ] `python -m pytest -q` passes; each new test fails on the code before your change.
- [ ] Money is `Decimal`, rounding through `money.py`; no number computed by a language model.
- [ ] A new rate or deadline lives in the rulebook with `source`, `quote` and link, not in code or prose.
- [ ] `python scripts/privacy_scan.py --all` is clean (CI runs it with `--no-denylist`), and so is `--added origin/main`.
- [ ] Docs updated where behaviour changed.
- [ ] Every commit signed off (`git commit -s`); one topic per pull request.

Contributors are listed in [CONTRIBUTORS.md](CONTRIBUTORS.md); add your row in your first pull request. Without one, see "You know the rules but do not use git".
