"""VAT-UE(5): the monthly list of transactions with firms of other EU countries (informacja podsumowująca).

The close keeps one entry per document. The form wants one line per customer and kind, in whole złoty:

  part C  goods supplied (WDT)    Grupa1   treatment wdt               K_21 of JPK_V7M
  part D  goods acquired (WNT)    Grupa2   treatment wnt               K_23
  part E  services of art. 28b    Grupa3   treatment services_eu_28b   K_12

One line per customer: VAT act art. 100 ust. 8 pkt 4 asks for the total value «w odniesieniu do poszczególnych
kontrahentów», annex 2 of the regulation (Dz.U. 2022 poz. 332) for «łączną wartość», and the XSD refuses a second line
with the same country and number (xsd:unique; in parts C and D together with the mark of a triangular transaction).

Rounding: the documents are summed to the grosz first and the total is rounded once, 50 gr and more up. Whole złoty
come from the XSD (TKwotaC is an integer) and from the column «w zł»; one rounding per line follows from «łączna
wartość». No provision says HOW to round here: Ordynacja art. 63 §1 names tax bases, taxes and interest, not an
information, so its half-up rule is used by practice, the same as for the fields of JPK_V7M. The lines may therefore
differ from P_12, P_21 and P_23 by the rounding; the documents may not.

Not covered, and refused instead of left out: the supply of a triangular transaction (TT_D: part C with the mark and
K_11, no treatment in the field map). Not known to the engine at all: part F, call-off stock. A VAT-UE that was already
filed is corrected with another form, VAT-UEK, which has no generator here; one that was sent and has no UPO yet stops the
file too (`sent_before`). A document of an EU firm that is not in VAT-UE is named in a CHECK line (`outside`).

  python -m shramko_ksiegowy.vat_ue --period 2026-09 --taxpayer taxpayer.yaml --out VAT-UE_2026-09.xml --jpk JPK_V7M_2026-09.xml
  python -m shramko_ksiegowy.vat_ue --close close.json --register register.json --taxpayer ... --out ...   without the ledger
  python -m shramko_ksiegowy.vat_ue --validate VAT-UE_2026-09.xml

The file is made only from a final close that is still current, only when its documents agree with P_12, P_21 and P_23
of the close and, with --jpk, customer by customer with the rows of the JPK_V7M file. It is checked against the XSD of
the Ministry of Finance (rulebook/pl/schemas/VAT_UE_5) without a network. Nothing is signed or sent: that is the owner's.
Exit codes: 0 written (or valid), 1 the file is not valid (--validate), 2 refused or the input could not be read.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from pathlib import Path

from lxml import etree

from . import jpk_v7m, presubmit, vat
from .ledger import Ledger, LedgerError, canonical, normalize_entry, read_json, sha256
from .money import ZERO, d, full_zloty

SCHEMA_DIR = jpk_v7m.SCHEMA_DIR.parent / "VAT_UE_5"
NS = "http://crd.gov.pl/wzor/2021/01/12/10293/"
ETD = "http://crd.gov.pl/xml/schematy/dziedzinowe/mf/2020/03/11/eD/DefinicjeTypy/"
FIRST_PERIOD = (2021, 1)       # schema 2-0E, with the codes GB and XI

# Part of the form -> group of the XSD and its elements: country, VAT number, value, triangular mark (none in part E).
PARTS = {
    "C": ("Grupa1", "P_Da", "P_Db", "P_Dc", "P_Dd"),
    "D": ("Grupa2", "P_Na", "P_Nb", "P_Nc", "P_Nd"),
    "E": ("Grupa3", "P_Ua", "P_Ub", "P_Uc", None),
}
PART_OF = {t: m["vat_ue"] for part in ("sales", "reverse_charge_purchases") for t, m in vat.FIELDS[part].items() if "vat_ue" in m}
# Where the same documents stand in JPK_V7M (P_nn of the declaration, K_nn of the records).
JPK_FIELD = {"C": "P_21", "D": "P_23", "E": "P_12"}
_KNOWN = {*vat.FIELDS["sales"], *vat.FIELDS["reverse_charge_purchases"], *vat.FIELDS["purchases"], "not_vat", "no_deduction"}
_SERVICES_BOUGHT = {t for t in vat.FIELDS["reverse_charge_purchases"] if t.startswith("import_services")}    # never in VAT-UE
_EU = {*vat.EU_VAT_PREFIXES, *(c for c, prefix in vat.PREFIX_OF_COUNTRY.items() if prefix != "XI")}          # GR as well as EL


class AlreadySent(ValueError):
    """A VAT-UE of this month has gone out: with its UPO, or without one yet."""


# --------------------------------------------------------------------------- lines of the form

def _marks(e: dict) -> set[str]:
    marks = e.get("procedures") or []
    if isinstance(marks, str):
        raise ValueError(f"{e.get('number')}: procedures must be a list, got the text {marks!r}")
    return {str(p).upper() for p in marks}


def documents(sales: list[dict], purchases: list[dict]) -> list[dict]:
    """The documents of the month that belong to VAT-UE, one entry each, from `jpk_input` of a close.
    Raises on a document whose place in the form is not certain."""
    out = []
    for e in [*sales, *purchases]:
        number, t = e.get("number"), e.get("vat_treatment")
        if t not in _KNOWN:
            raise ValueError(f"{number}: no kind of transaction (vat_treatment {t!r}), so its part of VAT-UE is not known")
        marks = _marks(e)
        if "TT_D" in marks or ("TT_WNT" in marks and t != "wnt"):
            raise ValueError(f"{number}: the supply of a triangular transaction has no treatment here (part C with the mark, "
                             "K_11 in JPK_V7M); fill in VAT-UE of this month by hand")
        if t not in PART_OF:
            continue
        country, vat_number = vat.check_eu_vat_id(e)
        if PART_OF[t] == "E" and country == "XI":
            raise ValueError(f"{number}: XI is for goods only; a service to Northern Ireland is not in VAT-UE "
                             "(the XSD has no XI in part E), so the treatment is wrong")
        out.append({"part": PART_OF[t], "country": country, "vat_number": vat_number, "triangular": "TT_WNT" in marks,
                    "number": number, "net_pln": str(d(e["net_pln"]))})
    return out


def form_lines(docs: list[dict]) -> list[dict]:
    """One line per part, customer and triangular mark. `net_pln` is the exact sum, `amount` the whole złoty of the form,
    `documents` the numbers behind it. A correction counts in the month whose register holds it, so a sum may be
    negative or 0; the XSD takes both, `remarks` names them."""
    groups: dict[tuple, list[dict]] = {}
    for x in docs:
        groups.setdefault((x["part"], x["country"], x["vat_number"], x["triangular"]), []).append(x)
    lines = []
    for (part, country, vat_number, triangular), found in sorted(groups.items()):
        exact = sum((d(x["net_pln"]) for x in found), ZERO)
        lines.append({"part": part, "country": country, "vat_number": vat_number, "triangular": triangular,
                      "net_pln": str(exact), "amount": jpk_v7m._int_text(full_zloty(exact)), "documents": [x["number"] for x in found]})
    return lines


def remarks(lines: list[dict], register: list[dict]) -> list[str]:
    """What a person looks at before signing; nothing here stops the file."""
    out = []
    for x in lines:
        who = f"part {x['part']}, {x['country']} {x['vat_number']}"
        if int(x["amount"]) < 0:
            out.append(f"{who}: the month is below zero ({x['amount']}). Right for a discount or a return of this month; an error of an "
                       "earlier month is corrected with VAT-UEK for that month")
        elif int(x["amount"]) == 0:
            out.append(f"{who}: the month comes to 0. The line stays, there were documents; a sale that never took place does not belong here")
    return out + outside(register)


def outside(register: list[dict]) -> list[str]:
    """The documents of firms of other EU countries that are not in VAT-UE. The whole register is read: the close hands
    nothing on that has no kind, `not_vat` or `no_deduction`, so a sale lost there is not in `jpk_input`."""
    out, no_number, no_code = [], [], []
    for e in register:
        t, pit, number = e.get("vat_treatment"), e.get("pit"), e.get("number")
        bought = t in vat.FIELDS["purchases"] or t in vat.FIELDS["reverse_charge_purchases"] or pit in ("cost", "cost_gross")
        sold = t in vat.FIELDS["sales"] or (pit == "revenue" and not bought)
        if t in PART_OF or t in _SERVICES_BOUGHT or (not sold and e.get("cost_category") in vat.NO_DEDUCTION_CATEGORIES):
            continue
        vat_id = re.sub(r"[\s.\-]", "", str(e.get("counterparty_vat_id") or e.get("tax_id") or "")).upper()
        country = str(e.get("counterparty_country") or e.get("country") or "").strip().upper()
        in_eu, has_number = country in _EU, re.search(r"\d", vat_id)
        if len(country) > 2 and country not in ("POL", "POLAND", "POLSKA") and not (has_number and vat_id[:2] in {*_EU, "PL"}):
            no_code.append(f"{number} ({country})")                       # "Germany", "DEU": not known whether it is in the EU
        elif not has_number:
            if in_eu and "WSTO_EE" not in _marks(e):                      # the mark says itself: a private buyer
                no_number.append(str(number))
        elif vat_id[:2] in _EU or (in_eu and not vat_id.startswith("PL")):
            who = f"with a firm of another EU country ({vat_id}), but outside VAT-UE (vat_treatment {t})"
            if sold:
                out.append(f"{number}: a sale {who}. A service of art. 28b belongs in part E, goods sent to another EU country in "
                           "part C. Outside stay a service with another place of supply (e.g. on real estate), one that is exempt or taxed "
                           "at 0% in the buyer's country (art. 100 ust. 1 pkt 4), and goods that stayed in Poland or left the EU")
            elif bought:
                out.append(f"{number}: a purchase {who}. Goods brought to Poland from another EU country are WNT, part D. Outside stay "
                           "services, goods that stayed abroad and goods sold with Polish VAT")
            else:
                out.append(f"{number}: a document {who}, pit {pit}. Right for a copy or a pro forma, wrong for a sale or a purchase of goods")
    if no_number:
        out.append(f"{', '.join(no_number)}: another EU country, but no VAT number in the register, so outside VAT-UE. Right for a private "
                   "person; the number of a firm goes into the register and the kind of the document is decided again")
    if no_code:
        out.append(f"{', '.join(no_code)}: outside VAT-UE, and the country is not written with two letters (DE, FR), so nobody looked "
                   "whether it is in the EU. Write the code into the register and close again")
    return out


# --------------------------------------------------------------------------- agreement with JPK_V7M

def jpk_differences(docs: list[dict], fields: dict, period: str | None = None, jpk_xml: bytes | None = None) -> list[str]:
    """Where the documents of VAT-UE and the JPK_V7M of the same month disagree; empty means they agree.
    `fields` are the P_ fields of the close: the sum of a part, rounded, is the field. `jpk_xml` is the JPK_V7M file made
    for the month: its rows are compared to the grosz, customer by customer."""
    out = []
    for part, p in JPK_FIELD.items():
        exact = sum((d(x["net_pln"]) for x in docs if x["part"] == part), ZERO)
        if full_zloty(exact) != d(fields.get(p) or "0"):
            out.append(f"part {part}: the documents come to {exact}, {p} of the close is {fields.get(p) or 0}")
    if jpk_xml is None:
        return out
    errors = jpk_v7m.validate(jpk_xml)
    if errors:
        return out + [f"the JPK file is not a valid JPK_V7M(3) (months from 2026-02): {errors[0]}"]
    month = presubmit.read_back(jpk_xml)["period"]
    if period and month != period:
        return out + [f"the JPK file is for {month}, not for {period}"]
    root, q = etree.fromstring(jpk_xml, parser=jpk_v7m._xml_parser()), presubmit._q
    mine, theirs = {}, {}
    for x in docs:
        key = (x["part"], x["country"] + x["vat_number"])
        mine[key] = mine.get(key, ZERO) + d(x["net_pln"])
    for row in root.iterfind(f"{q('Ewidencja')}/{q('SprzedazWiersz')}"):
        if row.findtext(q("TypDokumentu")) == "FP":                       # outside the sums of JPK_V7M
            continue
        who = re.sub(r"[\s.\-]", "", (row.findtext(q("KodKrajuNadaniaTIN")) or "") + (row.findtext(q("NrKontrahenta")) or "")).upper()
        for part, p in JPK_FIELD.items():
            amount = row.findtext(q("K_" + p[2:]))
            if amount is not None and d(amount) != ZERO:
                theirs[(part, who)] = theirs.get((part, who), ZERO) + d(amount)
    for part, who in sorted({*mine, *theirs}):
        a, b = mine.get((part, who), ZERO), theirs.get((part, who), ZERO)
        if a != b:
            out.append(f"part {part}, {who}: the documents come to {a}, K_{JPK_FIELD[part][2:]} of the JPK file to {b}")
    return out


# --------------------------------------------------------------------------- XML

def validate(xml_bytes: bytes | str) -> list[str]:
    """Validate against the official XSD. Returns a list of error messages; empty means valid."""
    return jpk_v7m.validate(xml_bytes, SCHEMA_DIR)


def _sub(parent, name: str, text: str | None = None, ns: str = NS, **attrs):
    return jpk_v7m._sub(parent, name, text, ns=ns, **attrs)


def build_vat_ue(period: str, taxpayer: dict, lines: list[dict], *, validate_output: bool = True) -> bytes:
    """Build VAT-UE(5) for `period` ('YYYY-MM') from `form_lines` and return UTF-8 XML bytes.
    taxpayer: PRIVATE data, the same file as for JPK_V7M; e-mail and phone have no place in this form."""
    m = re.fullmatch(r"(\d{4})-(\d{2})", period)
    if not m or not 1 <= int(m.group(2)) <= 12:
        raise ValueError("period must be 'YYYY-MM'")
    year, month = int(m.group(1)), int(m.group(2))
    if (year, month) < FIRST_PERIOD:
        raise ValueError("this schema of VAT-UE(5) applies to months from 2021-01")
    if not lines:
        raise ValueError(f"{period} has no EU lines: no VAT-UE is due for it, an empty one does not exist (VAT act art. 100 ust. 3)")

    root = etree.Element(f"{{{NS}}}Deklaracja", nsmap={None: NS, "etd": ETD})
    head = _sub(root, "Naglowek")
    _sub(head, "KodFormularza", "VAT-UE", kodSystemowy="VAT-UE (5)", wersjaSchemy="2-0E")
    _sub(head, "WariantFormularza", "5")
    _sub(head, "Rok", str(year))
    _sub(head, "Miesiac", str(month))
    _sub(head, "CelZlozenia", "1")                                        # the only purpose: a correction is VAT-UEK
    _sub(head, "KodUrzedu", str(taxpayer["tax_office_code"]).strip())

    nip = jpk_v7m.taxpayer_nip(taxpayer)
    subject = _sub(root, "Podmiot1", rola="Podatnik")
    if taxpayer.get("full_name"):
        person = _sub(subject, "OsobaNiefizyczna", ns=ETD)
        _sub(person, "NIP", nip, ns=ETD)
        _sub(person, "PelnaNazwa", str(taxpayer["full_name"]).strip(), ns=ETD)
    else:
        person = _sub(subject, "OsobaFizyczna", ns=ETD)
        _sub(person, "NIP", nip, ns=ETD)
        _sub(person, "ImiePierwsze", str(taxpayer["first_name"]).strip(), ns=ETD)
        _sub(person, "Nazwisko", str(taxpayer["last_name"]).strip(), ns=ETD)
        _sub(person, "DataUrodzenia", jpk_v7m._date_text(taxpayer["birth_date"]), ns=ETD)

    body = _sub(root, "PozycjeSzczegolowe")
    for x in sorted(lines, key=lambda x: str(x.get("part"))):             # the XSD wants the groups in the order C, D, E
        if x.get("part") not in PARTS:
            raise ValueError(f"{x.get('country')} {x.get('vat_number')}: a line needs its part, C, D or E, got {x.get('part')!r}")
        group, country, number, value, mark = PARTS[x["part"]]
        row = _sub(body, group)
        _sub(row, country, x["country"])
        _sub(row, number, x["vat_number"])
        _sub(row, value, jpk_v7m._int_text(x["amount"]))
        if mark:
            _sub(row, mark, "2" if x.get("triangular") else "1")
    _sub(root, "Pouczenie", "1")

    xml = etree.tostring(root, xml_declaration=True, encoding="UTF-8", pretty_print=True)
    if validate_output:
        errors = validate(xml)
        if errors:
            raise ValueError("generated VAT-UE(5) does not validate against the XSD:\n" + "\n".join(errors[:20]))
    return xml


def read_back(xml_bytes: bytes) -> list[dict]:
    """The lines of a VAT-UE file: what the owner compares with the preview of the portal, or types from."""
    root, q = etree.fromstring(xml_bytes, parser=jpk_v7m._xml_parser()), lambda n: f"{{{NS}}}{n}"
    return [{"part": part, "country": row.findtext(q(country)), "vat_number": row.findtext(q(number)),
             "triangular": bool(mark) and row.findtext(q(mark)) == "2", "amount": row.findtext(q(value))}
            for part, (group, country, number, value, mark) in PARTS.items()
            for row in root.iterfind(f"{q('PozycjeSzczegolowe')}/{q(group)}")]


def _about_vat_ue(text) -> bool:
    """`VAT-UE`, `VAT-UE(5)`, `vat_ue sent`; VAT-UEK too, since it corrects a VAT-UE that is already there."""
    return re.sub(r"[^A-Z]", "", str(text or "").upper()).startswith("VATUE")


def sent_before(period: str, filings=(), questions=()) -> list[str]:
    """Why a VAT-UE of the month may not be made again. A filing in the ledger always has its UPO, so a form that was sent
    and has none yet stands there as a question with VAT-UE as its topic; a list of filings may name it as well. Only an
    answer that begins with `rejected` says that the form is not there; a dropped question is about no form that went out."""
    ours = [f for f in filings if _about_vat_ue(f.get("form"))]
    done, waiting = [f for f in ours if f.get("upo")], [f for f in ours if not f.get("upo")]
    if done:
        return [f"VAT-UE for {period} already has a UPO ({done[-1].get('submitted_on')}): a mistake in it is corrected with VAT-UEK"]
    asked = [q for q in questions if _about_vat_ue(q.get("topic"))]
    return [f"VAT-UE for {period} was sent ({f.get('submitted_on')}) and has no UPO yet: read its status; only a rejected one is made again"
            for f in waiting[-1:]] + [
        f"open question #{q.get('id')} about VAT-UE for {period} ({q.get('topic')}: {q.get('question')}): read the status of the form, "
        "answer the question, and only then make the file again" for q in asked if q.get("status", "open") == "open"] + [
        f"question #{q.get('id')} about VAT-UE for {period} ({q.get('topic')}: {q.get('question')}) was answered «{q.get('answer')}», not that the "
        "form was rejected, and the ledger has no UPO of it, so it still counts as sent. Read its status: 200, save the UPO with `ledger file`; "
        f"an error of the 400s, `ledger answer {q.get('id')} --text \"rejected, status <code>\"`; no form ever went out, `ledger answer "
        f"{q.get('id')} --drop --text \"never sent\"`"
        for q in asked if q.get("status") == "decided" and not re.match(r"\s*rejected\b", str(q.get("answer") or ""), re.I)]


def from_close(close_result: dict, taxpayer: dict, register: list[dict], *, filings=(), questions=(), stale=(),
               jpk_xml: bytes | None = None) -> dict:
    """{xml, lines, remarks} from the result of a final close and the register it was made from. `stale` says why the close
    no longer matches the books, `filings` are the filed forms of the period, `questions` its questions. Raises when
    anything stands in the way of a first VAT-UE."""
    period, jpk = close_result["period"], close_result["jpk_input"]
    problems, sent = presubmit.close_mode_problems(close_result) + list(stale), sent_before(period, filings, questions)
    if problems or sent:
        raise (AlreadySent if sent else ValueError)("; ".join(sent + problems))
    docs = documents(jpk["sales"], jpk["purchases"])
    lines = form_lines(docs)
    differences = jpk_differences(docs, close_result["vat"], period, jpk_xml)
    if differences:
        raise ValueError("VAT-UE and JPK_V7M disagree: " + "; ".join(differences))
    said = remarks(lines, register)
    if not lines and said:
        raise ValueError(f"{period} has no EU lines: no VAT-UE is due for it, unless one of these belongs in it"
                         + "".join(f"\nCHECK: {x}" for x in said))
    return {"xml": build_vat_ue(period, taxpayer, lines), "lines": lines, "remarks": said}


# --------------------------------------------------------------------------- command line

def _print_lines(lines: list[dict]):
    for x in lines:
        behind = f"  ({x['net_pln']}: {', '.join(map(str, x['documents']))})" if "documents" in x else ""
        print(f"part {x['part']}  {x['country']} {x['vat_number']}  {x['amount']} PLN{'  triangular' if x['triangular'] else ''}{behind}")


def _month_of(xml_bytes: bytes) -> str | None:
    """The month a VAT-UE file is for, YYYY-MM; None when the file does not say it."""
    try:
        head = etree.fromstring(xml_bytes, parser=jpk_v7m._xml_parser()).find(f"{{{NS}}}Naglowek")
        return "{:04d}-{:02d}".format(*(int(head.findtext(f"{{{NS}}}{name}")) for name in ("Rok", "Miesiac")))
    except (etree.XMLSyntaxError, AttributeError, TypeError, ValueError):
        return None


def _set_aside(path: Path, period: str | None, sent: bool | None):
    """After a refusal: a VAT-UE that an earlier run made for this month does not keep the name of the new one. It stays when
    the month was sent, when nobody could look whether it was (`sent` is None), and when it is not the file of this month."""
    try:
        old = path.read_bytes() if path.is_file() else b""
        if NS.encode() not in old:                                        # nothing there, or not a VAT-UE of ours to touch
            return
        month = _month_of(old)
        if month and period and month != period:
            print(f"{path} is the VAT-UE of {month}, not of {period}: it stays as it is", file=sys.stderr)
            return
        if sent is False and month == period:
            aside = path.with_name(f"{path.name}.old-{hashlib.sha256(old).hexdigest()[:8]}")
            path.replace(aside)
            print(f"{path} was made by an earlier run and is now {aside.name}: do not send it", file=sys.stderr)
            return
    except OSError:
        pass
    print(f"{path} was made by an earlier run: do not send it" + (" again" if sent else ""), file=sys.stderr)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="python -m shramko_ksiegowy.vat_ue",
                                 description="Make the XML of VAT-UE(5) from a final close and validate it against the official XSD.")
    ap.add_argument("--period", help="YYYY-MM; the close and the filings come from the ledger")
    ap.add_argument("--home", help="ledger home (default: SHRAMKO_LEDGER_HOME or the config)")
    ap.add_argument("--close", type=Path, help="close.json instead of the ledger")
    ap.add_argument("--register", type=Path, help="with --close: the register JSON the close must have been made from")
    ap.add_argument("--filings", type=Path, help="with --close: JSON list of the filed forms of the period")
    ap.add_argument("--jpk", type=Path, help="the JPK_V7M XML of the month, compared customer by customer")
    ap.add_argument("--taxpayer", type=Path, help="taxpayer.yaml (private data; keep it outside the repository)")
    ap.add_argument("--out", type=Path, help="where to write the XML")
    ap.add_argument("--validate", type=Path, metavar="FILE", help="only validate an existing XML file and show its lines")
    a = ap.parse_args(argv)
    sys.stdout.reconfigure(encoding="utf-8")

    if a.validate:
        xml = a.validate.read_bytes()
        errors = validate(xml)
        for e in errors:
            print("INVALID:", e, file=sys.stderr)
        if not errors:
            _print_lines(read_back(xml))
        print("valid against the VAT-UE(5) XSD" if not errors else f"{len(errors)} error(s)")
        return 1 if errors else 0
    if not (a.taxpayer and a.out) or bool(a.close) == bool(a.period) or (a.close and not a.register):
        ap.error("--taxpayer, --out and either --period or --close with --register are required (or use --validate FILE)")
    period, sent = a.period, None                                         # nobody knows whether it was sent until the filings are read
    try:
        if a.close:
            close_result = json.loads(a.close.read_text(encoding="utf-8"))
            period, filings, questions = close_result["period"], [], []
            if a.filings:
                filings = json.loads(a.filings.read_text(encoding="utf-8"))
                sent = bool(sent_before(period, filings))
            register = [normalize_entry(e) for e in read_json(a.register)]
            stale = presubmit.stale_inputs(close_result.get("inputs") or {}, {"register_sha256": sha256(canonical(register))})
        else:
            with Ledger(a.home) as led:
                filings, questions = led.filings(a.period), led.questions(a.period)
                sent = bool(sent_before(a.period, filings, questions))
                row = led.latest_close(a.period)
                if not row:
                    raise ValueError(f"no close for {a.period} in the ledger")
                close_result = dict(row["result"], mode=row["mode"])
                stale, register = led.close_staleness(a.period, row), led.register(a.period)
        made = from_close(close_result, jpk_v7m._load_taxpayer(a.taxpayer), register, filings=filings, questions=questions,
                          stale=stale, jpk_xml=a.jpk.read_bytes() if a.jpk else None)
    except (OSError, ValueError, KeyError, TypeError, LedgerError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        _set_aside(a.out, period, sent)
        return 2
    a.out.write_bytes(made["xml"])
    _print_lines(made["lines"])
    unknown = [] if a.jpk else ["not compared with a JPK_V7M file (--jpk)"]
    if a.close and not a.filings:
        unknown.append("the forms already sent were not given (--filings): a month that was sent is not sent again, a mistake in it is "
                       "corrected with VAT-UEK")
    for line in made["remarks"] + unknown:
        print("CHECK:", line)
    print(f"written {a.out} ({len(made['xml'])} bytes, SHA-256 {hashlib.sha256(made['xml']).hexdigest()}), "
          "valid against the VAT-UE(5) XSD, not signed and not sent")
    return 0


if __name__ == "__main__":
    sys.exit(main())
