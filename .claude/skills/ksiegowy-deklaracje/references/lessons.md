# Уроки

Сырые уроки: сначала сюда, в SKILL.md только обобщённо и с вытеснением старого. Одна строка, дата, дословно. При обычной работе не читать.

- 2026-11-06: a note «confirm with the accountant before skipping VAT-UE» stayed after VAT art. 100 ust. 3 settled the matter. Caveats go when the primary text is read.
- 2026-12-14: e-Urząd Skarbowy keeps one session per browser: a second tab, or clicking a menu link found before the menu expanded, logged the owner out and cost him a second login. Work in one tab, re-read refs after every menu change.
- 2026-12-14: e-Urząd Skarbowy does not show the content of a JPK_V7M filed by a bureau (only date, period, office). P_62 of the previous month, which becomes P_39, must come from the bureau's XML or UPO; ask for it before taking over a month, not on the deadline.
- 2026-12-14: PIT advances have no declaration, so e-US shows a month only after a payment lands («Zaliczka na podatek» paired with «Wpłata»). A missing month in Rozliczenia PIT means unpaid, and «Nie masz zaległości» in Raport podatnika does not prove the opposite.
- 2026-12-14: ePłatnik DRA by hand: Dokumenty → Dodaj dokument → ZUS DRA → «Utwórz dokument ręcznie»; the form sits in a frame, fill it, Sprawdź, then Zapisz; the session lasts 15 minutes. A first attempt that broke off left an empty draft (status «Brak») in Dokumenty robocze: delete it, so exactly one DRA per period waits for Zatwierdź and the owner's signature.
- 2026-12-14: the field map put art. 28b services to EU businesses in VAT-UE part C. On VAT-UE(5) (Dz.U. 2020 poz. 1138) C is goods supplied, D goods acquired, E services. Found by re-checking a letter against the form; map fixed, regression test.
- 2026-12-14: e-Urząd Skarbowy «Historia deklaracji» lists filed forms with dates but no amounts, so it cannot give the previous P_62. Ask the former accountant for the XML with UPO and set a reply date a working day before filing; without it file with P_39 = 0 and `vat_carryover_source: assumed 0: <reason>`, and correct later (an extra carry-over only reduces tax). The same list shows whether anyone else already filed the period: check it before filing to avoid a duplicate.
