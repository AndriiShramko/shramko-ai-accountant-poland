---
name: ksiegowy-przeglad
description: "Пакет живому бухгалтеру и его замечания: REM-записи, правка правил с регрессионным тестом, калибровка. Вызывать при «пакет проверяющему», «замечания бухгалтера», «przegląd»."
metadata:
  owner: andrii
  status: active
  version: "0.3.0"
  last_verified: "none"
  verify_result: "none"
  tested_models: "none"
---

# /ksiegowy-przeglad: the human checks, the skills learn

In the first months every period is reviewed by a qualified person (doradca podatkowy or an accounting office). The goal is not a signature but corrections that make the skills right. With no reviewer assigned for a period, its numbers stay DRAFT in every report.

## When not to use
- A filed period needs fixing: /ksiegowy-korekta after the remark is recorded.
- A change of law without a remark: /ksiegowy-przepisy.

## Steps
`KS="python ${CLAUDE_SKILL_DIR}/../ksiegowy/scripts/ks.py"`

1. **Review pack**, day 8–9, one folder and one note:
   - the month report from the /ksiegowy-zamknij draft: KPiR summary, PIT advance with the fork, health base, VAT fields, VAT-UE lines;
   - every judgement call of the month (open questions, new counterparties, corrections, mixed-use items) as numbered questions with our proposed answer and the article;
   - open systemic questions, such as the platform revenue date rule or OQ-HEALTH-LOSS in `rulebook/pl/law.yaml`.
2. **Remark intake**: each remark gets `REM-YYYYMM-NN` in `<ledger_home>/reviews.yaml`: text verbatim, severity (S1 money, S2 filing, S3 form), affected periods.
3. **Place of the fix**: rulebook value (a new entry, with the primary quote), classifier rule (counterparty card or skill text), or engine code.
4. **Regression test**: a synthetic test that reproduces the mistake, marked `@pytest.mark.regression`, fails on the old logic and passes after the fix.
5. A filed period is affected → /ksiegowy-korekta.
6. Update the skill canon in the repository, a line in `references/lessons.md` of that skill, and a line in the law journal in the vault when a rule changed.

**Monthly cross-check of the office's e-mail** (around the 20th, the office sends PIT, ZUS, VAT, income of the month and from 1 January):
```bash
$KS crosscheck --month <YYYY-MM> --income-ytd <office> --prior-advances <office's sum> \
    --health-prev-income <income of the previous month> --health-loss-carry <loss the office carries> \
    --social-base <MZP base> --social-paid-ytd <paid 1.01–end of month> --social-paid-prev-month <paid last month> \
    --office-pit <office> --office-zus <office>
```
   - First `reproduced` must be true for both: the office's own method gives its numbers. False means a data or arithmetic error: find it before anything else. `--prior-advances` is the office's sum, derived as cumulative tax minus its advance when it is not stated; a gap against the advances known in the ledger is a question to the office.
   - Then report the fork `with_deductions` (social ZUS deducted from income and from the health base) next to the office method, with the difference, and say which number to pay: the office's, unless the owner decided otherwise.
   - Then check payment: the office's amounts on the bank account by the deadline (/ksiegowy-uzgodnij step 2).

**Calibration against a professional's history**: recompute past months with the engine and tabulate the differences against the accountant's figures (field, ours, theirs, difference, hypothesis, status). An unexplained difference blocks «done». Example patterns: a constant offset → a manual deduction; health off by 9 % of social → a wrong health base.

**Stop rule**: two S1 remarks in one month, or the same S1 twice → the month is not closed by the agent alone; escalate to the owner with options.

## Check the result
Each remark has an id and a closed fix, `$KS test -m regression` is green, and the calibration table has no unexplained line.

## Pitfalls
- The pack holds the owner's data: it goes only to the reviewer under a data processing agreement (RODO art. 28), never to the repository.
- Tests use invented numbers even when the remark came from a real month.

## Files
- `references/lessons.md`: raw lessons, not read in normal work.
- `references/history.md`: text moved out of this file, not read in normal work.
