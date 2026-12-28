# Rulebook policy: how the rules stay right

**Shramko AI Accountant** keeps every rate, threshold and deadline of a Polish JDG as data with a source, so a change of law is one reviewed edit and not a hunt through prose.

## Where each fact lives
| Fact | File |
|---|---|
| Rates and thresholds the engine computes with | `rulebook/pl/<year>.yaml` |
| Late-payment interest rates, one history for all years | `rulebook/pl/interest_rates.yaml` |
| Deadlines, penalties and limits the skills cite, each with a short quote from the primary text | `rulebook/pl/law.yaml` (`rule_id`) |
| Open questions of interpretation that anybody could have | `rulebook/pl/law.yaml`, `open_questions`; a question of one taxpayer: the private zone |
| Bills, announced changes and published acts whose day is still far | `rulebook/pl/watch_items.yaml` |
| Proposals waiting for approval | `rulebook/proposals/` |

## The self-update rule
1. Numbers and deadlines live only in the rulebook. A `SKILL.md` names the `rule_id` and may repeat its value.
2. A rule changes only with a quote from the primary text (ELI PDF of the act, an official table of ZUS or the Ministry of Finance). A secondary source never overrides a record that rests on the statute. Where the text leaves room, the record says so and goes to `open_questions`.
3. `source` is read by people: the Polish name of the act, the article, the place in Dziennik Ustaw. No internal codes, no English words; what has to be explained in other languages goes into the note in `kb/titles.yaml`.
4. Each change in one go: a journal line, a test, a commit.
5. `tests/test_rulebook_policy.py` holds the checks: every amount and percent in a `SKILL.md` exists in the rulebook, every cited `rule_id` exists, `used_by` matches the skills that cite the rule, every rule was checked less than a year ago, the file of next year exists before 1 December.
6. The version of a skill changes only together with a commit.

## Statuses
| Status | Meaning | A final close |
|---|---|---|
| `verified` | checked against a primary text or an official table on `checked` | allowed |
| `observed` | confirmed by a professional's output, not yet by the text | refused |
| `unverified` | needs checking | refused |
| `proposed` | written by triage, waiting for approval | refused |
| `pending` | passed or announced, not published; the value in force stays in use | refused |
| `stale` | older than a year, or superseded | refused |

`close --final` reads `rulebook.close_rules` for the period. The close of December also reads the health rules of the next year.

This is a bookkeeping tool, not tax advice. During the first months a qualified person reviews each period.
