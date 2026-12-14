# Contributing

Thank you for helping. This project keeps the books of real Polish sole proprietors, so every change follows five rules:

1. **Sign off every commit (DCO).** `git commit -s` adds `Signed-off-by: Your Name <you@example.com>`, your statement under the [Developer Certificate of Origin](https://developercertificate.org/) that you may submit the change under the project licenses (code MIT, docs, skills and rulebook commentary CC BY 4.0). A pull request without sign-off is not merged. Forgot it: `git commit --amend -s` or `git rebase --signoff main`.
2. **Privacy gate on.** `git config core.hooksPath .githooks` once per clone. The full scan before a push needs your own private denylist (your name, company, clients, street) outside the repo; see [AGENT_SETUP.md](AGENT_SETUP.md) step 3. Never `--no-verify`.
3. **Invented data only.** No real person, amount, NIP, PESEL, account number, address, invoice or company in code, tests, examples, issues, commit messages or screenshots. Build identifier-shaped values at runtime, as `tests/test_privacy_scan.py` does.
4. **Rule changes need the source.** A rate, threshold, deadline or penalty changes only with the law article, a quote from the primary text (ELI PDF of the act, official ZUS or Ministry of Finance table) and its link, per [docs/rulebook-policy.md](docs/rulebook-policy.md). A blog, forum or AI answer is not a source.
5. **Tests pass and PRs are small.** `python -m pytest -q` is green; a new test fails on the old code. One topic per pull request, a few hundred lines at most; split bigger work.

Rules for AI agents working in the repo: [AGENTS.md](AGENTS.md). Not sure where to start: open an issue first.

## Path A: you are not a programmer, you have an AI coding agent
You can contribute with a Claude Code, Codex or similar subscription. Fork the repository on GitHub, then give your agent this prompt, filling in the two lines at the top:

```text
Task: <what you want to fix or add, in one or two sentences>
Source (for a rule change): <law article, exact quote from the primary text, link to the ELI PDF or official table>

You work in my fork of https://github.com/AndriiShramko/shramko-ai-accountant-poland.
1. Clone it, read AGENTS.md, CONTRIBUTING.md and AGENT_SETUP.md, and follow them.
2. Create a branch. Install with `python -m pip install -r requirements.txt` and run
   `git config core.hooksPath .githooks`. Help me create my private denylist outside the repo.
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
- [ ] `python scripts/privacy_scan.py --all` is clean (CI runs it with `--no-denylist`).
- [ ] Docs updated where behaviour changed.
- [ ] Every commit signed off (`git commit -s`); one topic per pull request.

Contributors are listed in [CONTRIBUTORS.md](CONTRIBUTORS.md); add your row in your first pull request.
