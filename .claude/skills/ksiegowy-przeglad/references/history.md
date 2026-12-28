# Earlier text of SKILL.md, moved here word for word

Where it differs from SKILL.md, SKILL.md is right.

Дословно строки, которых нет в новом SKILL.md. При обычной работе не читать; часть строк заменена исправленным текстом по первоисточнику.

description: Human-review loop for the AI accountant — build the monthly review pack for a Polish tax adviser or accountant, record every remark as REM-YYYYMM-NN, turn it into a rulebook/skill fix plus a regression test that fails before and passes after, and calibrate the agent against a professional's past numbers. Use for «пакет проверяющему», «замечания бухгалтера», «калибровка», «przegląd», «review».
version: 0.1.0
# /ksiegowy-przeglad — the human checks, the skills learn
The first months every period is reviewed by a qualified person (doradca podatkowy / biuro). The goal is not a signature but **corrections that make the skills right**.
## Review pack (day 8–9, one folder + one note)
- Month report from `/ksiegowy-zamknij --draft`: KPiR summary, PIT advance with the fork, health base, VAT fields, VAT-UE lines.
- Every **judgement call** of the month (decision records with confidence < threshold, new counterparties, corrections, mixed-use items) as numbered questions with our proposed answer and the article.
- Open systemic questions (e.g. split of import of services K_27 vs K_29, platform revenue date rule, health base method).
- Synthetic-safe: the pack contains the owner's data → shared only with the reviewer under a data processing agreement (RODO art. 28), never in the repo.
## Remark intake
1. Each remark → `REM-YYYYMM-NN` in `<ledger_home>/reviews.yaml`: text verbatim, severity (S1 money / S2 filing / S3 form), affected periods.
2. Decide the fix location: rulebook value (new entry with `supersedes`), classifier rule (counterparty memory or skill text), engine code.
3. Write a **synthetic** regression test that reproduces the mistake (fails on the old logic), then fix, then the test passes. Mark it `@pytest.mark.regression`.
4. If a filed period is affected → `/ksiegowy-korekta`.
5. Update the skill canon (repo `.claude/skills/`) and copy to `~/.claude/skills/`; one line in the changelog.
## Calibration against a professional's history
Recompute past months with the engine and tabulate differences against the accountant's figures (field, ours, theirs, difference, hypothesis, status). An unexplained difference blocks "done" (rule: never ship an unverified number). Example finding pattern: constant offsets → a manual deduction; health off by 9 % × social → wrong health base.
## Stop rule
Two S1 remarks in one month or the same S1 twice → the month is not closed by the agent alone; escalate to the owner with options.
