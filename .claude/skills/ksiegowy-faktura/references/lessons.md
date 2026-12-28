# Lessons

Only general lessons, one line each, written as a rule for any JDG and not as something that happened. What happened, with the words, names, amounts and days, goes to the owner's private notes, never here. Into SKILL.md a lesson goes only generalised, replacing older text. Not read in ordinary work.

- A KSeF token cannot be renewed without the owner: a token session can neither approve a new token nor request a certificate. A certificate renews itself through the API from a certificate session, so invoices are sent with the certificate.
- A key encrypted under an unknown password makes its certificate useless, and only a new request in Aplikacja Podatnika helps: after the download, decrypt the `.key` locally with the stored password before the request is sent.
