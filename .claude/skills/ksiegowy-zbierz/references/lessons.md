# Уроки

Only general lessons, one line each, written as a rule for any JDG and not as something that happened. What happened, with the words, names, amounts and days, goes to the owner's private notes, never here. Into SKILL.md a lesson goes only generalised, replacing older text. Not read in ordinary work.

- A skill describes only what runs: a source without an adapter in the code is collected by hand and called so.
- The adapter `fiscal_host_oc.py` collects the payouts of a fiscal host to one payee and a monthly snapshot of the rest.
- Purchase invoices may exist only in KSeF, so a month computed without the pull is wrong; the code refuses it (`ksef_pull`, `presubmit`, the final close).
