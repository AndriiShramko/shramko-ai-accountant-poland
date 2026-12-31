# For accountants: check this base and correct it

You know the rules better than a program does. Here is how to test a rule, and how to change it for everybody.

## What a rule holds
Value and unit, the period it covers, the article, the words of the act, a link, the day of the check, a status.

| Status | Meaning |
|---|---|
| `verified` | the words were found in the primary text on the day of the check |
| `pending` | the act or the official table was not published yet |
| `unverified` | nobody has compared it with the text yet |
| `stale` | the check is too old, or a newer act has changed it |

Only `verified` rules leave with a value. The others say what is missing.

## Test a rule
1. Open its link and search for the words of the quote.
2. Does the period fit? Look for later acts that change the article: https://isap.sejm.gov.pl, https://dziennikustaw.gov.pl.
3. Does the title say the same as the article, no more and no less? Titles are in five languages.
4. Does a note miss an exception your clients meet every month?

## What counts as a source
The act in Dziennik Ustaw or Monitor Polski, an official table or explanation of ZUS or the Ministry of Finance. Not a blog, a forum, a newsletter or the answer of an AI.

## Correct it
- **From this chat:** tell your agent what is wrong. It writes the text, you read it, and `jdg_share_link` opens a page where you send it yourself. For a wrong rule `kind` is `error` with its `rule_id`; for one that does not exist yet, `missing`; for a better way, `better`; for something nobody could answer, `question`.
- **It did not work?** Send that too, with `kind` `failed`: "we tried this and it did not work, and why". An office refused a paper, a form rejected a code, a step of this guide led nowhere. Say what was done, what happened and, in `proposal`, what worked instead. It saves the next person the same loss.
- **On GitHub, without git:** https://github.com/AndriiShramko/shramko-ai-accountant-poland/issues/new?template=rule-change.yml
- **With git:** https://github.com/AndriiShramko/shramko-ai-accountant-poland/blob/main/CONTRIBUTING.md

A good correction has the rule id, what is wrong, the article with its words and link, the first day of the new value, and an invented example. No client, no firm, no real amount, no scan.

Then a maintainer opens the act, compares the words and changes the rulebook in public. The next build of the base carries it to every agent. Whoever points out a fault, in an issue or on https://skills.flyreelstudio.eu/share, or confirms a rule against the act, is named in the list of contributors if they wish, with one link of their choice.

## What is missing most
The rates of ryczałt, depreciation, quarterly settlement of PIT and VAT, the yearly health settlement on ryczałt and the flat tax. One rule with its article is already a help.

## With your own clients
- Use the base for the rule and the date, and your own program for the amount.
- No data of a client goes into a query or a correction. The server refuses long numbers, but a name it cannot recognise.
- The responsibility for a client's books stays with you. This is information with its source, not advice.

## Where everything lies
https://github.com/AndriiShramko/shramko-ai-accountant-poland: `rulebook/pl/law.yaml` for deadlines, penalties and limits with quotes, `rulebook/pl/<year>.yaml` for rates and amounts, `kb/titles.yaml` for the names, `kb/answers.yaml` for the questions on the site, `docs/rulebook-policy.md` for how a rule changes.
