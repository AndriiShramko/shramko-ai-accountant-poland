"""Collect adapter: a collective at a fiscal host on Open Collective (donations held by the host, not by the taxpayer).

Why it exists: donations to an open-source project of the taxpayer can be held by a fiscal host: Open Source
Europe (the Belgian ASBL with slug `europe`, formerly Open Collective Europe), Open Source Collective (US), ...
Money at the host is not the taxpayer's revenue; the books only see what the host pays to the taxpayer. This
adapter collects exactly that, plus a monthly snapshot that shows the rest stayed at the host.

Output, for one month (`--month YYYY-MM`), in `--out` (the month folder of the ledger):
  fiscal_host.<slug>.json  {"snapshot": {...}, "records": [...]}
    snapshot  host, currency, the current balance, the month's incoming and outgoing totals and counts,
              payouts to others as a count and a sum only (no names: they are not the taxpayer's business)
    records   one per expense PAID in the month whose payee is the taxpayer's own account (`--payee`), in the
              schema of register.collect.json (amounts are strings in the document currency):
                kind "sales_invoice_fiscal_host"   an INVOICE expense: the taxpayer's own sales invoice to the host;
                                                   the legal document is that invoice (KSeF, sales register), this
                                                   record carries the payout date and links it (`duplicate_of` later)
                kind "reimbursement_fiscal_host"   a RECEIPT expense: a purchase made for the collective and refunded;
                                                   outside the books by default (/ksiegowy-klasyfikuj, review)
Nothing is classified here.

Data: the public GraphQL API v2. No token is needed for public collectives; a token raises the low anonymous rate
limit. Token sources (first that works), never printed:
  --token-env NAME                         environment variable holding a personal token
  --secrets-md FILE --match TEXT           a private Markdown note; the first `backticked` value on a line with TEXT

Usage:
  python scripts/collect/fiscal_host_oc.py --slug <collective> --payee <taxpayer's account slug> --month 2026-12 \\
      --out <ledger>/<YYYY>/<MM> [--host-country US]
"""
import argparse
import calendar
import json
import os
import re
import sys
import urllib.error
import urllib.request
from decimal import Decimal
from pathlib import Path

API = "https://api.opencollective.com/graphql/v2"
PAGE = 500
# Country of the hosts the taxpayer is likely to use (the API does not return it). Others: --host-country.
# europe = Open Source Europe ASBL, VAT BE0680493996 (VIES valid 09.12.2026); opensource = Open Source Collective (US).
HOST_COUNTRY = {"opensource": "US", "europe": "BE"}

Q_ACCOUNT = """query($slug:String!){ account(slug:$slug){ slug name currency isActive
  ... on AccountWithHost { host { slug name } hostFeePercent }
  stats { balance { valueInCents currency } } } }"""
Q_TX = """query($slug:String!,$from:DateTime,$to:DateTime,$limit:Int,$offset:Int,$type:TransactionType,$kind:[TransactionKind]){
  transactions(account:{slug:$slug}, limit:$limit, offset:$offset, type:$type, kind:$kind, dateFrom:$from, dateTo:$to) {
    totalCount nodes { createdAt kind amount { valueInCents currency }
      expense { legacyId type description reference amountV2 { valueInCents currency } payee { slug } } } } }"""


def token_from(args):
    if args.token_env and os.environ.get(args.token_env):
        return os.environ[args.token_env]
    if args.secrets_md and args.match:
        for line in Path(args.secrets_md).read_text(encoding="utf-8").splitlines():
            if args.match in line:
                found = re.findall(r"`([^`]+)`", line)
                if found:
                    return found[0]
    return None


def make_fetch(token=None, api=API, timeout=30):
    def fetch(query, variables):
        headers = {"Content-Type": "application/json", "User-Agent": "shramko-ksiegowy-collect/1"}
        if token:
            headers["Personal-Token"] = token
        req = urllib.request.Request(api, data=json.dumps({"query": query, "variables": variables}).encode(),
                                     headers=headers, method="POST")
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
                out = json.loads(r.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            raise RuntimeError(f"Open Collective HTTP {e.code}") from None
        if out.get("errors"):
            raise RuntimeError("Open Collective: " + "; ".join(str(x.get("message", ""))[:160] for x in out["errors"]))
        return out["data"]
    return fetch


def month_bounds(month):
    y, m = (int(x) for x in month.split("-"))
    last = calendar.monthrange(y, m)[1]
    return f"{y:04d}-{m:02d}-01T00:00:00Z", f"{y:04d}-{m:02d}-{last:02d}T23:59:59Z"


def money(cents):
    return str((Decimal(abs(int(cents or 0))) / 100).quantize(Decimal("0.01")))


def all_tx(fetch, slug, frm, to, type_, kinds):
    nodes, offset = [], 0
    while True:
        d = fetch(Q_TX, {"slug": slug, "from": frm, "to": to, "limit": PAGE, "offset": offset, "type": type_, "kind": kinds})
        page = d["transactions"]["nodes"] or []
        nodes.extend(page)
        offset += len(page)
        if not page or offset >= int(d["transactions"]["totalCount"] or 0):
            return nodes


def collect(slug, payee, month, fetch, host_country=None):
    acc = fetch(Q_ACCOUNT, {"slug": slug})["account"]
    if acc is None:
        raise RuntimeError(f"no collective {slug!r}")
    host = acc.get("host") or {}
    country = host_country or HOST_COUNTRY.get(host.get("slug") or "", "")
    frm, to = month_bounds(month)
    credits = all_tx(fetch, slug, frm, to, "CREDIT", ["CONTRIBUTION", "ADDED_FUNDS"])
    payouts = all_tx(fetch, slug, frm, to, "DEBIT", ["EXPENSE"])
    records, others_n, others_cents = [], 0, 0
    for t in payouts:
        e = t.get("expense") or {}
        if (e.get("payee") or {}).get("slug") != payee:
            others_n += 1
            others_cents += abs(int((t.get("amount") or {}).get("valueInCents") or 0))
            continue
        doc = e.get("amountV2") or t.get("amount") or {}
        paid = (t.get("amount") or {})
        kind = "sales_invoice_fiscal_host" if e.get("type") == "INVOICE" else "reimbursement_fiscal_host"
        lid = e.get("legacyId")
        records.append({
            "id": f"oc-{slug}-{lid}", "kind": kind,
            "counterparty": host.get("name") or host.get("slug") or "", "country": country, "tax_id": "",
            "number": e.get("reference") or f"OC-{lid}",
            "issue_date": "", "sale_date": "",
            "currency": doc.get("currency") or acc.get("currency") or "",
            "net": money(doc.get("valueInCents")), "vat_rate": "", "vat": "", "gross": money(doc.get("valueInCents")),
            "ksef": "", "source": f"https://opencollective.com/{slug}/expenses/{lid}",
            "notes": (f"paid {str(t.get('createdAt') or '')[:10]} by the fiscal host: {money(paid.get('valueInCents'))} "
                      f"{paid.get('currency') or ''}; expense: {str(e.get('description') or '')[:120]}. "
                      + ("The legal document is the taxpayer's own sales invoice (KSeF): link it, do not book twice."
                         if kind == "sales_invoice_fiscal_host" else
                         "A purchase for the collective, refunded: outside the books by default, review confirms.")),
        })
    snapshot = {
        "slug": slug, "month": month, "host": {"slug": host.get("slug"), "name": host.get("name"), "country": country},
        "active": bool(acc.get("isActive")), "currency": acc.get("currency"), "host_fee_percent": acc.get("hostFeePercent"),
        "balance_now": money(((acc.get("stats") or {}).get("balance") or {}).get("valueInCents")),
        "month_in": {"count": len(credits), "sum": money(sum(abs(int((c.get("amount") or {}).get("valueInCents") or 0)) for c in credits))},
        "month_out": {"count": len(payouts), "to_taxpayer": len(records), "to_others_count": others_n, "to_others_sum": money(others_cents)},
        "note": "Money at the fiscal host is not the taxpayer's revenue; only the records below concern the books.",
    }
    return {"snapshot": snapshot, "records": records}


def main(argv=None):
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser()
    ap.add_argument("--slug", required=True)
    ap.add_argument("--payee", required=True, help="the taxpayer's own Open Collective account slug")
    ap.add_argument("--month", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--host-country")
    ap.add_argument("--token-env")
    ap.add_argument("--secrets-md")
    ap.add_argument("--match")
    args = ap.parse_args(argv)
    if not re.fullmatch(r"\d{4}-\d{2}", args.month):
        ap.error("--month YYYY-MM")
    result = collect(args.slug, args.payee, args.month, make_fetch(token_from(args)), args.host_country)
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    path = out / f"fiscal_host.{args.slug}.json"
    path.write_text(json.dumps(result, ensure_ascii=False, indent=1), encoding="utf-8")
    s = result["snapshot"]
    print(f"written: {path.name}; month in {s['month_in']['count']}, out {s['month_out']['count']}, "
          f"records for the books {len(result['records'])}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
