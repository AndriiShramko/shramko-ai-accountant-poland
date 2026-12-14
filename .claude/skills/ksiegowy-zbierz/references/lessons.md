# Уроки

Сырые уроки: сначала сюда, в SKILL.md только обобщённо и с вытеснением старого. Одна строка, дата, дословно. При обычной работе не читать.

- 2026-11-06: the skill described a KSeF client and adapters as if they ran; only the bank adapter and NBP exist in code.
- 2026-12-09: donations of the owner's open-source projects go to a fiscal host (Open Collective); the books see only the host's payouts to the owner, so the adapter fiscal_host_oc.py collects those and a monthly snapshot, never the donations themselves.
- 2026-12-14: the KSeF row said «no client yet: the owner exports»; the agent read it as permission to compute without KSeF, and a month was nearly filed while five purchase invoices (rail tickets, accommodation) existed only there. Owner: «как ты можешь дальше делать, если ты, Ксев, не открыл и не получил все оттуда?». Fixed in code (ksef_pull, presubmit, final close), not only in text; the agent pulls KSeF itself.
