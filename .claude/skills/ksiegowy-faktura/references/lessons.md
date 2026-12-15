# Lessons

Raw lessons go here first; into SKILL.md only generalised, replacing older text. One line, dated. Not read in ordinary work.

- 2026-12-14: A KSeF token cannot be renewed without the owner (a token made in a token session waits for approval; a token session cannot request a certificate), while a KSeF certificate can renew itself through the API from a certificate session (enrolled successor checked on TEST), so the certificate path was chosen for issuing invoices without the owner.
- 2026-12-15: the first PROD key came out encrypted under a password other than the one in the secrets note (the clipboard was overwritten between the agent's copy and the owner's paste), so the certificate it got was useless: a token session cannot enroll a replacement, only a new request in Aplikacja Podatnika can. Before «Generuj»: hold the clipboard (`coop.py lock clipboard`), and compare the SHA-256 of both password fields, computed in the page, with the hash of the stored password; after the download decrypt the `.key` locally before sending the request.
