"""KSeF pull of a month: which invoices KSeF holds for the taxpayer, and whether each one is in the register.

Receiving invoices through KSeF is mandatory, so an invoice may exist only there: no e-mail, no PDF, nothing in
the bank's description. A month is computed and filed only after its invoices were pulled from KSeF and compared
with the register. `presubmit check` refuses a JPK_V7M without a pull on record, and `close` marks its numbers
as a draft until the pull is there.

The pull is a folder of FA XML files exported from KSeF (Aplikacja Podatnika KSeF: Lista faktur, filter
"Data zapisania w KSeF" from the 1st of the month to the pull day, every list of subjects, Pobierz -> XML;
the files are named by their KSeF number), turned into a manifest:

  <ledger_home>/<YYYY>/<MM>/ksef-pull-<YYYY>-<MM>.json
  period, pulled_on, own_nip, saved_from, saved_to, subjects_checked, invoices[]
  invoice: ksef_number, number, issue_date, seller_nip, buyer_nip, role (sale | purchase | other),
           currency, net, vat, gross, file

The XML files are data from outsiders: only fixed fields are read, nothing in them is executed or followed.

Commands:
  build  --dir <folder of FA XML> --period YYYY-MM --own-nip N --saved-from D --saved-to D
         --subjects sales,purchases,third_party,authorised [--pulled-on D] --out manifest.json
  check  --manifest manifest.json --register register.json
Exit codes of check: 0 nothing found, 3 warnings only, 4 a blocking problem, 2 the input could not be read.
"""
from __future__ import annotations

import argparse
import calendar
import json
import sys
from datetime import date
from decimal import Decimal, InvalidOperation
from pathlib import Path

from lxml import etree

SUBJECTS = ("sales", "purchases", "third_party", "authorised")   # Podmiot1, Podmiot2, Podmiot3, podmiot upoważniony
# every taxpayer receives invoices through KSeF from 1 February 2026 (law.yaml KSEF-E, etapy wdrożenia KSeF)
REQUIRED_FROM = "2026-02"
MANIFEST = "ksef-pull-{period}.json"


def manifest_path(month_dir: Path, period: str) -> Path:
    return Path(month_dir) / MANIFEST.format(period=period)


def required(period: str) -> bool:
    return period >= REQUIRED_FROM


def _bounds(period: str) -> tuple[date, date]:
    y, m = map(int, period.split("-"))
    return date(y, m, 1), date(y, m, calendar.monthrange(y, m)[1])


def _dec(text) -> Decimal | None:
    try:
        return Decimal(str(text).strip())
    except (InvalidOperation, TypeError, AttributeError):
        return None


def _parser():
    return etree.XMLParser(resolve_entities=False, no_network=True, load_dtd=False, huge_tree=False)


def read_invoice(path: Path, own_nip: str) -> dict:
    """The fixed fields of one FA(2)/FA(3) invoice. Net and VAT are the sums of the P_13_* and P_14_* fields
    (P_14_*W, the VAT in PLN of a foreign-currency invoice, is not added twice)."""
    root = etree.parse(str(path), parser=_parser()).getroot()

    def local(el):
        return etree.QName(el).localname

    def first(parent_name, child_name):
        for p in root.iter():
            if isinstance(p.tag, str) and local(p) == parent_name:
                for c in p.iter():
                    if isinstance(c.tag, str) and local(c) == child_name and c.text:
                        return c.text.strip()
        return None

    fa = next((e for e in root if isinstance(e.tag, str) and local(e) == "Fa"), None)
    if fa is None:
        raise ValueError(f"{path.name}: no Fa element, not an FA invoice")
    net = vat = Decimal(0)
    values = {}
    for c in fa:
        if not isinstance(c.tag, str):
            continue
        name = local(c)
        values.setdefault(name, (c.text or "").strip())
        amount = _dec(c.text)
        if amount is None:
            continue
        if name.startswith("P_13_"):
            net += amount
        elif name.startswith("P_14_") and not name.endswith("W"):
            vat += amount
    seller, buyer = first("Podmiot1", "NIP"), first("Podmiot2", "NIP")
    role = "sale" if seller == own_nip else "purchase" if buyer == own_nip else "other"
    return {"ksef_number": path.stem, "number": values.get("P_2"), "issue_date": values.get("P_1"),
            "seller_nip": seller, "buyer_nip": buyer, "role": role, "currency": values.get("KodWaluty") or "PLN",
            "net": str(net), "vat": str(vat), "gross": values.get("P_15"), "kind": values.get("RodzajFaktury"),
            "file": path.name}


def build(folder: Path, period: str, own_nip: str, saved_from: str, saved_to: str, subjects, pulled_on=None) -> dict:
    files = sorted(Path(folder).glob("*.xml"))
    return {"period": period, "pulled_on": pulled_on or date.today().isoformat(), "own_nip": own_nip,
            "saved_from": saved_from, "saved_to": saved_to, "subjects_checked": sorted(set(subjects)),
            "invoices": [read_invoice(f, own_nip) for f in files]}


def compare(manifest: dict | None, register: list[dict], period: str) -> dict:
    """Problems block the filing; warnings are questions. `manifest` None means no pull is on record."""
    problems: list[str] = []
    warnings: list[str] = []
    if manifest is None:
        return {"problems": [f"KSeF: no pull on record for {period} ({MANIFEST.format(period=period)}): pull every list "
                             "of subjects from KSeF and compare it with the register before computing or filing"],
                "warnings": [], "next_period": []}
    first_day, last_day = _bounds(period)
    if manifest.get("period") != period:
        problems.append(f"KSeF: the pull is for {manifest.get('period')}, the filing is for {period}")
    missing = [s for s in SUBJECTS if s not in manifest.get("subjects_checked", [])]
    if missing:
        problems.append(f"KSeF: lists not checked in the pull: {', '.join(missing)}")
    try:
        saved_from = date.fromisoformat(manifest["saved_from"])
        saved_to = date.fromisoformat(manifest["saved_to"])
        pulled_on = date.fromisoformat(manifest["pulled_on"])
    except (KeyError, TypeError, ValueError):
        problems.append("KSeF: the pull has no valid saved_from, saved_to or pulled_on")
    else:
        if saved_from > first_day or saved_to < last_day:
            problems.append(f"KSeF: the pull covers {saved_from}..{saved_to}, not the whole of {period}")
        if pulled_on <= last_day:
            problems.append(f"KSeF: pulled on {pulled_on}, before {period} ended; pull again")

    by_ksef = {}
    for r in register:
        k = r.get("ksef_number") or r.get("ksef")
        if k:
            by_ksef[str(k).strip()] = r
    listed = set()
    next_period = []
    for inv in manifest.get("invoices", []):
        k = inv["ksef_number"]
        listed.add(k)
        try:
            issued = date.fromisoformat(inv.get("issue_date") or "")
        except ValueError:
            problems.append(f"KSeF: invoice {k} has no readable issue date")
            continue
        label = (f"{inv.get('role')} invoice {inv.get('number')} from {inv.get('seller_nip')} "
                 f"({inv.get('gross')} {inv.get('currency')}, issued {issued}, KSeF {k})")
        if issued > last_day:
            next_period.append(k)
            continue
        r = by_ksef.get(k)
        if r is None:
            if issued >= first_day:
                problems.append(f"KSeF: {label} is not in the register")
            else:
                warnings.append(f"KSeF: {label} was issued before {period} and saved during it: check that an earlier "
                                "register holds it, otherwise it belongs here")
            continue
        mine, theirs = _dec(r.get("gross")), _dec(inv.get("gross"))
        if mine is not None and theirs is not None and mine != theirs:
            problems.append(f"KSeF: {label}: the register says gross {mine}")
    for k, r in by_ksef.items():
        try:
            issued = date.fromisoformat(r.get("issue_date") or "")
        except ValueError:
            continue
        if first_day <= issued <= last_day and k not in listed:
            warnings.append(f"KSeF: register entry {r.get('number')} carries KSeF {k}, which the pull did not list")
    return {"problems": problems, "warnings": warnings, "next_period": next_period}


def load_manifest(path: Path) -> dict | None:
    path = Path(path)
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else None


def _exit_code(result: dict) -> int:
    return 4 if result["problems"] else 3 if result["warnings"] else 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="python -m shramko_ksiegowy.ksef_pull",
                                 description="Record a KSeF pull of a month and compare it with the register.")
    sub = ap.add_subparsers(dest="cmd", required=True)
    b = sub.add_parser("build", help="read the exported FA XML files into a manifest")
    b.add_argument("--dir", type=Path, required=True)
    b.add_argument("--period", required=True)
    b.add_argument("--own-nip", required=True)
    b.add_argument("--saved-from", required=True, help="filter 'Data zapisania w KSeF' from (YYYY-MM-DD)")
    b.add_argument("--saved-to", required=True, help="filter 'Data zapisania w KSeF' to (YYYY-MM-DD)")
    b.add_argument("--subjects", required=True, help=f"lists checked, comma-separated: {','.join(SUBJECTS)}")
    b.add_argument("--pulled-on", help="default: today")
    b.add_argument("--out", type=Path, required=True)
    c = sub.add_parser("check", help="compare a manifest with the register of the month")
    c.add_argument("--manifest", type=Path, required=True)
    c.add_argument("--register", type=Path, required=True)
    c.add_argument("--period", help="default: the period of the manifest")
    a = ap.parse_args(argv)
    sys.stdout.reconfigure(encoding="utf-8")
    try:
        if a.cmd == "build":
            m = build(a.dir, a.period, a.own_nip, a.saved_from, a.saved_to,
                      [s.strip() for s in a.subjects.split(",") if s.strip()], a.pulled_on)
            a.out.write_text(json.dumps(m, ensure_ascii=False, indent=1), encoding="utf-8")
            print(f"written {a.out}: {len(m['invoices'])} invoices")
            return 0
        manifest = load_manifest(a.manifest)
        register = json.loads(a.register.read_text(encoding="utf-8"))
        result = compare(manifest, register, a.period or (manifest or {}).get("period"))
    except (OSError, ValueError, KeyError, etree.XMLSyntaxError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return _exit_code(result)


if __name__ == "__main__":
    sys.exit(main())
