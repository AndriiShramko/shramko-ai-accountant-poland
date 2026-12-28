"""The fiscal-host adapter (scripts/collect/fiscal_host_oc.py) on invented data: only the taxpayer's own paid expenses
become records, invoices and receipts get different kinds, payouts to others stay a count and a sum without names,
and the month's totals come from the paged transactions."""
import importlib.util
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location("fiscal_host_oc", ROOT / "scripts" / "collect" / "fiscal_host_oc.py")
oc = importlib.util.module_from_spec(spec)
spec.loader.exec_module(oc)

ACCOUNT = {"account": {"slug": "demo-project", "name": "Demo Project", "currency": "EUR", "isActive": True,
                       "host": {"slug": "opensource", "name": "Demo Fiscal Host"}, "hostFeePercent": 10,
                       "stats": {"balance": {"valueInCents": 50000, "currency": "EUR"}}}}
CREDITS = [{"createdAt": "2026-03-0%dT10:00:00Z" % (i + 1), "kind": "CONTRIBUTION",
            "amount": {"valueInCents": 1000, "currency": "EUR"}, "expense": None} for i in range(3)]
DEBITS = [
    {"createdAt": "2026-03-20T10:00:00Z", "kind": "EXPENSE", "amount": {"valueInCents": -32000, "currency": "USD"},
     "expense": {"legacyId": 11, "type": "INVOICE", "description": "Test work", "reference": "FV/TEST/3",
                 "amountV2": {"valueInCents": 30000, "currency": "EUR"}, "payee": {"slug": "taxpayer-demo"}}},
    {"createdAt": "2026-03-21T10:00:00Z", "kind": "EXPENSE", "amount": {"valueInCents": -20000, "currency": "EUR"},
     "expense": {"legacyId": 12, "type": "RECEIPT", "description": "Test device", "reference": None,
                 "amountV2": {"valueInCents": 20000, "currency": "EUR"}, "payee": {"slug": "taxpayer-demo"}}},
    {"createdAt": "2026-03-22T10:00:00Z", "kind": "EXPENSE", "amount": {"valueInCents": -2000, "currency": "EUR"},
     "expense": {"legacyId": 13, "type": "INVOICE", "description": "Bounty", "reference": None,
                 "amountV2": {"valueInCents": 2000, "currency": "EUR"}, "payee": {"slug": "someone-else"}}},
]


def fake_fetch(page_size_seen):
    def fetch(query, v):
        if "account(slug" in query:
            return ACCOUNT
        rows = CREDITS if v["type"] == "CREDIT" else DEBITS
        page_size_seen.append(v["limit"])
        lo = v["offset"]
        return {"transactions": {"totalCount": len(rows), "nodes": rows[lo:lo + 2]}}   # pages of 2
    return fetch


def test_only_the_taxpayers_paid_expenses_become_records(monkeypatch):
    seen = []
    res = oc.collect("demo-project", "taxpayer-demo", "2026-03", fake_fetch(seen))
    kinds = [(r["id"], r["kind"]) for r in res["records"]]
    assert kinds == [("oc-demo-project-11", "sales_invoice_fiscal_host"), ("oc-demo-project-12", "reimbursement_fiscal_host")]
    inv = res["records"][0]
    assert inv["currency"] == "EUR" and inv["gross"] == "300.00" and inv["number"] == "FV/TEST/3"
    assert inv["country"] == "US" and inv["counterparty"] == "Demo Fiscal Host"
    assert "320.00 USD" in inv["notes"] and "do not book twice" in inv["notes"]
    assert res["records"][1]["number"] == "OC-12" and "the review decides whether it enters the books" in res["records"][1]["notes"]


def test_payouts_to_others_are_counted_without_names():
    res = oc.collect("demo-project", "taxpayer-demo", "2026-03", fake_fetch([]))
    out = res["snapshot"]["month_out"]
    assert out == {"count": 3, "to_taxpayer": 2, "to_others_count": 1, "to_others_sum": "20.00"}
    assert "someone-else" not in repr(res) and "Bounty" not in repr(res)


def test_month_totals_follow_all_pages_and_the_snapshot_says_money_is_not_revenue():
    res = oc.collect("demo-project", "taxpayer-demo", "2026-03", fake_fetch([]))
    s = res["snapshot"]
    assert s["month_in"] == {"count": 3, "sum": "30.00"}
    assert s["balance_now"] == "500.00" and s["host_fee_percent"] == 10
    assert "a question for the accountant" in s["note"]                   # the adapter does not say how the money is taxed


def test_month_bounds_and_an_unknown_collective():
    assert oc.month_bounds("2026-02") == ("2026-02-01T00:00:00Z", "2026-02-28T23:59:59Z")
    try:
        oc.collect("missing", "x", "2026-03", lambda q, v: {"account": None})
        assert False, "an unknown collective must fail"
    except RuntimeError:
        pass
