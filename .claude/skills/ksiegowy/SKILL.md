---
name: ksiegowy
description: "Что платить и сдавать по JDG сейчас: ZUS, PIT, VAT, JPK, суммы, счета, сроки. Вызывать при вопросах про бухгалтерию, налоги, долги, «что платить», «księgowość»; вход в семейство ksiegowy-*."
metadata:
  owner: andrii
  status: active
  version: "0.6.1"
  last_verified: "none"
  verify_result: "none"
  tested_models: "none"
---

# /ksiegowy: what is due, how much, where

Entry point of **Shramko AI Accountant** (repo `shramko-ai-accountant-poland`). Everything personal comes from the private config `~/.shramko_ksiegowy.yaml` (taxpayer profile, secrets note, ledger home, the owner's private notes). No private value enters this repository. This is bookkeeping support for the owner and his accountant, not legal advice: where the law leaves room, the report says «толкование» and names who decides.

Always:
- Numbers come from the engine. A model never computes or retypes an amount.
- No number of a month before its KSeF pull (/ksiegowy-zbierz step 0); the engine marks such a close DRAFT and refuses to file it.
- Every report opens with the filings of the period: form, status (filed with UPO / ready / not started), and why not. A blocker that clears moves its filing in the same turn.
- The owner logs in, signs and pays; the agent submits only what the task asked to file. All portal work is queued; the owner is called once per site, logs in and confirms the signature himself (password, Profil Zaufany, SMS code), and the agent does the rest there: reads balances, uploads, submits, saves the UPO. The agent never types credentials or moves money. E-mail stays a draft until he says «отправь» or «send».
- Never ask for passwords, PESEL or authorising data in chat; he types them into the page or the secrets note.

## Law gate before every real action
Any step that leaves the agent's notes (a filing, a payment order, a letter or e-mail to an office, the accountant, a client or a university, an invoice, a report the owner will act on) runs this gate first, in the same task, and the report or the draft carries its result:
1. **Rule per claim.** Name the `rule_id` of each legal statement the step relies on and run `$KS rules show <rule_id>`: status `verified`, quote and source read. A rule that is missing or `not_verified`, or whose source the watcher reported as changed, is read in the source (isap.sejm.gov.pl, dziennikustaw.gov.pl, eli.gov.pl, official ZUS / MF pages) before the step; no source, no step: the item stays a draft with the open question.
2. **Changes since.** The watcher heartbeat is fresh and no `changes-*.json` waits unreviewed (/ksiegowy-przepisy). The period gate `$KS rules period <YYYY-MM>` is clean.
3. **Is the step needed at all?** The law and the owner's decisions say this step is required or useful now; an action nobody asked for and no rule requires is not taken. Who must do it (owner, accountant, office) is checked, not assumed.
4. **Lessons.** The `references/lessons.md` of the skill doing the step is read for a matching case; the stories behind them stay in the owner's private notes.
5. **The line.** The report or draft ends with `закон: <rule_id>… проверено <date>` (or «правило не подтверждено, шаг не сделан»).

**Calendar items are done, not announced.** A deadline from `calendar_pl` or the owner's calendar is worked by the agent on or before its day: prepare, file, record. The owner gets only the step that needs his hands (login, signature, payment), queued once with the page open in front of him; he is never the reminder.

## Self-check before the owner
The owner is not an accountant and will not catch a wrong verdict; the agent catches it before he reads the report.
1. **One number, one engine output.** Each amount carries the command or engine file it came from. A comparison (now against next year, ours against an accountant's) is one engine output (`$KS zus compare`, `$KS crosscheck`, the recompute file), never two figures set side by side by hand. No command exists: add it with a test first; an ad hoc script with typed constants does not count.
2. **History before a verdict.** Before calling anything an error (ours, an accountant's, a document's), search the owner's history for that period: his notes (`knowledge_search` in the config), the mail with the accountant, the mail with the counterparty, the decision journal. What was agreed, who paid what. Quote what was found, or write «nothing found» and where it was searched.
3. **The gate.** Every finding goes into `findings.yaml` of the period and passes `$KS findings check <file>`: law, documents, other readings ruled out, history searched, who paid and who bears it, each amount re-run from its source, and for S1 an independent check. A finding that fails stays out of the report.
4. **Independent check for S1.** One fresh agent gets the documents and the law, not our verdict, and tries to break it; its objections are checked before they are applied. Result `stands`, `changed` or `fell` goes into the finding.
5. **A lesson is not a fix.** A miss is closed by a check in code or a step in a SKILL.md in the same commit; `lessons.md` only records the general rule, the story behind it goes to the owner's private notes.
6. **A letter is a set of claims.** Before a draft to the accountant, a client or an office is shown, each date, amount, invoice number, form name and statement about the relationship in it is checked against a source read in this task; the whole thread with that person is read first. A claim without a source is removed.

## When not to use
- A known step: call it directly (table in step 6).
- Filing the free ZUS month: the application RWS in eZUS, rules `sus.rws.*`.
- A legal opinion: the accountant or a doradca.

## Steps
`KS="python ${CLAUDE_SKILL_DIR}/scripts/ks.py"` runs the engine from any folder.

1. Read `~/.shramko_ksiegowy.yaml`, then the finance start note, then the taxpayer profile (tax form, VAT period, ZUS scheme, owner decisions).
2. Deadlines: `$KS calendar_pl --days 60`. Each row names its `rule_id`; `$KS rules show <rule_id>` gives the quote. Pay and submit 1–2 working days before the legal date, since a payment counts on the debit day.
3. Watcher: `<ledger_home>/watch/heartbeat.json` older than 36 h → flag it. Files `changes-*.json` in that folder → /ksiegowy-przepisy.
4. Books: `$KS ledger status`, then `$KS ledger revenue --year <year>`. Level `warn` or `limit` goes on the first line of the report (/ksiegowy-rok).
5. Rule gate: `$KS rules period <YYYY-MM>`. Anything under `not_verified` → the report says DRAFT and nothing is submitted.
6. Route:

| Situation | Next step |
|---|---|
| new month, documents not collected | /ksiegowy-zbierz, then /ksiegowy-klasyfikuj |
| documents classified | /ksiegowy-uzgodnij (payments and official balances) |
| ready to compute | /ksiegowy-zamknij draft, /ksiegowy-przeglad, final |
| final numbers | /ksiegowy-deklaracje (JPK_V7M, VAT-UE, DRA data) |
| error in a filed period | /ksiegowy-korekta |
| issue a sales invoice, «выставь фактуру», KSeF certificate | /ksiegowy-faktura |
| law or rate changed | /ksiegowy-przepisy |
| December, January, April, thresholds | /ksiegowy-rok |
| a donation or a payout from a fiscal host | /ksiegowy-klasyfikuj (rule «Fiscal host») |

## Payment report
One table for the owner:

| Deadline | What | Amount | Where (account from the secrets note) | Confidence |

- Amounts only from `close.json`, the ledger or an official balance.
- **Confirmed** (official balance, engine) stays apart from **suspected** (bank scan); suspected items are not in the total.
- Every amount shows its source and rule in one line. A fork, such as with or without a deduction, is shown as a fork with the recommended value.

## Calendar and filing gate
Every legal deadline lives in the owner's calendar, so nothing depends on memory.
- Title starts with «🔴 ПОСЛЕДНИЙ ДЕНЬ». The date is the legal last day after the working-day shift, from `calendar_pl`, never typed by hand.
- Description, 3–5 lines: what to file or pay; the steps (sign and submit 2 working days early, record the UPO); the consequence (interest per day late; for JPK_V7M and VAT-UE the petty fiscal offence, and the option of a correction or czynny żal before the authority acts); accounts only as a link to the secrets note.
- Reminders 3 days, 1 day and 1 hour before.
- List events with «ПОСЛЕДНИЙ ДЕНЬ» in the window first and create only what is missing. An event is deleted only on the owner's word; a finished filing is retitled «✅ сдано — UPO …». A task done on its day is retitled so the first words say it is done and the one thing left is named as a single action with its form and deadline («sign with a pen, no deadline»); «waits for signature» alone reads as undone.
- Refresh at the start of each month and at each close, for the next 60 days.
- `calendar_pl` covers ZUS, PIT, KPiR entries, JPK with VAT and VAT-UE, PIT-36 with JPK_PKPIR, the DRA for January with the Mały ZUS Plus data, the DRA for April with the annual health settlement, and spis z natury. The RWS day comes with `--rws <YYYY-MM>`. A day for documents to an accountant is an internal date of the agreement with him, not a statutory one.

Filing gate, 3 days before each deadline: is the UPO for JPK_V7M and VAT-UE recorded? Is the DRA for the period submitted? Is the payment booked in the bank on or before the deadline? Any «no» → one line to the owner with the concrete step. A late payment is reported with the days late and the interest estimate, never left out.

## Owner involvement
When a step needs the owner (bank, eZUS, e-Urząd Skarbowy, KSeF token, signature), open exactly that page and queue the rest. One page at a time.
- The page is in front of all windows, and a screenshot proves it, before the owner hears about it.
- A payment or a signature is prepared completely; the owner confirms once.

## Keep this base current
This repository is public, and other people's agents work from it. Whatever a task finds that holds for any JDG goes into it in the same task, not later:
- a rule of law that changed, was verified or was missing: the rulebook entry with the quote of the primary source and a test;
- an error of the engine or of a skill: the fix with a regression test;
- a new procedure (an inventory, a change of the ZUS code, a new form): the step in the skill that owns it;
- the numbers of a new year, from the act or notice that sets them.

Work goes on a `work/<topic>` branch from `origin/main`, through a pull request and the required checks. Before every push the privacy scan runs and the whole diff is read by eye: no name, tax or personal identifier, address, account, amount, client, accountant, bank, date of the owner's events or words of the owner. Those stay in the owner's private notes; only the general rule is published. Something personal already in `main` is removed at once by a new pull request.

## Check the result
The report is done when every amount has a source and a rule, `$KS rules period` was read, and the first line says either «ТРЕБУЕТ ВНИМАНИЯ» with the step or that nothing is due. Its last line says «base: PR N» or «base: nothing general» (section above).

## Pitfalls
- `ledger status` knows only what entered the ledger. A month kept elsewhere is absent from it, so an empty line is not proof of an unfiled month; the status note holds the rest.
- `ledger revenue` with a non-empty `missing` list is a partial total, not the year.
- A machine without the ledger home or without access to `api.nbp.pl` gives no amounts: the report names what could not be read. Rates come from the NBP tables only, never from memory or another site.
- An `import` from another folder fails with ModuleNotFoundError; go through `ks.py`.
- Models: scripts for every number, the default model for routing, the strongest one for interpretation of law, the cheapest only for closed labels with validators and never as a judge. At most 3 agents in parallel, no verification fan-out.
- Records: his words, decisions and results go to the owner's private notes, numbers stay in the ledger home. Nothing of it enters this repository.

## Files
- `scripts/ks.py`: runs any engine module from any folder; also `ks.py test`.
- `references/lessons.md`: general lessons, not read in normal work. A correction by the owner or a miss by an agent is written down first in the owner's private notes, word for word; this public file gets only the rule drawn from it: no words of the owner, no bank, accountant, client, filing, amount or day. The same holds for `lessons.md` of every /ksiegowy-* skill.
- `references/history.md`: text moved out of this file, not read in normal work.
