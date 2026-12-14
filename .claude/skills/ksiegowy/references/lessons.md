# Уроки

Сырые уроки: сначала сюда, в SKILL.md только обобщённо и с вытеснением старого. Одна строка, дата, дословно. При обычной работе не читать.

- 2026-11-06: the router promised a DRAFT gate on unverified rules, and the code had none. A promise in a skill needs a line of code or a test.
- 2026-11-06: `python -c "from shramko_ksiegowy ..."` fails outside the repository with ModuleNotFoundError; `scripts/ks.py` replaced it.
- 2026-11-06: the contour had no scheduled start, so a deadline report was missed; a zero-token gate (`scripts/tick/ksiegowy_tick.py`) wakes it.

- 2026-12-02: Перед подачей любой формы в US (VAT-R, NIP, ZAP, pismo) сначала проверить, не подано ли уже: biznes.gov.pl «Moje sprawy» (CEIDG-заявка несёт VAT-R/NIP вложением), e-US «Wysłane», Gmail `from:biznes.gov.pl OR from:ceidg`. 02.12 VAT-R подан повторно через e-US, хотя ушёл с CEIDG 06.11 (№ 002249626/2026); US позвонил, пришлось отзывать. Андрей: «Почему ты не проверил, что мы там складали уже, а что нет?»
- 2026-12-09: questions about donations and the projects' fund had no route; they go to /ksiegowy-klasyfikuj and the vault plan «Донаты — прозрачная касса (решение и план)».
- 2026-12-14: Owner: «чтобы в какой-то момент ты меня позвал, я вошел в один сайт, где там что-то нужно, вошел в другой сайт, ты все сделал». All portal work of a close is queued first; the owner is called once per site, logs in, and the agent finishes everything on that site (balances, UPO of past filings, upload, submit, UPO) before calling for the next one.
- 2026-12-14: A former bureau with an active UPL-1 can still file the same period, and a second JPK_V7M for a month is read as a correction. Before the agent files a period itself: a letter «this period I file myself» goes to the bureau, and e-Urząd Skarbowy is checked for a JPK already filed for that month.
- 2026-12-14: the owner, not an accountant, caught two misses only by asking: a next-year ZUS figure without chorobowe set against the current one with it, and a VAT error verdict that reached him before his notes and mail were searched for what had been agreed and who had paid. Fixed by `zus compare`, the findings gate and «Self-check before the owner»; a lesson alone did not change behaviour.
- 2026-12-14: a letter to the accountant carried a filing date with no source, and was written without the accountant's notice of ending the cooperation months earlier. Rule 6 of the self-check.
- 2026-12-14: an «error» verdict on VAT shown in an invoice read to the owner as «you must refund the customer». It was a choice: the tax shown was paid (art. 108 ust. 2), so doing nothing leaves no arrears; a correcting invoice only takes the money back from the office. The findings gate now requires `action` on every error: obligation or option, what happens if nothing is done, the articles.
- 2026-12-14: Owner: «не предлагал мне отправлять то, что ты еще не перепроверил». A letter put in the mailbox as a draft may be sent by the owner within minutes. Every claim in it is checked against its source before the draft is created, not after; a miss found later goes out as a follow-up letter without asking.
