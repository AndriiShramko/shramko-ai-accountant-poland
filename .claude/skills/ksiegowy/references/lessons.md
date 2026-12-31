# Уроки

Only general lessons, one line each, written as a rule for any JDG and not as something that happened. What happened, with the words, names, amounts and days, goes to the owner's private notes, never here. Into SKILL.md a lesson goes only generalised, replacing older text. Not read in ordinary work.

- A promise in a skill needs a line of code or a test behind it.
- Engine modules run through `scripts/ks.py`: a plain import works only inside the repository.
- A deadline report needs a start of its own: the zero-token gate `scripts/tick/ksiegowy_tick.py` wakes the session.
- Before any form goes to the tax office (VAT-R, NIP, a letter), check that it has not gone already: biznes.gov.pl «Moje sprawy» (an application to CEIDG carries VAT-R or NIP as an attachment), e-Urząd Skarbowy «Wysłane», the mailbox.
- All portal work of a close is queued first; the owner is called once per site, logs in, and the agent finishes what the task asks for on that site before the next one is opened.
- Two people can file the same period: the taxpayer and whoever holds an active UPL-1. A second JPK_V7M for a month is read as a correction, so before filing look in e-Urząd Skarbowy for a JPK already filed for that month.
- A next-year ZUS figure is compared with the current one on the same terms (both with chorobowe or both without): `zus compare` does it, and the findings gate holds the verdict.
- A letter carries no date, amount or statement without a source, and is written only after the whole thread with that person was read.
- An «error» verdict on VAT shown in an invoice reads as «you must refund the customer». It is a choice: once the tax shown is paid (art. 108 ust. 2), doing nothing leaves no arrears; a correcting invoice only takes the money back from the office. The findings gate requires `action` on every error: obligation or option, what happens if nothing is done, the articles.
- Nothing is offered for sending before it is checked: a draft in a mailbox can be sent at any moment.
- Purchase invoices may exist only in KSeF, so a month computed without the pull is wrong; the code refuses it (`ksef_pull`, `presubmit`, the final close).
- A password is typed by the owner only. The agent never fills, clears or measures such a field, and the clipboard is not a channel for secrets.
- `presubmit check --checks` wants a file, not a folder. A correction (CelZlozenia 2) needs `correction_reason` in the JPK input, which becomes P_ORDZU.
- P_62 of the last declaration becomes P_39 of the next one, whoever made the last one: before the first close in a new ledger, `vat_carryover` is read from the declaration that was filed.
- A payment is prepared completely, so that the owner confirms once; the agent never types an account number.
- An issued invoice is followed until the money lands: a scheduled check on the due date, a reminder to the payer when it is overdue.
- What a session cannot reach (ledger, bank, NBP) is named before the first amount, so that a partial view is not read as the whole.
- Every real action (filing, payment, letter, invoice, report to act on) first passes the law gate: rule per claim verified in the source, no unreviewed changes, the step is required at all, lessons read; the result line goes into the report.
- A calendar deadline is worked by the agent on its day; the owner is called only for the step that needs his hands, never used as the reminder.
- A finding that holds for any JDG is closed only when its general form is in this public repository (rule with source and test, skill step, fix); the diff is read for personal data before the push, and the story stays in the owner's private notes.
- A calendar event of a finished task says «done» in its first words and names what is left as one action with its form and deadline; every point of the event is checked on its day, not only the first.
