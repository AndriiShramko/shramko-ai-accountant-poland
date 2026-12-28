---
name: ksiegowy-przepisy
description: "Разобрать находки вотчера законов и обновить rulebook с цитатой первоисточника и тестом. Вызывать при «что нового в законах», «обнови правила», файлах changes-*.json, раз в неделю."
metadata:
  owner: andrii
  status: active
  version: "0.3.0"
  last_verified: "none"
  verify_result: "none"
  tested_models: "none"
---

# /ksiegowy-przepisy: the rulebook never goes stale

The self-update rule, also in `docs/rulebook-policy.md`:
1. Numbers and deadlines live only in the rulebook; a SKILL.md names the `rule_id` and may repeat its value.
2. A rule changes only with a quote from the primary text. A secondary source never overrides a record that rests on the statute.
3. Each change in one go: a journal line, a test, a commit.
4. `tests/test_rulebook_policy.py` holds the checks: every amount and percent in a SKILL.md exists in the rulebook, every cited `rule_id` exists, every rule was checked less than a year ago, the file of next year exists before 1 December.
5. The version of a skill changes only together with a commit.

## When not to use
- A question about one rule: `$KS rules show <rule_id>`.
- Applying a known rule to a month: /ksiegowy-zamknij or /ksiegowy-rok.

## Steps
`KS="python ${CLAUDE_SKILL_DIR}/../ksiegowy/scripts/ks.py"`

Two layers. The detector `scripts/watch/detect_changes.py` (no model, zero tokens) runs daily in the early morning through Windows Task Scheduler (task `ShramkoAIAccountant-Watch`, run when available) over `rulebook/pl/watch_sources.yaml` and writes `<ledger_home>/watch/changes-YYYY-MM-DD.json`, `state.json`, `heartbeat.json`. On a `due` day of `rulebook/pl/watch_items.yaml` it reports that item once, under the id `watch-items`: open its `check`, then set `checked`. Triage, this skill, runs weekly or when a changes file appears, on the default model, and reads only the new items.

1. For each new item: is it about PIT, VAT or JPK, KSeF, ZUS or health, Ordynacja (deadlines, interest), minimum wage, average wage, exchange-rate rules? Unrelated → one line in the log.
2. Related → open the primary text (ELI PDF or HTML, zus.pl, podatki.gov.pl). Note the act, article, value, effective date and status (law or bill).
3. Does it change a **number, threshold, deadline, formula or JPK field** the engine or a skill uses? Only then use the strongest model to assess the impact on calculations and filings.
4. A bill → `rulebook/pl/watch_items.yaml` with the expected date, not the year file. An act → a proposal in `rulebook/proposals/<date>-<topic>.yaml`: the new entry with `effective_from`, `source`, quote, `status: proposed`, plus a synthetic test case.
5. The owner or reviewer approves → the entry goes into `rulebook/pl/<year>.yaml`, `interest_rates.yaml` or `law.yaml` as a new entry, status `verified`, test added, line in the law journal of the owner's private notes.
6. A triaged file moves to `<ledger_home>/watch/triaged/`, so an open file always means unread work.

Anything not `verified` that a month reads blocks `close --final` for that month (`$KS rules period <YYYY-MM>`).

## Yearly changes to expect
Minimum wage (proposal by 15 June, decision by 15 September), forecast average wage and annual ZUS limit (autumn), GUS Q4 wage (February), health minimum (from 1 February), interest rate (NBP lombard, `interest_rates.yaml`), Mały ZUS Plus limits, KSeF schedule, PIT scale. By 1 December the next year's file exists, with `pending` where the source is not out yet.

## Check the result
`$KS test` is green, `$KS rules stale` prints an empty list, and no `changes-*.json` is left open.

## Pitfalls
- Heartbeat older than 36 h → /ksiegowy raises a flag. A source that errors 3 runs in a row → fix its URL in `watch_sources.yaml`; the owner's private notes list alternatives.
- ISAP pages block bots. The ELI API of the Sejm serves the same PDFs: `https://api.sejm.gov.pl/eli/acts/DU/<year>/<position>/text.pdf`.
- A consolidated text lags behind amending acts, so check the acts listed in the watcher output, not only the consolidated PDF.
- A `{year}` placeholder in a source URL follows the calendar; never write a year into a URL.

## Files
- `rulebook/pl/law.yaml`: deadlines, penalties and limits with quotes, plus open questions.
- `rulebook/pl/watch_items.yaml`: bills and announced changes.
- `docs/rulebook-policy.md`: statuses and the rule above, for reviewers.
- `references/lessons.md`: general lessons only, not read in normal work; what happened goes to the owner's private notes.
- `references/history.md`: text moved out of this file, not read in normal work.
