"""Check a JPK_V7M file right before the owner signs it.

The generator already validates the XSD and the internal sums (`jpk_v7m.consistency_issues`).
A file can pass both and still be the wrong file: built from an older close, for another
month, as a first filing when one with a UPO already exists, or empty while the books have
invoices. This command reads the file back and compares it with the engine and the ledger:

  1. XSD and internal sums (jpk_v7m.validate, jpk_v7m.consistency_issues).
  2. Period: Rok/Miesiac of the file equal the period of the close.
  3. Read-back: every numeric P_ field of the Deklaracja equals the same field of the close
     (`vat` in close.json); a field present on one side only must be zero.
  4. Empty file: no SprzedazWiersz and no ZakupWiersz while the close has sales or purchases.
  5. Purpose: CelZlozenia 1 while the ledger already holds a JPK_V7M with a UPO for the period
     is refused (a second original is read as a correction); CelZlozenia 2 with no filing on
     record is a warning.
  6. Changes against the previous filed file, when it is given (a list, not a verdict).
  7. KSeF: from the start of mandatory receiving, the month's invoices must have been pulled from KSeF and every
     one of them found in the register (`ksef_pull.compare`); no pull on record blocks the filing.
  8. The SHA-256 of the checked file goes into the report. `same` compares the file that is
     about to be submitted with that hash, so the owner signs exactly the file that was checked.

Exit codes: 0 nothing found; 3 warnings only; 4 a blocking problem (do not submit);
2 the input could not be read.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
from decimal import Decimal, InvalidOperation
from pathlib import Path

from lxml import etree

from . import jpk_v7m, ksef_pull

TEXT_FIELDS = {"P_ORDZU", "P_61"}


def _num(text) -> Decimal | None:
    try:
        return Decimal(str(text))
    except (InvalidOperation, TypeError):
        return None


def _q(name: str) -> str:
    return f"{{{jpk_v7m.NS}}}{name}"


def read_back(xml_bytes: bytes) -> dict:
    """The parts of a JPK_V7M file this check needs: purpose, period, P_ fields, row counts."""
    root = etree.fromstring(xml_bytes, parser=jpk_v7m._xml_parser())
    head = root.find(_q("Naglowek"))
    pos = root.find(f"{_q('Deklaracja')}/{_q('PozycjeSzczegolowe')}")
    fields = {} if pos is None else {etree.QName(c).localname: c.text for c in pos}
    return {
        "purpose": int(head.findtext(_q("CelZlozenia"))),
        "period": f"{int(head.findtext(_q('Rok'))):04d}-{int(head.findtext(_q('Miesiac'))):02d}",
        "fields": fields,
        "sales_rows": len(root.findall(f"{_q('Ewidencja')}/{_q('SprzedazWiersz')}")),
        "purchase_rows": len(root.findall(f"{_q('Ewidencja')}/{_q('ZakupWiersz')}")),
    }


def _numeric(fields: dict) -> dict:
    out = {}
    for k, v in fields.items():
        if k.startswith("P_") and k not in TEXT_FIELDS and _num(v) is not None:
            out[k] = _num(v)
    return out


def check(xml_bytes: bytes, close_result: dict, filings: list[dict], previous_xml: bytes | None = None,
          ksef_result: dict | None = None) -> dict:
    """Return {problems, warnings, changes, sha256, purpose, period}; problems block the submission.
    `ksef_result` is `ksef_pull.compare` for the period; the command line always supplies it."""
    problems: list[str] = [f"XSD: {e}" for e in jpk_v7m.validate(xml_bytes)]
    warnings: list[str] = []
    if problems:
        return {"problems": problems, "warnings": warnings, "changes": [],
                "sha256": hashlib.sha256(xml_bytes).hexdigest(), "purpose": None, "period": None}
    problems += [f"sums: {i}" for i in jpk_v7m.consistency_issues(xml_bytes)]
    got = read_back(xml_bytes)

    if got["period"] != close_result.get("period"):
        problems.append(f"period: the file is for {got['period']}, the close is for {close_result.get('period')}")

    mine, engine = _numeric(got["fields"]), _numeric(close_result.get("vat", {}))
    if "P_37" not in engine:                     # the generator adds the total base as the XSD defines it
        engine["P_37"] = sum((engine[p] for p in jpk_v7m.P37_BASES if p in engine), Decimal(0))
    for name in sorted(set(mine) | set(engine), key=lambda n: (len(n), n)):
        a, b = mine.get(name, Decimal(0)), engine.get(name, Decimal(0))
        if a != b:
            problems.append(f"read-back: {name} is {a} in the file and {b} in the close")

    jpk_input = close_result.get("jpk_input") or {}
    if got["sales_rows"] == 0 and got["purchase_rows"] == 0 and (jpk_input.get("sales") or jpk_input.get("purchases")):
        problems.append("empty file: no sales or purchase rows, but the close has documents")

    filed = [f for f in filings if f.get("form") == "JPK_V7M" and f.get("upo")]
    if got["purpose"] == 1 and filed:
        last = filed[-1]
        problems.append(f"purpose: JPK_V7M for {got['period']} already has a UPO ({last.get('submitted_on')}); "
                        "a second original is read as a correction, so file CelZlozenia 2 with P_ORDZU")
    if got["purpose"] == 2 and not filed:
        warnings.append("purpose: a correction, but the ledger holds no filed JPK_V7M for this period "
                        "(filed by someone else? check e-Urząd Skarbowy)")

    if ksef_result is not None:
        problems += ksef_result["problems"]
        warnings += ksef_result["warnings"]

    changes = []
    if previous_xml is not None:
        before = _numeric(read_back(previous_xml)["fields"])
        for name in sorted(set(before) | set(mine), key=lambda n: (len(n), n)):
            a, b = before.get(name, Decimal(0)), mine.get(name, Decimal(0))
            if a != b:
                changes.append({"field": name, "filed": str(a), "now": str(b)})
        if got["purpose"] == 2 and not changes:
            warnings.append("changes: the correction changes no P_ field against the filed file")

    return {"problems": problems, "warnings": warnings, "changes": changes,
            "sha256": hashlib.sha256(xml_bytes).hexdigest(), "purpose": got["purpose"], "period": got["period"]}


def same_file(xml_bytes: bytes, report: dict) -> bool:
    return hashlib.sha256(xml_bytes).hexdigest() == report.get("sha256")


def _exit_code(result: dict) -> int:
    return 4 if result["problems"] else 3 if result["warnings"] else 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="python -m shramko_ksiegowy.presubmit",
                                 description="Check a JPK_V7M file against the close and the ledger before signing.")
    sub = ap.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("check", help="read the file back and compare it with the close and the filings")
    c.add_argument("--xml", type=Path, required=True)
    c.add_argument("--period", help="YYYY-MM; with the ledger, the close and the filings come from it")
    c.add_argument("--home", help="ledger home (default: SHRAMKO_LEDGER_HOME or the config)")
    c.add_argument("--close", type=Path, help="close.json instead of the ledger")
    c.add_argument("--filings", type=Path, help="JSON list of filings instead of the ledger")
    c.add_argument("--previous", type=Path, help="the JPK_V7M filed before, to list what changes")
    c.add_argument("--ksef-pull", type=Path, help="with --close: the KSeF pull manifest of the period (ksef_pull build)")
    c.add_argument("--register", type=Path, help="with --close: the register JSON of the period")
    c.add_argument("--out", type=Path, help="write the report here (the hash is needed by `same`)")
    s = sub.add_parser("same", help="is this the file that was checked?")
    s.add_argument("--xml", type=Path, required=True)
    s.add_argument("--report", type=Path, required=True)
    a = ap.parse_args(argv)

    try:
        xml = a.xml.read_bytes()
        if a.cmd == "same":
            ok = same_file(xml, json.loads(a.report.read_text(encoding="utf-8")))
            print("same file as checked" if ok else "DIFFERENT file: check it again before signing")
            return 0 if ok else 4
        if a.close is not None:
            close_result = json.loads(a.close.read_text(encoding="utf-8"))
            filings = json.loads(a.filings.read_text(encoding="utf-8")) if a.filings else []
            register = json.loads(a.register.read_text(encoding="utf-8")) if a.register else []
            manifest = ksef_pull.load_manifest(a.ksef_pull) if a.ksef_pull else None
        else:
            if not a.period:
                ap.error("--period is needed when the close comes from the ledger")
            from .ledger import Ledger
            led = Ledger(a.home)
            row = led.latest_close(a.period)
            if not row:
                print(f"ERROR: no close for {a.period} in the ledger", file=sys.stderr)
                return 2
            close_result, filings = row["result"], led.filings(a.period)
            register = led.register(a.period)
            year, month = a.period.split("-")
            manifest = ksef_pull.load_manifest(ksef_pull.manifest_path(led.home / year / month, a.period))
            if row.get("mode") != "final":
                print("WARNING: the latest close of the period is a draft", file=sys.stderr)
        previous = a.previous.read_bytes() if a.previous else None
        period = close_result.get("period") or a.period
        ksef_result = ksef_pull.compare(manifest, register, period) if period and ksef_pull.required(period) else None
        result = check(xml, close_result, filings, previous, ksef_result)
    except (OSError, ValueError, KeyError, etree.XMLSyntaxError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2
    text = json.dumps(result, ensure_ascii=False, indent=2)
    if a.out:
        a.out.write_text(text, encoding="utf-8")
    print(text)
    return _exit_code(result)


if __name__ == "__main__":
    sys.exit(main())
