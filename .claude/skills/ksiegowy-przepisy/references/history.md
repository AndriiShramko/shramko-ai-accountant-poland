# Earlier text of SKILL.md, moved here word for word

Where it differs from SKILL.md, SKILL.md is right.

Дословно строки, которых нет в новом SKILL.md. При обычной работе не читать; часть строк заменена исправленным текстом по первоисточнику.

description: Keep the AI accountant's knowledge current — triage what the daily detector found in official Polish sources (ELI Dz.U./M.P., ZUS, podatki.gov.pl, KSeF, JPK), decide if a rate, threshold, deadline, formula or field changed, and propose a sourced rulebook entry with a test. Use weekly and for «что нового в законах», «zmiany w przepisach», «обнови правила», «law changed».
version: 0.2.0
# /ksiegowy-przepisy — the rulebook never goes stale
## Two layers
1. **Detector** — `scripts/watch/detect_changes.py` (no model, zero tokens), daily 07:00 via Windows Task Scheduler (task `ShramkoAIAccountant-Watch`, "run when available"). Sources: `rulebook/pl/watch_sources.yaml`. Output: `<ledger_home>/watch/changes-YYYY-MM-DD.json`, `state.json`, `heartbeat.json`.
2. **Triage** (this skill) — weekly, or when a changes file appears. Sonnet (medium) reads only the new items.
## Triage steps
1. For each new item: is it about PIT, VAT/JPK, KSeF, ZUS/health, Ordynacja (deadlines, interest), minimum wage, average wage, exchange-rate rules? Unrelated → ignore with one line in the log.
2. Related → open the primary text (ELI PDF/HTML, zus.pl, podatki.gov.pl). Note: act, article, value, effective date, status (law / draft).
3. Does it change a **number, threshold, deadline, formula or JPK field** the engine uses? Only then call Opus (high) to assess the impact on calculations and filings.
4. Write a **proposal** in `rulebook/proposals/<date>-<topic>.yaml`: new entry with `effective_from`, `source`, `status: proposed`, `supersedes`, plus a synthetic test case. Drafts of laws → `watch_items.yaml` with the expected date, not the rulebook.
5. The owner or reviewer approves → entry moves into `rulebook/pl/<year>.yaml` (append, never edit in place), status `verified`, test added, changelog line.
6. Any `proposed/stale/unverified` entry used by a month blocks `/ksiegowy-zamknij --final` for that month.
## Deadlines that must match the owner's calendar
Keep these facts current (a change becomes a proposal, see the steps above):
- 20th: ZUS (social and health) and the PIT advance for the previous month; shifted to the next working day when it falls on a weekend or a public holiday (Ordynacja art. 12 §5).
- 25th: JPK_V7M, the VAT payment and VAT-UE for the previous month; same shift rule.
- The agreed day: documents to the accountant (an internal deadline from the accountant's terms).
- RWS (wakacje składkowe): applied for in the month before the free month, by its last day.
- PIT-36: 30 April. Health annual reconciliation: 20 May (verify each year). Mały ZUS Plus: DRA by 20 February (verify each year).
- JPK_PKPiR start: disputed in secondary sources (2026 or 2027); verify on podatki.gov.pl.
- Minimum wage 2026: 4 806 zł (secondary sources, Dz.U. item 1242; verify the text).
## Calendar of known yearly changes
Minimum wage (proposal 15.06, decision 15.09), forecast average wage (budget act), GUS Q4 wage (February), health minimum (from 1 February), interest rate (NBP lombard), Mały ZUS Plus limits, KSeF schedule, JPK_PKPIR start, 2027 PIT scale draft.
## Health of the watcher
Heartbeat older than 36 h → `/ksiegowy` raises a flag; a source that errors 3 runs in a row → fix its URL in `watch_sources.yaml` (research note lists alternatives).
