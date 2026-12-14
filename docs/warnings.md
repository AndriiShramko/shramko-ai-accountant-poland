# Warnings: read before you rely on it

Shramko AI Accountant is a bookkeeping tool in **alpha**. It prepares numbers and files; it does not take responsibility for them. You, the taxpayer, do.

1. **Not tax or legal advice.** The engine applies the rules in `rulebook/pl/` as written. Where the law leaves room, the report marks it as interpretation and names who decides. For a decision that matters, ask a qualified person (doradca podatkowy, biuro rachunkowe) or request an individual interpretation.
2. **You sign, pay and send.** The agent prepares declarations, payment details and drafts, opens the page and explains them. It submits a filing only when you asked for it and after you logged in to the official portal yourself; it never pays and never types your passwords, PINs or authorising data. Whatever you sign and pay is yours.
3. **Deadlines and penalties are yours.** The calendar and the daily reminder help, but a missed reminder, a computer that was off, a wrong config or a bug does not move a statutory deadline. Late-payment interest and penalties fall on you. Pay and file a working day or two before the legal date: a payment counts on the day the money leaves.
4. **No final close on an unverified rule.** Every rule has a status. The ledger refuses a final close, and a report says DRAFT, when a rule the period uses is not `verified` against a primary text (statuses: [rulebook-policy.md](rulebook-policy.md)). Do not file a DRAFT. Check the rules of a month with `python -m shramko_ksiegowy.rules period YYYY-MM`.
5. **Keep the originals.** Invoices, bank statements, UPO confirmations and declarations must be kept for the period the law sets (`python -m shramko_ksiegowy.rules show ordynacja.retention`). The ledger and its exports do not replace the originals. Back up the ledger folder; it lives only on your machine.
6. **Check the numbers with an accountant for the first months.** Have a qualified person review each period before you file, until the results match theirs month after month. Every difference becomes a rule fix and a test (`/ksiegowy-przeglad`).
7. **The law changes.** The watcher flags changes in official sources, and a rule changes only with a quote from the primary text, but a change can still be missed. A rule checked more than a year ago is reported as stale.
8. **Your data stays yours.** Books, documents and secrets live outside the repository. Never paste them into an issue, a pull request or a chat with a public model.

The software is provided "as is", without warranty of any kind (see [LICENSE](../LICENSE)).
