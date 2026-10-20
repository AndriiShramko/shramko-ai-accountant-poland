# WIP: JPK_V7M(3) generator

## Status
- [x] Official XSD + 3 imported schemas stored offline in rulebook/pl/schemas/JPK_V7M_3/ with catalog.json
- [x] Rulebook: marker rules (MF "stosowanie znaczników") + XSD name check in rulebook/pl/jpk_v7m_fields.yaml
- [x] shramko_ksiegowy/jpk_v7m.py: validate() with offline resolver
- [x] shramko_ksiegowy/jpk_v7m.py: build_jpk_v7m() (Naglowek, Podmiot1, Deklaracja, Ewidencja)
- [x] CLI (python -m shramko_ksiegowy.jpk_v7m) + examples/*.example.*
- [x] tests/test_jpk_v7m.py (synthetic month, control sums, negative control)
- [x] docs/jpk-v7m.md + examples/ + requirements.txt + README row
- [x] privacy scan clean, pushed to origin main (e108efc)

## Decisions
- Marker for foreign invoices (WNT, import of services): BFK when the foreign invoice is the document, DI (+WEW) when there is no invoice. Source: MF explanatory table
  https://ksef.podatki.gov.pl/media/vumdgkoe/jpk_vat-z-deklaracja-stosowanie-znacznikow.pdf (04.2026). This differs from the first brief ("DI for foreign documents").
- Customs documents of import of goods: DI (+ IMP on the purchase row).
