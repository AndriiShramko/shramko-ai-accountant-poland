---
name: ksiegowy
description: "Что платить и сдавать по JDG сейчас: ZUS, PIT, VAT, JPK, суммы, счета, сроки. Вызывать при вопросах про бухгалтерию, налоги, долги, «что платить», «księgowość»; вход в семейство ksiegowy-*."
metadata:
  owner: andrii
  status: active
  version: "0.5.0"
  last_verified: "none"
  verify_result: "none"
  tested_models: "none"
---

# /ksiegowy: what is due, how much, where

Entry point of **Shramko AI Accountant** (repo `shramko-ai-accountant-poland`). Everything personal comes from the private config `~/.shramko_ksiegowy.yaml` (taxpayer profile, secrets note, ledger home, vault mirror, finance start note). No private value enters this repository. This is bookkeeping support for the owner and his accountant, not legal advice: where the law leaves room, the report says «толкование» and names who decides.

Always:
- Numbers come from the engine. A model never computes or retypes an amount.
- No number of a month before its KSeF pull (/ksiegowy-zbierz step 0); the engine marks such a close DRAFT and refuses to file it.
- Every report opens with the filings of the period: form, status (filed with UPO / ready / not started), and why not. A blocker that clears moves its filing in the same turn.
- The owner logs in and pays; the agent files. All portal work is queued; the owner is called once per site, logs in himself (password, Profil Zaufany, SMS code), and the agent does the rest there: reads balances, uploads, submits when the task asked for filing, saves the UPO. The agent never types credentials or moves money. E-mail stays a draft until he says «отправь» or «send».
- Never ask for passwords, PESEL or authorising data in chat; he types them into the page or the secrets note.

## Self-check before the owner
The owner is not an accountant and will not catch a wrong verdict; the agent catches it before he reads the report.
1. **One number, one engine output.** Each amount carries the command or engine file it came from. A comparison (now against next year, ours against the bureau) is one engine output (`$KS zus compare`, the recompute file), never two figures set side by side by hand. No command exists: add it with a test first; an ad hoc script with typed constants does not count.
2. **History before a verdict.** Before calling anything an error (ours, the bureau's, a document's), search the owner's history for that period: his notes (`knowledge_search` in the config), the mail with the bureau, the mail with the counterparty, the decision journal. What was agreed, who paid what. Quote what was found, or write «nothing found» and where it was searched.
3. **The gate.** Every finding goes into `findings.yaml` of the period and passes `$KS findings check <file>`: law, documents, other readings ruled out, history searched, who paid and who bears it, each amount re-run from its source, and for S1 an independent check. A finding that fails stays out of the report.
4. **Independent check for S1.** One fresh agent gets the documents and the law, not our verdict, and tries to break it; its objections are checked before they are applied. Result `stands`, `changed` or `fell` goes into the finding.
5. **A lesson is not a fix.** A miss is closed by a check in code or a step in a SKILL.md in the same commit; `lessons.md` only records it.
6. **A letter is a set of claims.** Before a draft to the accountant, a client or an office is shown, each date, amount, invoice number, form name and statement about the relationship in it is checked against a source read in this task; the whole thread with that person is read first (an old notice or agreement changes the letter). A claim without a source is removed.

## When not to use
- A known step: call it directly (table in step 6).
- Filing the free ZUS month: /zus-rws.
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
| donations, Open Collective, fiscal host, «донаты», «касса проекта» | /ksiegowy-klasyfikuj (rule «Fiscal host»); the plan and the questions for the accountant: vault «Донаты — прозрачная касса (решение и план)» |

## Payment report
One table for the owner:

| Deadline | What | Amount | Where (account from the secrets note) | Confidence |

- Amounts only from `close.json`, the ledger or an official balance.
- **Confirmed** (official balance, engine) stays apart from **suspected** (bank scan); suspected items are not in the total.
- Every amount shows its source and rule in one line. A fork, such as with or without a deduction, is shown as a fork with the recommended value.

## Calendar and filing gate
Every legal deadline lives in the owner's calendar, so nothing depends on memory.
- Title starts with «🔴 ПОСЛЕДНИЙ ДЕНЬ». The date is the legal last day after the working-day shift, from `calendar_pl`, never typed by hand.
- Description, 3–5 lines: what to file or pay; the steps (sign and submit 2 working days early, record the UPO in the vault); the consequence (interest per day late; for JPK_V7M and VAT-UE the petty fiscal offence, and the option of a correction or czynny żal before the authority acts); accounts only as a link to the secrets note.
- Reminders 3 days, 1 day and 1 hour before.
- List events with «ПОСЛЕДНИЙ ДЕНЬ» in the window first and create only what is missing. An event is deleted only on the owner's word; a finished filing is retitled «✅ сдано — UPO …».
- Refresh at the start of each month and at each close, for the next 60 days.
- `calendar_pl` covers ZUS, PIT, KPiR entries, JPK with VAT and VAT-UE, PIT-36 with JPK_PKPIR and JPK_ST, the DRA for January with the Mały ZUS Plus data, the DRA for April with the annual health settlement, and spis z natury. The RWS day comes with `--rws <YYYY-MM>`. The 7th, documents to the accountant, is an internal date of the accountant's terms.

Filing gate, 3 days before each deadline: is the UPO for JPK_V7M and VAT-UE recorded? Is the DRA for the period submitted? Is the payment booked in the bank on or before the deadline? Any «no» → one line to the owner with the concrete step. A late payment is reported with the days late and the interest estimate, never left out.

## Owner involvement
When a step needs the owner (bank, eZUS, e-Urząd Skarbowy, KSeF token, signature), open exactly that page and queue the rest. One page at a time.
- The page goes in front of all windows (`.claude/tools/windows/front_login.ps1 -Url` or `-Front` in the owner's vault) and a screenshot proves it before the owner hears about it.
- An approval in a phone app (bank basket, login) is one line: on the phone, which app, what and how much; plus one push. The bank request lives about 10 minutes: send it while the page is already in front of him, not into an empty room.

## Check the result
The report is done when every amount has a source and a rule, `$KS rules period` was read, and the first line says either «ТРЕБУЕТ ВНИМАНИЯ» with the step or that nothing is due.

## Pitfalls
- `ledger status` knows only what entered the ledger. A month kept by a bureau is absent from it, so an empty line is not proof of an unfiled month; the status note in the vault holds the rest.
- `ledger revenue` with a non-empty `missing` list is a partial total, not the year.
- An `import` from the vault folder fails with ModuleNotFoundError; go through `ks.py`.
- Models: scripts for every number, the default model for routing, the strongest one for interpretation of law, the cheapest only for closed labels with validators and never as a judge. At most 3 agents in parallel, no verification fan-out.
- Records: the owner's words verbatim go to the project brief, decisions to the journal of decisions, results to the status note and Daily. Private numbers stay in the ledger home and the vault.

## Files
- `scripts/ks.py`: runs any engine module from any folder; also `ks.py test`.
- `references/lessons.md`: raw lessons, not read in normal work. A correction by the owner or a miss by an agent is added here first.
- `references/history.md`: text moved out of this file, not read in normal work.
