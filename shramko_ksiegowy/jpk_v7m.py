"""JPK_V7M(3) generator: the monthly VAT return with records (JPK_VAT z deklaracją) as XML.

The output validates against the official Ministry of Finance schema JPK_V7M(3) (periods from
February 2026). The schema and the three schemas it imports are stored byte-for-byte in
rulebook/pl/schemas/JPK_V7M_3/ and resolved offline through catalog.json.

Layout of the file (element names are read from the XSD, never typed from memory):
  Naglowek    header: form code, purpose (1 = filing, 2 = correction), period, tax office
  Podmiot1    the taxpayer (natural person or non-natural person), from a PRIVATE dict
  Deklaracja  P_xx fields (from the engine: vat.declaration) + Pouczenia
  Ewidencja   SprzedazWiersz / SprzedazCtrl and ZakupWiersz / ZakupCtrl with record markers

Register entries are the same dicts the engine uses (vat_treatment, net_pln, vat_pln, deductible)
plus document data. See docs/jpk-v7m.md for the full JSON format.
Everything here works on Decimal; floats are rejected.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from dataclasses import dataclass, field
from datetime import date, datetime, timezone
from decimal import Decimal
from functools import lru_cache
from pathlib import Path

import yaml
from lxml import etree

from . import vat
from .money import ZERO, d, full_zloty, grosze

SCHEMA_DIR = Path(__file__).resolve().parent.parent / "rulebook" / "pl" / "schemas" / "JPK_V7M_3"
NS = "http://crd.gov.pl/wzor/2025/12/19/14090/"
ETD = "http://crd.gov.pl/xml/schematy/dziedzinowe/mf/2022/09/13/eD/DefinicjeTypy/"
XSD_NS = "http://www.w3.org/2001/XMLSchema"
SYSTEM_NAME = "Shramko AI Accountant"
FIRST_PERIOD = (2026, 2)       # JPK_V7M(3) applies from the settlement period February 2026

FIELDS = vat.FIELDS            # rulebook/pl/jpk_v7m_fields.yaml (shared with the declaration engine)
_MARKERS = FIELDS["markers"]
_REVERSE_CHARGE = FIELDS["reverse_charge_purchases"]

# Control-sum formulas, as printed in the documentation of the XSD elements PodatekNalezny,
# PodatekNaliczony, P_37, P_38 and P_48 (tests/test_jpk_v7m.py compares them with the XSD text).
SALES_TAX_PLUS = ("K_16", "K_18", "K_20", "K_24", "K_26", "K_28", "K_30", "K_32", "K_33", "K_34")
SALES_TAX_MINUS = ("K_35", "K_36", "K_360")
PURCHASE_TAX = ("K_41", "K_43", "K_44", "K_45", "K_46", "K_47")
P37_BASES = ("P_10", "P_11", "P_13", "P_15", "P_17", "P_19", "P_21", "P_22", "P_23", "P_25", "P_27", "P_29", "P_31")
P38_PLUS = ("P_16", "P_18", "P_20", "P_24", "P_26", "P_28", "P_30", "P_32", "P_33", "P_34")
P38_MINUS = ("P_35", "P_36", "P_360")
P48_PARTS = ("P_39", "P_41", "P_43", "P_44", "P_45", "P_46", "P_47")


# --------------------------------------------------------------------------- schema (offline)
# `folder` is one folder of rulebook/pl/schemas with its catalog.json; vat_ue uses the same functions for VAT_UE_5.

@lru_cache(maxsize=None)
def catalog(folder: Path = SCHEMA_DIR) -> dict:
    return json.loads((folder / "catalog.json").read_text(encoding="utf-8"))


class CatalogResolver(etree.Resolver):
    """Resolves the absolute crd.gov.pl import URLs of the XSD to the local copies listed in
    catalog.json. Any other URL is left unresolved; the parser forbids network access."""

    def __init__(self, folder: Path = SCHEMA_DIR):
        super().__init__()
        self.folder = folder
        self.resolved: list[str] = []

    def resolve(self, url, pubid, context):
        name = catalog(self.folder)["imports"].get(url)
        if name is None:
            return None
        self.resolved.append(url)
        return self.resolve_filename(str(self.folder / name), context)


def load_schema(resolver: CatalogResolver | None = None) -> etree.XMLSchema:
    resolver = resolver or CatalogResolver()
    parser = etree.XMLParser(no_network=True)
    parser.resolvers.add(resolver)
    return etree.XMLSchema(etree.parse(str(resolver.folder / catalog(resolver.folder)["schema"]), parser))


@lru_cache(maxsize=None)
def schema(folder: Path = SCHEMA_DIR) -> etree.XMLSchema:
    return load_schema(CatalogResolver(folder))


def _xml_parser() -> etree.XMLParser:
    return etree.XMLParser(no_network=True, resolve_entities=False)


def validate(xml_bytes: bytes | str, folder: Path = SCHEMA_DIR) -> list[str]:
    """Validate against the official XSD. Returns a list of error messages; empty means valid."""
    if isinstance(xml_bytes, str):
        xml_bytes = xml_bytes.encode("utf-8")
    try:
        doc = etree.fromstring(xml_bytes, parser=_xml_parser())
    except etree.XMLSyntaxError as exc:
        return [f"not well-formed XML: {exc}"]
    sch = schema(folder)
    if sch.validate(doc):
        return []
    return [f"line {e.line}: {e.message}" for e in sch.error_log]


@lru_cache(maxsize=None)
def _xsd_tree():
    return etree.parse(str(SCHEMA_DIR / catalog()["schema"]), etree.XMLParser(no_network=True))


def xsd_children(element_name: str) -> tuple[str, ...]:
    """Names of all xsd:element declared below the first xsd:element called `element_name`,
    in schema order (= the order the XML must follow)."""
    root = _xsd_tree().getroot()
    tag = f"{{{XSD_NS}}}element"
    for el in root.iter(tag):
        if el.get("name") == element_name:
            return tuple(c.get("name") for c in el.iterdescendants(tag))
    raise KeyError(element_name)


@lru_cache(maxsize=None)
def _orders() -> dict:
    sales, purchase, decl = (xsd_children(n) for n in ("SprzedazWiersz", "ZakupWiersz", "PozycjeSzczegolowe"))
    return {
        "sales": sales, "purchase": purchase, "declaration": decl,
        "gtu": tuple(n for n in sales if n.startswith("GTU_")),
        "procedures": sales[sales.index("WSTO_EE"): sales.index("B_MPV_PROWIZJA") + 1],
    }


# --------------------------------------------------------------------------- formatting

def _int_text(value) -> str:
    """P_xx: whole złoty (xsd:integer)."""
    x = d(value)
    if x != x.to_integral_value():
        raise ValueError(f"declaration amounts are whole złoty, got {x}")
    return str(int(x))


def _money_text(value) -> str:
    """K_xx: złoty and grosze, always two decimals (TKwotowy)."""
    q = grosze(value)
    if q == 0:
        q = Decimal("0.00")        # never "-0.00"
    return format(q, "f")


def _date_text(value) -> str:
    if isinstance(value, datetime):
        value = value.date()
    if isinstance(value, date):
        return value.isoformat()
    return date.fromisoformat(str(value).strip()).isoformat()


def _datetime_text(value) -> str:
    if value is None:
        value = datetime.now(timezone.utc)
    if isinstance(value, str):
        value = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _k(p_name: str) -> str:
    """Declaration field -> ewidencja field of the same number (P_19 -> K_19)."""
    return "K_" + p_name[2:]


def _as_list(x):
    return x if isinstance(x, list) else [x]


def nip_checksum_ok(nip: str) -> bool:
    digits = [int(c) for c in nip if c.isdigit()]
    if len(digits) != 10 or len(nip) != 10:
        return False
    weights = (6, 5, 7, 2, 3, 4, 5, 6, 7)
    check = sum(w * x for w, x in zip(weights, digits)) % 11
    return check != 10 and check == digits[9]


# --------------------------------------------------------------------------- ewidencja rows

@dataclass
class _Row:
    values: dict = field(default_factory=dict)      # XSD element name -> text
    amounts: dict = field(default_factory=dict)     # K_xx -> Decimal (for control sums)
    fp: bool = False                                # invoice to a receipt (TypDokumentu FP): outside control sums


def _party(entry: dict) -> tuple[str, str]:
    """(country code or '', tax number without the country prefix or 'brak')."""
    vat_id = re.sub(r"[\s\-]", "", str(entry.get("counterparty_vat_id") or "")).upper()
    country = str(entry.get("counterparty_country") or "").upper()
    greek = {"GR": "EL"}                                  # the XSD documents EL, not GR, for Greece
    country = greek.get(country, country)
    if country == "GB" and vat_id.startswith("XI"):       # a firm of Northern Ireland, trading in goods
        country = "XI"
    if not vat_id:
        return "", "brak"
    if country:
        if vat_id.startswith(country):
            vat_id = vat_id[len(country):]
    else:
        m = re.match(r"([A-Z]{2})(.+)", vat_id)
        if m:
            country, vat_id = greek.get(m.group(1), m.group(1)), m.group(2)
    return country, vat_id


def _marker(entry: dict, treatment: str) -> tuple[dict, str | None]:
    """The record marker (NrKSeF / OFF / BFK / DI) and the document-type default (WEW or None)."""
    number = entry.get("number")
    reverse = treatment in _REVERSE_CHARGE
    kinds = _MARKERS["document_kinds"]
    kind = entry.get("document_kind")
    if kind and not reverse:
        raise ValueError(f"{number}: document_kind applies to reverse-charge transactions only")
    if reverse:
        kind = kind or _MARKERS["default_document_kind"][treatment]
        if kind not in kinds:
            raise ValueError(f"{number}: document_kind must be one of {sorted(kinds)}")
    if entry.get("ksef_number"):
        return {"NrKSeF": str(entry["ksef_number"]).strip()}, None
    doc_type = kinds[kind].get("doc_type") if reverse else None
    explicit = entry.get("ksef_marker")
    if explicit:
        explicit = str(explicit).upper()
        if explicit not in ("OFF", "BFK", "DI"):
            raise ValueError(f"{number}: ksef_marker must be OFF, BFK or DI")
        return {explicit: "1"}, doc_type
    if reverse:
        return {kinds[kind]["marker"]: "1"}, doc_type
    raise ValueError(f"{number}: give `ksef_number`, or `ksef_marker` (OFF / BFK / DI) for a document without a KSeF number")


def _identity(entry: dict, sales: bool) -> dict:
    if not entry.get("number"):
        raise ValueError("every register entry needs `number` (the document number)")
    if not entry.get("issue_date"):
        raise ValueError(f"{entry['number']}: `issue_date` is required")
    country, tax_id = _party(entry)
    issue = _date_text(entry["issue_date"])
    v = {}
    if country:
        v["KodKrajuNadaniaTIN"] = country
    v["NrKontrahenta" if sales else "NrDostawcy"] = tax_id
    v["NazwaKontrahenta" if sales else "NazwaDostawcy"] = str(entry.get("counterparty_name") or "brak").strip()
    v["DowodSprzedazy" if sales else "DowodZakupu"] = str(entry["number"]).strip()
    v["DataWystawienia" if sales else "DataZakupu"] = issue
    other = entry.get("sale_date" if sales else "receipt_date")
    if other and _date_text(other) != issue:               # the field stays empty when the dates are equal
        v["DataSprzedazy" if sales else "DataWplywu"] = _date_text(other)
    return v


def _flags(entry: dict, reverse: bool) -> dict:
    """GTU_xx and procedure markers (sales rows only)."""
    out = {}
    gtu = entry.get("gtu") or []
    if gtu and reverse:
        raise ValueError(f"{entry['number']}: GTU codes are not used on WNT / import / reverse-charge rows (MF brochure)")
    for code in gtu:
        code = f"GTU_{int(code):02d}" if str(code).isdigit() else str(code).upper()
        if code not in _orders()["gtu"]:
            raise ValueError(f"{entry['number']}: unknown GTU code {code!r}")
        out[code] = "1"
    for code in entry.get("procedures") or []:
        code = str(code).upper()
        if code not in _orders()["procedures"]:
            raise ValueError(f"{entry['number']}: unknown procedure marker {code!r}")
        out[code] = "1"
    return out


def _amounts(mapping: dict, net: Decimal, tax: Decimal) -> dict:
    out: dict[str, Decimal] = {}
    for p in _as_list(mapping["net"]):
        out[_k(p)] = out.get(_k(p), ZERO) + net
    if "vat" in mapping:
        out[_k(mapping["vat"])] = out.get(_k(mapping["vat"]), ZERO) + tax
    return out


def _sales_row(entry: dict, mapping: dict, treatment: str, reverse: bool) -> _Row:
    row = _Row(values=_identity(entry, sales=True))
    marker, doc_type = _marker(entry, treatment)
    row.values.update(marker)
    doc_type = entry.get("doc_type") or doc_type
    if doc_type:
        if doc_type not in ("RO", "WEW", "FP"):
            raise ValueError(f"{entry['number']}: sales doc_type must be RO, WEW or FP")
        row.values["TypDokumentu"] = doc_type
        row.fp = doc_type == "FP"
    row.values.update(_flags(entry, reverse))
    row.amounts = _amounts(mapping, d(entry["net_pln"]), d(entry.get("vat_pln", "0")))
    row.values.update({k: _money_text(v) for k, v in row.amounts.items()})
    return row


def _purchase_row(entry: dict, mapping: dict, treatment: str, input_fields: tuple[str, str] | None = None) -> _Row:
    row = _Row(values=_identity(entry, sales=False))
    marker, doc_type = _marker(entry, treatment)
    row.values.update(marker)
    doc_type = entry.get("doc_type") or doc_type
    if doc_type:
        if doc_type not in ("MK", "VAT_RR", "WEW"):
            raise ValueError(f"{entry['number']}: purchase doc_type must be MK, VAT_RR or WEW")
        row.values["DokumentZakupu"] = doc_type
    if entry.get("import_of_goods") or treatment in _MARKERS["imp_flag_treatments"]:
        row.values["IMP"] = "1"
    if input_fields:
        mapping = {"net": input_fields[0], "vat": input_fields[1]}
    row.amounts = _amounts(mapping, d(entry["net_pln"]), d(entry.get("vat_pln", "0")))
    row.values.update({k: _money_text(v) for k, v in row.amounts.items()})
    return row


def ewidencja_rows(sales: list[dict], purchases: list[dict]) -> tuple[list[_Row], list[_Row]]:
    """Turn register entries into SprzedazWiersz and ZakupWiersz rows.

    * `sales` entries (domestic sales, WDT, export, services to the EU ...) become sales rows.
    * `purchases` entries become purchase rows. A reverse-charge purchase (WNT, import of goods
      under art. 33a, import of services) also gives a SALES row with the output VAT; its input VAT
      goes to the purchase row when `deductible` is true (the same rule as the declaration engine)."""
    sales_rows, purchase_rows = [], []
    for e in sales:
        t = e["vat_treatment"]
        if t in ("not_vat", "no_deduction"):
            continue
        if t not in FIELDS["sales"]:
            raise ValueError(f"{e.get('number')}: {t!r} is not a sales treatment (reverse-charge purchases go to `purchases`)")
        sales_rows.append(_sales_row(e, FIELDS["sales"][t], t, reverse=False))
    for e in purchases:
        t = e["vat_treatment"]
        if t in ("not_vat", "no_deduction"):
            continue
        if t in _REVERSE_CHARGE:
            m = _REVERSE_CHARGE[t]
            sales_rows.append(_sales_row(e, {"net": m["net"], "vat": m["vat"]}, t, reverse=True))
            if vat.deductible(e):
                purchase_rows.append(_purchase_row(e, m, t, input_fields=tuple(m["input"])))
        elif t in FIELDS["purchases"]:
            if vat.deductible(e):
                purchase_rows.append(_purchase_row(e, FIELDS["purchases"][t], t))
        else:
            raise ValueError(f"{e.get('number')}: {t!r} is not a purchase treatment")
    return sales_rows, purchase_rows


def declaration_entries(sales: list[dict], purchases: list[dict]) -> list[dict]:
    """Register entries for vat.declaration(): invoices marked FP are outside the declaration
    and the control sums (the sale is already in the fiscal-printer report)."""
    return [e for e in sales if e.get("doc_type") != "FP"] + list(purchases)


def _sum(rows: list[_Row], names) -> Decimal:
    return sum((r.amounts.get(n, ZERO) for r in rows if not r.fp for n in names), ZERO)


# --------------------------------------------------------------------------- XML

def _sub(parent, name: str, text: str | None = None, ns: str = NS, **attrs):
    el = etree.SubElement(parent, f"{{{ns}}}{name}")
    if text is not None:
        el.text = text
    for k, v in attrs.items():
        el.set(k, v)
    return el


def taxpayer_nip(taxpayer: dict) -> str:
    nip = str(taxpayer.get("nip", "")).replace("-", "").replace(" ", "")
    if not nip_checksum_ok(nip):
        raise ValueError("taxpayer NIP: 10 digits with a valid checksum are required")
    return nip


def _podmiot(parent, taxpayer: dict):
    nip = taxpayer_nip(taxpayer)
    podmiot = _sub(parent, "Podmiot1", rola="Podatnik")
    if taxpayer.get("full_name"):
        person = _sub(podmiot, "OsobaNiefizyczna")
        _sub(person, "NIP", nip)
        _sub(person, "PelnaNazwa", str(taxpayer["full_name"]).strip())
    else:
        person = _sub(podmiot, "OsobaFizyczna")
        # the identification block comes from the shared "etd" schema, so these four elements live in its namespace
        _sub(person, "NIP", nip, ns=ETD)
        _sub(person, "ImiePierwsze", str(taxpayer["first_name"]).strip(), ns=ETD)
        _sub(person, "Nazwisko", str(taxpayer["last_name"]).strip(), ns=ETD)
        _sub(person, "DataUrodzenia", _date_text(taxpayer["birth_date"]), ns=ETD)
    _sub(person, "Email", str(taxpayer["email"]).strip())
    if taxpayer.get("phone"):
        _sub(person, "Telefon", str(taxpayer["phone"]).strip())


def _declaration(parent, fields: dict, purpose: int, reason: str | None):
    order = _orders()["declaration"]
    fields = {k: v for k, v in fields.items() if v is not None}
    if reason:
        fields["P_ORDZU"] = reason
    unknown = sorted(set(fields) - set(order))
    if unknown:
        raise ValueError(f"declaration fields not in the JPK_V7M(3) schema: {unknown}")
    if purpose == 2 and not fields.get("P_ORDZU"):
        raise ValueError("a correction (purpose 2) needs the reason: P_ORDZU / correction_reason")
    if purpose == 1 and "P_ORDZU" in fields:
        raise ValueError("P_ORDZU (reason for a correction) is allowed only when purpose is 2")
    if "P_37" not in fields:                              # total tax base, defined by the XSD as a plain sum
        fields["P_37"] = sum((d(fields[p]) for p in P37_BASES if p in fields), ZERO)
    decl = _sub(parent, "Deklaracja")
    head = _sub(decl, "Naglowek")
    _sub(head, "KodFormularzaDekl", "VAT-7", kodSystemowy="VAT-7 (23)", kodPodatku="VAT",
         rodzajZobowiazania="Z", wersjaSchemy="1-0E")
    _sub(head, "WariantFormularzaDekl", "23")
    pos = _sub(decl, "PozycjeSzczegolowe")
    for name in order:
        if name in fields:
            _sub(pos, name, str(fields[name]) if name in ("P_ORDZU", "P_61") else _int_text(fields[name]))
    _sub(decl, "Pouczenia", "1")


def _emit_rows(parent, tag: str, rows: list[_Row], order: tuple[str, ...], lp_name: str):
    for i, row in enumerate(rows, 1):
        values = {lp_name: str(i), **row.values}
        el = _sub(parent, tag)
        for name in order:
            if name in values:
                _sub(el, name, values[name])


def build_jpk_v7m(period: str, taxpayer: dict, sales: list[dict], purchases: list[dict],
                  declaration_fields: dict, purpose: int = 1, *, correction_reason: str | None = None,
                  generated_at=None, validate_output: bool = True) -> bytes:
    """Build JPK_V7M(3) for `period` ('YYYY-MM') and return UTF-8 XML bytes.

    taxpayer: PRIVATE data from the caller: nip, tax_office_code, email, [phone] and either
              first_name + last_name + birth_date (natural person) or full_name (company).
    declaration_fields: {'P_19': ..., ...} as produced by vat.declaration(...).fields.
    purpose: 1 = first filing, 2 = correction (then correction_reason / P_ORDZU is required).
    When validate_output is true the document is checked against the XSD before it is returned."""
    m = re.fullmatch(r"(\d{4})-(\d{2})", period)
    if not m or not 1 <= int(m.group(2)) <= 12:
        raise ValueError("period must be 'YYYY-MM'")
    year, month = int(m.group(1)), int(m.group(2))
    if (year, month) < FIRST_PERIOD:
        raise ValueError("JPK_V7M(3) applies to settlement periods from 2026-02")
    if purpose not in (1, 2):
        raise ValueError("purpose must be 1 (filing) or 2 (correction)")

    sales_rows, purchase_rows = ewidencja_rows(sales, purchases)
    order = _orders()

    root = etree.Element(f"{{{NS}}}JPK", nsmap={None: NS, "etd": ETD})
    head = _sub(root, "Naglowek")
    _sub(head, "KodFormularza", "JPK_VAT", kodSystemowy="JPK_V7M (3)", wersjaSchemy="1-0E")
    _sub(head, "WariantFormularza", "3")
    _sub(head, "DataWytworzeniaJPK", _datetime_text(generated_at))
    _sub(head, "NazwaSystemu", SYSTEM_NAME)
    _sub(head, "CelZlozenia", str(purpose), poz="P_7")
    _sub(head, "KodUrzedu", str(taxpayer["tax_office_code"]).strip())
    _sub(head, "Rok", str(year))
    _sub(head, "Miesiac", str(month))
    _podmiot(root, taxpayer)
    _declaration(root, dict(declaration_fields), purpose, correction_reason)

    ev = _sub(root, "Ewidencja")
    _emit_rows(ev, "SprzedazWiersz", sales_rows, order["sales"], "LpSprzedazy")
    ctrl = _sub(ev, "SprzedazCtrl")
    _sub(ctrl, "LiczbaWierszySprzedazy", str(len(sales_rows)))
    _sub(ctrl, "PodatekNalezny", _money_text(_sum(sales_rows, SALES_TAX_PLUS) - _sum(sales_rows, SALES_TAX_MINUS)))
    _emit_rows(ev, "ZakupWiersz", purchase_rows, order["purchase"], "LpZakupu")
    ctrl = _sub(ev, "ZakupCtrl")
    _sub(ctrl, "LiczbaWierszyZakupow", str(len(purchase_rows)))
    _sub(ctrl, "PodatekNaliczony", _money_text(_sum(purchase_rows, PURCHASE_TAX)))

    xml = etree.tostring(root, xml_declaration=True, encoding="UTF-8", pretty_print=True)
    if validate_output:
        errors = validate(xml)
        if errors:
            raise ValueError("generated JPK_V7M(3) does not validate against the XSD:\n" + "\n".join(errors[:20]))
    return xml


# --------------------------------------------------------------------------- consistency (not XSD)

def consistency_issues(xml_bytes: bytes) -> list[str]:
    """Business-rule checks the XSD cannot express: control sums, and Deklaracja versus Ewidencja
    (each P_nn must equal the sum of K_nn rounded to full złoty; totals follow the XSD formulas).
    Returns warnings; an empty list means everything agrees."""
    q = lambda n: f"{{{NS}}}{n}"                                   # noqa: E731
    root = etree.fromstring(xml_bytes, parser=_xml_parser())
    issues: list[str] = []

    def rows_of(tag):
        out = []
        for r in root.iterfind(f"{q('Ewidencja')}/{q(tag)}"):
            amounts = {etree.QName(c).localname: Decimal(c.text) for c in r if etree.QName(c).localname.startswith("K_")}
            fp = r.findtext(q("TypDokumentu")) == "FP"
            out.append(_Row(amounts=amounts, fp=fp))
        return out

    sales, purchases = rows_of("SprzedazWiersz"), rows_of("ZakupWiersz")
    ctrl_s = root.find(f"{q('Ewidencja')}/{q('SprzedazCtrl')}")
    ctrl_z = root.find(f"{q('Ewidencja')}/{q('ZakupCtrl')}")
    if int(ctrl_s.findtext(q("LiczbaWierszySprzedazy"))) != len(sales):
        issues.append("LiczbaWierszySprzedazy differs from the number of SprzedazWiersz")
    if Decimal(ctrl_s.findtext(q("PodatekNalezny"))) != _sum(sales, SALES_TAX_PLUS) - _sum(sales, SALES_TAX_MINUS):
        issues.append("PodatekNalezny differs from the sum of the rows")
    if int(ctrl_z.findtext(q("LiczbaWierszyZakupow"))) != len(purchases):
        issues.append("LiczbaWierszyZakupow differs from the number of ZakupWiersz")
    if Decimal(ctrl_z.findtext(q("PodatekNaliczony"))) != _sum(purchases, PURCHASE_TAX):
        issues.append("PodatekNaliczony differs from the sum of the rows")

    pos = root.find(f"{q('Deklaracja')}/{q('PozycjeSzczegolowe')}")
    if pos is None:
        return issues
    p = {etree.QName(c).localname: c.text for c in pos}
    num = lambda name: Decimal(p[name]) if name in p else ZERO     # noqa: E731
    rows = sales + purchases
    k_names = [n for n in _orders()["sales"] + _orders()["purchase"] if n.startswith("K_")]
    for k in dict.fromkeys(k_names):
        pname = "P_" + k[2:]
        total = full_zloty(_sum(rows, [k]))
        if pname in p and Decimal(p[pname]) != total:
            issues.append(f"{pname}={p[pname]} but the ewidencja sums to {total} ({k})")
        elif pname not in p and total != 0:
            issues.append(f"{pname} is missing but the ewidencja sums to {total} ({k})")
    for name, plus, minus in (("P_37", P37_BASES, ()), ("P_38", P38_PLUS, P38_MINUS), ("P_48", P48_PARTS, ())):
        if name in p:
            expected = sum((num(x) for x in plus), ZERO) - sum((num(x) for x in minus), ZERO)
            if Decimal(p[name]) != expected:
                issues.append(f"{name}={p[name]} but its parts sum to {expected}")
    return issues


# --------------------------------------------------------------------------- command line

def _load_month(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"), parse_float=Decimal)


def _load_taxpayer(path: Path) -> dict:
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError(f"{path}: taxpayer file must be a YAML mapping")
    return data


def build_from_month(month: dict, taxpayer: dict, purpose: int | None = None, generated_at=None) -> bytes:
    sales, purchases = month.get("sales", []), month.get("purchases", [])
    fields = month.get("declaration_fields")
    if fields is None:
        carry = month.get("carryover_from_previous", "0")
        fields = vat.declaration(declaration_entries(sales, purchases), carry).fields
    return build_jpk_v7m(month["period"], taxpayer, sales, purchases, fields,
                         purpose or int(month.get("purpose", 1)),
                         correction_reason=month.get("correction_reason"), generated_at=generated_at)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="python -m shramko_ksiegowy.jpk_v7m",
                                 description="Generate JPK_V7M(3) XML and validate it against the official XSD.")
    ap.add_argument("--input", type=Path, help="month.json: period, sales, purchases, [declaration_fields], ...")
    ap.add_argument("--taxpayer", type=Path, help="taxpayer.yaml (private data; keep it outside the repository)")
    ap.add_argument("--out", type=Path, help="where to write the XML")
    ap.add_argument("--purpose", type=int, choices=(1, 2), help="1 filing (default), 2 correction")
    ap.add_argument("--generated-at", help="ISO timestamp for DataWytworzeniaJPK (default: now, UTC)")
    ap.add_argument("--validate", type=Path, metavar="FILE", help="only validate an existing XML file")
    args = ap.parse_args(argv)

    if args.validate:
        errors = validate(args.validate.read_bytes())
        for e in errors:
            print("INVALID:", e, file=sys.stderr)
        print("valid against the JPK_V7M(3) XSD" if not errors else f"{len(errors)} error(s)")
        return 1 if errors else 0
    if not (args.input and args.taxpayer and args.out):
        ap.error("--input, --taxpayer and --out are required (or use --validate FILE)")
    try:
        xml = build_from_month(_load_month(args.input), _load_taxpayer(args.taxpayer), args.purpose, args.generated_at)
    except (ValueError, KeyError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2
    args.out.write_bytes(xml)
    for issue in consistency_issues(xml):
        print("WARNING:", issue, file=sys.stderr)
    print(f"written {args.out} ({len(xml)} bytes), valid against the JPK_V7M(3) XSD")
    return 0


if __name__ == "__main__":
    sys.exit(main())
