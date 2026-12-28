## What and why
<!-- One topic. What changes, why, and which issue it closes (e.g. Closes #12). -->

## Rule change (delete if none)
<!-- Law article, exact quote from the primary text, link to the ELI PDF or official table, effective date. -->

## Checklist
- [ ] Every commit is signed off (`git commit -s`, DCO)
- [ ] `python -m pytest -q` passes, and a new test fails on the code before this change
- [ ] `python scripts/privacy_scan.py --all` is clean (privacy hooks installed: `python -I scripts/install_hooks.py`)
- [ ] No real taxpayer data anywhere: no real name, amount, NIP, PESEL, account, address, invoice or company in code, tests, docs, commits or screenshots
- [ ] A rule change quotes the primary source with its link, per `docs/rulebook-policy.md` (or: no rule changed)
- [ ] Money stays `Decimal`; no number computed or retyped by a language model
