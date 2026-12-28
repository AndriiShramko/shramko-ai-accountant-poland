---
name: ksiegowy-przeglad
description: "Пакет живому бухгалтеру и его замечания: REM-записи, правка правил с регрессионным тестом, калибровка. Вызывать при «пакет проверяющему», «замечания бухгалтера», «przegląd»."
metadata:
  owner: andrii
  status: active
  version: "0.6.0"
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
   - open systemic questions, such as the platform revenue date rule and OQ-HEALTH-LOSS in `rulebook/pl/law.yaml`; the questions of one taxpayer are in the owner's private notes.
2. **Remark intake**: each remark gets `REM-YYYYMM-NN` in `<ledger_home>/reviews.yaml`: text verbatim, severity (S1 money, S2 filing, S3 form), affected periods.
3. **Place of the fix**: rulebook value (a new entry, with the primary quote), classifier rule (counterparty card or skill text), or engine code.
4. **Regression test**: a synthetic test that reproduces the mistake, marked `@pytest.mark.regression`, fails on the old logic and passes after the fix.
5. A filed period is affected → /ksiegowy-korekta.
6. Update the skill canon in the repository, a general line in `references/lessons.md` of that skill (the story behind it goes to the owner's private notes), and a line in the law journal of the owner's private notes when a rule changed.

**Calibration against a professional's history**: recompute past months with the engine and tabulate the differences against the accountant's figures (field, ours, theirs, difference, hypothesis, status). An unexplained difference blocks «done». A constant offset points to an entry made by hand, a difference in proportion to another figure to a different base.
- The recompute is an engine run that writes a JSON file; every figure of the note points into it. Constants typed into a helper script are not a source.
- Each difference becomes a finding in `<ledger_home>/<year>/findings.yaml` and passes `$KS findings check` (see /ksiegowy «Self-check before the owner»). Who is wrong is decided only after the owner's notes and the mail of that period were searched: an agreement may exist that the documents do not show, and a refund belongs to whoever paid the tax.
- The note to the owner says per finding: verdict, how sure and why, what the money means for him, and what is still open.

**Monthly cross-check of amounts to pay** (skala), when they come from an accountant or another program:
```bash
$KS crosscheck --month <YYYY-MM> --income-ytd <income> --prior-advances <sum of the earlier advances> \
    --health-prev-income <income of the month before> --social-base <base> --social-in-costs yes|no \
    --social-paid-ytd <paid> --social-paid-prev-month <paid> --named-pit <advance> --named-zus <total>
```
- `--social-in-costs` is a fact of the KPiR: ZUS contributions among its costs mean yes, contributions only on the list of deductions mean no. An accountant keeps the KPiR: ask which it is, and do not run the command on a guess. The paid sums come from the bank or eZUS, without Fundusz Pracy.
- The command counts every way that is met: contributions taken off once (the acts), not at all, twice; `--earlier-loss` adds the open question OQ-HEALTH-LOSS. `verdict` and `given_by` say which way gives each amount.
- `agrees` (exit 0): nothing to discuss. `another_way` (exit 4): say which way and the difference from the acts; ask whoever counted, there may be a reason. `open_question` (exit 4): show it as an open question, not as a mistake. `no_way` (exit 3): an income, a base or an earlier advance is another one; compare the inputs before anything else.
- The sum of earlier advances is not stated: it is the cumulative tax minus the advance of the month. When they were counted in another way, the difference catches up for the whole year.
- A difference is a finding like any other (`$KS findings check`), and which amount is paid is decided by the owner with the accountant, not by the agent.
- Last, whether the amounts were paid by their day: /ksiegowy-uzgodnij, step 2.

**Stop rule**: two S1 remarks in one month, or the same S1 twice → the month is not closed by the agent alone; escalate to the owner with options.

## Check the result
Each remark has an id and a closed fix, `$KS test -m regression` is green, the calibration table has no unexplained line, and `$KS findings check` passes on the findings file.

## Pitfalls
- The pack holds the owner's data: it goes only to the reviewer under a data processing agreement (RODO art. 28), never to the repository.
- Tests use invented numbers even when the remark came from a real month.

## Files
- `references/lessons.md`: general lessons only, not read in normal work; what happened goes to the owner's private notes.
- `references/history.md`: text moved out of this file, not read in normal work.
