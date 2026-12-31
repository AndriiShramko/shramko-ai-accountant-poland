---
name: ksiegowy
description: "Что платить и сдавать по JDG сейчас: ZUS, PIT, VAT, JPK, суммы, счета, сроки. Вызывать при вопросах про бухгалтерию, налоги, долги, «что платить», «księgowość»; вход в семейство ksiegowy-*."
metadata:
  owner: andrii
  status: active
  version: "0.5.1"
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

## Self-check before the owner
The owner is not an accountant and will not catch a wrong verdict; the agent catches it before he reads the report.
1. **One number, one engine output.** Each amount carries the command or engine file it came from. A comparison (now against next year, ours against an accountant's) is one engine output (`$KS zus compare`, `$KS crosscheck`, the recompute file), never two figures set side by side by hand. No command exists: add it with a test first; an ad hoc script with typed constants does not count.
2. **History before a verdict.** Before calling anything an error (ours, an accountant's, a document's), search the owner's history for that period: his notes (`knowledge_search` in the config), the mail with the accountant, the mail with the counterparty, the decision journal. What was agreed, who paid what. Quote what was found, or write «nothing found» and where it was searched.
3. **The gate.** Every finding goes into `findings.yaml` of the period and passes `$KS findings check <file>`: law, documents, other readings ruled out, history searched, who paid and who bears it, each amount re-run from its source, and for S1 an independent check. A finding that fails stays out of the report. **Absence** (not filed, not paid, not received, in no register, no document) goes to nobody, neither the owner nor another agent's chat nor a letter, before it passed this gate with the field `absence`: one empty place proves nothing, so both sides are searched, the office and whoever would have done it, and an independent agent tries to refute it at every severity. Until then, and for every OPEN line the gate prints, write `I do not see it in <place>, still looking in <place>` with the places filled in. A NOTE line goes into the report word for word: it is a claim let through by its reason.
4. **Independent check for S1 and for every absence.** One fresh agent gets the documents and the law, not our verdict, and tries to break it; its objections are checked before they are applied. Result `stands`, `changed` or `fell` goes into the finding.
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

**A demand for payment** (a letter of an office, a balance with arrears, a sum an accountant proposes beside the current dues of the month) is not a row of this table yet. The owner gets, in this order:
1. What happens without paying: interest (`ordynacja.interest_self_counted`), a reminder and enforcement, a fine (`kks.payment_late`: a tax left unpaid persistently), a relief that is lost, or nothing. Each with its source.
2. The lawful ways with no money, or less of it now: it is not owed («not paid» is an absence and passes the gate above); a correction (/ksiegowy-korekta); limitation (tax: `ordynacja.retention` quotes the 5 years of art. 70; ZUS: not in the base, read the act first); an overpayment set against it (`refund.tax_set_against`, `refund.zus_set_against`); instalments or a later date (`ordynacja.instalments`; ZUS: `$KS rules show sus.instalments`); remission (Ordynacja art. 67a, silence of the office: `ordynacja.remission_silent_2027`).
3. Paying, with the amount and the account, as his choice.

A duty is called a duty: what is owed is said to be owed, with the cost of waiting, nothing is hidden, and nobody is told not to pay it.

## Calendar and filing gate
Every legal deadline lives in the owner's calendar, so nothing depends on memory.
- Title starts with «🔴 ПОСЛЕДНИЙ ДЕНЬ». The date is the legal last day after the working-day shift, from `calendar_pl`, never typed by hand.
- Description, 3–5 lines: what to file or pay; the steps (sign and submit 2 working days early, record the UPO); the consequence (interest per day late; for JPK_V7M and VAT-UE the petty fiscal offence, and the option of a correction or czynny żal before the authority acts); accounts only as a link to the secrets note.
- Reminders 3 days, 1 day and 1 hour before.
- List events with «ПОСЛЕДНИЙ ДЕНЬ» in the window first and create only what is missing. An event is deleted only on the owner's word; a finished filing is retitled «✅ сдано — UPO …».
- Refresh at the start of each month and at each close, for the next 60 days.
- `calendar_pl` covers ZUS, PIT, KPiR entries, JPK with VAT and VAT-UE, PIT-36 with JPK_PKPIR, the DRA for January with the Mały ZUS Plus data, the DRA for April with the annual health settlement, and spis z natury. The RWS day comes with `--rws <YYYY-MM>`. A day for documents to an accountant is an internal date of the agreement with him, not a statutory one.

Filing gate, 3 days before each deadline: is the UPO for JPK_V7M and VAT-UE recorded? Is the DRA for the period submitted? Is the payment booked in the bank on or before the deadline? Any «no» → one line to the owner with the concrete step; it says where nothing is seen, not «not filed» or «not paid» (Self-check, item 3). A late payment is reported with the days late and the interest estimate, never left out.

## Owner involvement
When a step needs the owner (bank, eZUS, e-Urząd Skarbowy, KSeF token, signature), open exactly that page and queue the rest. One page at a time.
- The page is in front of all windows, and a screenshot proves it, before the owner hears about it.
- A payment or a signature is prepared completely; the owner confirms once.

## Check the result
The report is done when every amount has a source and a rule, `$KS rules period` was read, and the first line says either «ТРЕБУЕТ ВНИМАНИЯ» with the step or that nothing is due.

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
