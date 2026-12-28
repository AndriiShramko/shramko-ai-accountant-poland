"""FA(3) invoice XML from an invoice spec, checked against the official XSD before anything is sent.

The spec (YAML or JSON) names the invoice; every amount is computed here (Decimal, half-up to the grosz):

  number: TEST/5/03/2030          P_2 (numbering: /ksiegowy-faktura, `next-number` below)
  issue_date: 2030-03-20          P_1
  sale_date: 2030-03-15           P_6, the date of supply or completion
  currency: EUR                   KodWaluty; a Polish rate (23/8/5) needs PLN
  seller:                         optional, each missing field comes from the private config (seller())
    nip, name, address: {line1, line2, country}
  buyer:
    kind: pl | eu | non_eu
    nip (pl) | vat_id (eu, with or without the country prefix) | country + tax_id, or no tax_id (non_eu)
    name, address: {line1, line2, country}
    reverse_charge: true | false  non_eu only and required (P_18): decided under /ksiegowy-klasyfikuj
  lines:
    - description, unit (default szt.), quantity, unit_price (net), rate: 23 | 8 | 5 (pl buyers only)
  notes: [free text, one DodatkowyOpis each]

Buyer kinds and the fields they get (MF brochure FA(3), 08.2026):
  pl      Podmiot2/NIP; P_12 = the rate; P_13_1/P_14_1 (23 %), P_13_2/P_14_2 (8 %), P_13_3/P_14_3 (5 %); P_18 = 2
  eu      KodUE + NrVatUE without the prefix; P_12 = np II; P_13_9; P_18 = 1 (odwrotne obciążenie)
  non_eu  KodKraju + NrID, or BrakID = 1; P_12 = np I; P_13_8; P_18 from reverse_charge
JST = 2 and GV = 2 for every buyer.

Seller fields missing from the spec: NIP as counterparty_check reads the taxpayer's own VAT ID (`own_vat_id` in
the private config, else `own_nip` of a KSeF pull manifest); name from `ksef.seller_name`; address from the row
of the secrets note (`secrets_note`) whose text contains `ksef.seller_address_row`, a cell "street, 00-000 City".

  python -m shramko_ksiegowy.fa3 build <spec> --out invoice.xml [--no-validate]
  python -m shramko_ksiegowy.fa3 validate <invoice.xml>
  python -m shramko_ksiegowy.fa3 next-number --date YYYY-MM-DD [--home H]
XSD folder: env SHRAMKO_FA3_XSD_DIR, else `ksef.xsd_dir` in the private config (schemat_FA3_v1-0E.xsd and
bazowe/; scripts/fetch_fa3_xsd.py downloads them from crd.gov.pl and checks pinned SHA-256).
Exit codes: 0 ok, 2 the spec, the config or the XSD could not be read, 4 the invoice is invalid.
"""
from __future__ import annotations

import argparse
import functools
import json
import os
import re
import sys
from datetime import date, datetime, timezone
from decimal import Decimal, InvalidOperation
from pathlib import Path

import yaml
from lxml import etree

from . import vat
from .jpk_v7m import nip_checksum_ok
from .money import ZERO, grosze

NS = "http://crd.gov.pl/wzor/2025/06/25/13775/"
XSD_NAME = "schemat_FA3_v1-0E.xsd"
SYSTEM_INFO = "shramko_ksiegowy"
RATES = {"23": ("P_13_1", "P_14_1"), "8": ("P_13_2", "P_14_2"), "5": ("P_13_3", "P_14_3")}
SUM_ORDER = ("P_13_1", "P_14_1", "P_13_2", "P_14_2", "P_13_3", "P_14_3", "P_13_8", "P_13_9")
KINDS = ("pl", "eu", "non_eu")
SPLIT_PAYMENT_GROSS = Decimal("15000")
NUMBER = re.compile(r"^((?:.*\D)?)(\d+)/(\d{2})/(\d{4})$")              # any prefix, a counter, the month
POSTCODE_SPLIT = re.compile(r"^(.+?),\s*(\d{2}-\d{3}\s+\S.*)$")


class Fa3Error(Exception):
    """The spec cannot become a valid FA(3) invoice."""


# ---------------------------------------------------------------- spec

class _DecimalLoader(yaml.SafeLoader):
    """YAML floats become Decimal from their text, so 10.10 stays 10.10 (never a float)."""


_DecimalLoader.add_constructor("tag:yaml.org,2002:float", lambda loader, node: Decimal(loader.construct_scalar(node)))


def load_spec(path) -> dict:
    text = Path(path).read_text(encoding="utf-8")
    if str(path).lower().endswith(".json"):
        return json.loads(text, parse_float=Decimal)
    return yaml.load(text, Loader=_DecimalLoader) or {}


def _dec(value, what: str) -> Decimal:
    if isinstance(value, float):
        raise Fa3Error(f"{what}: give the number as text or Decimal, not float")
    try:
        out = Decimal(str(value).strip().replace(" ", "").replace(",", "."))
    except (InvalidOperation, AttributeError):
        raise Fa3Error(f"{what}: not a number: {value!r}") from None
    if not out.is_finite():
        raise Fa3Error(f"{what}: not a number: {value!r}")
    return out


def _date(value, what: str) -> str:
    text = value.isoformat() if isinstance(value, date) else str(value or "").strip()
    try:
        return date.fromisoformat(text).isoformat()
    except ValueError:
        raise Fa3Error(f"{what}: YYYY-MM-DD expected, got {value!r}") from None


def _text(value, what: str, limit: int = 512) -> str:
    text = " ".join(str(value or "").split())
    if not text:
        raise Fa3Error(f"{what}: missing")
    if len(text) > limit:
        raise Fa3Error(f"{what}: longer than {limit} characters")
    return text


def _plain(x: Decimal) -> str:
    text = format(x.normalize(), "f")
    return text


def _amount(x: Decimal) -> str:
    return format(grosze(x), "f")


def nip_of(raw) -> str | None:
    s = re.sub(r"[\s.\-]", "", str(raw or "")).upper()
    s = s[2:] if s.startswith("PL") else s
    return s if re.fullmatch(r"\d{10}", s) and nip_checksum_ok(s) else None


def eu_vat_id(raw, country=None) -> str:
    vid = re.sub(r"[\s.\-]", "", str(raw or "")).upper()
    if country and not re.match(r"^[A-Z]{2}", vid):
        vid = str(country).upper() + vid
    return "EL" + vid[2:] if vid.startswith("GR") else vid


# ---------------------------------------------------------------- seller from the private config

def address_from_note(note, row_label) -> dict:
    """{line1, line2, country} from the secrets-note row containing `row_label`: the first cell after the label
    shaped "street, 00-000 City" (text after ';' ignored). The value is never printed."""
    if not note or not row_label:
        raise Fa3Error("seller address: set `secrets_note` and `ksef.seller_address_row` in the private config "
                       "or give seller.address in the spec")
    path = Path(note)
    if not path.exists():
        raise Fa3Error("seller address: the secrets note named in the config does not exist")
    for line in path.read_text(encoding="utf-8").splitlines():
        if row_label not in line:
            continue
        cells = [c.strip().strip("`").strip() for c in line.strip().strip("|").split("|")]
        start = next((i for i, c in enumerate(cells) if row_label in c), 0)
        for cell in cells[start + 1:] if len(cells) > 1 else cells:
            m = POSTCODE_SPLIT.match(cell.split(";")[0].strip())
            if m:
                return {"line1": m.group(1).strip(), "line2": m.group(2).strip(), "country": "PL"}
    raise Fa3Error("seller address: no row of the secrets note with the configured label holds a cell shaped "
                   "'street, 00-000 City'")


def seller(spec_seller: dict | None, config: dict | None = None, home=None) -> dict:
    """The seller block: spec fields first, each missing one from the private config."""
    s = dict(spec_seller or {})
    if s.get("nip") and s.get("name") and s.get("address"):
        return s
    if config is None:
        from .ledger import load_config
        config = load_config()
    ks = config.get("ksef") or {}
    if not s.get("nip"):
        from .counterparty_check import own_vat_id
        from .ledger import ledger_home
        own = own_vat_id(ledger_home(home))
        if not own:
            raise Fa3Error("seller NIP: set `own_vat_id` in the private config (or record a KSeF pull)")
        s["nip"] = own
    if not s.get("name"):
        if not ks.get("seller_name"):
            raise Fa3Error("seller name: set `ksef.seller_name` in the private config or give seller.name")
        s["name"] = ks["seller_name"]
    if not s.get("address"):
        s["address"] = address_from_note(config.get("secrets_note"), ks.get("seller_address_row"))
    return s


# ---------------------------------------------------------------- build

def _sub(parent, tag, text=None):
    el = etree.SubElement(parent, f"{{{NS}}}{tag}")
    if text is not None:
        el.text = str(text)
    return el


def _address(parent, addr, what: str, default_country=None):
    if isinstance(addr, str):       # "street, 00-000 City" written as one line in the spec
        addr = {"line1": addr}
    addr = addr or {}
    country = str(addr.get("country") or default_country or "").upper()
    if not re.fullmatch(r"[A-Z]{2}", country):
        raise Fa3Error(f"{what}.address.country: two-letter code expected")
    a = _sub(parent, "Adres")
    _sub(a, "KodKraju", country)
    _sub(a, "AdresL1", _text(addr.get("line1"), f"{what}.address.line1"))
    if addr.get("line2"):
        _sub(a, "AdresL2", _text(addr.get("line2"), f"{what}.address.line2"))
    return country


def _buyer(root, b: dict) -> tuple[str, bool | None]:
    kind = b.get("kind")
    if kind not in KINDS:
        raise Fa3Error(f"buyer.kind: one of {', '.join(KINDS)}")
    p2 = _sub(root, "Podmiot2")
    ident = _sub(p2, "DaneIdentyfikacyjne")
    reverse = None
    addr = b.get("address") or {}
    if kind == "pl":
        nip = nip_of(b.get("nip"))
        if not nip:
            raise Fa3Error("buyer.nip: a Polish NIP with a valid checksum expected")
        _sub(ident, "NIP", nip)
        default_country = "PL"
    elif kind == "eu":
        vid = eu_vat_id(b.get("vat_id"), b.get("country"))
        if not vat.EU_VAT_ID.match(vid):
            raise Fa3Error("buyer.vat_id: an EU VAT ID expected (country prefix + number, not PL)")
        _sub(ident, "KodUE", vid[:2])
        _sub(ident, "NrVatUE", vid[2:])
        default_country = "GR" if vid[:2] == "EL" else vid[:2]
    else:
        country = str(b.get("country") or addr.get("country") or "").upper()
        if not re.fullmatch(r"[A-Z]{2}", country) or country == "PL" or country in vat.EU_VAT_PREFIXES + ("GR",):
            raise Fa3Error("buyer.country: a two-letter code of a country outside the EU expected")
        if "reverse_charge" not in b or not isinstance(b["reverse_charge"], bool):
            raise Fa3Error("buyer.reverse_charge: true or false required for a buyer outside the EU (P_18); "
                           "decide under /ksiegowy-klasyfikuj")
        reverse = b["reverse_charge"]
        if b.get("tax_id"):
            _sub(ident, "KodKraju", country)
            _sub(ident, "NrID", _text(b["tax_id"], "buyer.tax_id", 50))
        else:
            _sub(ident, "BrakID", "1")
        default_country = country
    _sub(ident, "Nazwa", _text(b.get("name"), "buyer.name"))
    if addr:
        _address(p2, addr, "buyer", default_country)
    _sub(p2, "JST", "2")
    _sub(p2, "GV", "2")
    return kind, reverse


def _lines(spec_lines, kind: str) -> list[dict]:
    if not spec_lines:
        raise Fa3Error("lines: at least one line")
    out = []
    for i, ln in enumerate(spec_lines, 1):
        what = f"lines[{i}]"
        qty = _dec(ln.get("quantity", 1), f"{what}.quantity")
        price = _dec(ln.get("unit_price"), f"{what}.unit_price")
        if qty <= 0 or price < 0:
            raise Fa3Error(f"{what}: quantity above 0 and unit_price not negative (corrections are not built here)")
        if kind == "pl":
            rate = str(ln.get("rate", "")).strip().rstrip("%")
            if rate not in RATES:
                raise Fa3Error(f"{what}.rate: 23, 8 or 5 for a Polish buyer")
            p12 = rate
        else:
            if ln.get("rate") not in (None, "np", "np I", "np II"):
                raise Fa3Error(f"{what}.rate: a buyer outside Poland gets np (not taxable in Poland)")
            rate, p12 = None, ("np II" if kind == "eu" else "np I")
        out.append({"n": i, "description": _text(ln.get("description"), f"{what}.description"),
                    "unit": _text(ln.get("unit") or "szt.", f"{what}.unit", 50), "quantity": qty,
                    "unit_price": price, "net": grosze(qty * price), "rate": rate, "p12": p12})
    return out


def totals(lines: list[dict], kind: str) -> tuple[dict, Decimal]:
    """{P_13_x/P_14_x: amount} in schema order and the gross P_15. VAT is computed per rate on the sum of the
    net values of that rate (art. 106e ust. 10)."""
    sums: dict[str, Decimal] = {}
    for ln in lines:
        field = RATES[ln["rate"]][0] if kind == "pl" else ("P_13_9" if kind == "eu" else "P_13_8")
        sums[field] = sums.get(field, ZERO) + ln["net"]
    for rate, (net_field, vat_field) in RATES.items():
        if net_field in sums:
            sums[vat_field] = grosze(sums[net_field] * Decimal(rate) / 100)
    gross = sum(sums.values(), ZERO)
    return {k: sums[k] for k in SUM_ORDER if k in sums}, gross


def build(spec: dict, config: dict | None = None, created: datetime | None = None, home=None) -> bytes:
    """FA(3) XML bytes (UTF-8). Raises Fa3Error on anything that is not a valid invoice spec."""
    number = _text(spec.get("number"), "number", 256)
    issue = _date(spec.get("issue_date"), "issue_date")
    sale = _date(spec.get("sale_date") or spec.get("issue_date"), "sale_date")
    currency = str(spec.get("currency") or "PLN").upper()
    if not re.fullmatch(r"[A-Z]{3}", currency):
        raise Fa3Error("currency: ISO 4217 code expected")
    buyer = spec.get("buyer") or {}
    s = seller(spec.get("seller"), config, home)
    seller_nip = nip_of(s.get("nip"))
    if not seller_nip:
        raise Fa3Error("seller.nip: a Polish NIP with a valid checksum expected")

    root = etree.Element(f"{{{NS}}}Faktura", nsmap={None: NS})
    head = _sub(root, "Naglowek")
    kf = _sub(head, "KodFormularza", "FA")
    kf.set("kodSystemowy", "FA (3)")
    kf.set("wersjaSchemy", "1-0E")
    _sub(head, "WariantFormularza", "3")
    created = created or datetime.now(timezone.utc)
    _sub(head, "DataWytworzeniaFa", created.astimezone(timezone.utc).replace(microsecond=0)
         .isoformat().replace("+00:00", "Z"))
    _sub(head, "SystemInfo", SYSTEM_INFO)
    p1 = _sub(root, "Podmiot1")
    ident = _sub(p1, "DaneIdentyfikacyjne")
    _sub(ident, "NIP", seller_nip)
    _sub(ident, "Nazwa", _text(s.get("name"), "seller.name"))
    _address(p1, s.get("address"), "seller", "PL")
    kind, reverse = _buyer(root, buyer)
    if kind == "pl" and seller_nip == nip_of(buyer.get("nip")):
        raise Fa3Error("buyer.nip is the seller's NIP")

    lines = _lines(spec.get("lines"), kind)
    sums, gross = totals(lines, kind)
    if kind == "pl" and currency != "PLN":
        raise Fa3Error("currency: a Polish rate in a foreign currency needs P_14_xW (VAT in PLN at the NBP rate), "
                       "not built here; invoice a Polish buyer in PLN")
    if kind == "pl" and gross > SPLIT_PAYMENT_GROSS:
        raise Fa3Error("gross above 15 000 zł to a Polish business: decide on split payment (P_18A, art. 106e "
                       "ust. 1 pkt 18a) first; not built here")
    fa = _sub(root, "Fa")
    _sub(fa, "KodWaluty", currency)
    _sub(fa, "P_1", issue)
    _sub(fa, "P_2", number)
    _sub(fa, "P_6", sale)
    for field, amount in sums.items():
        _sub(fa, field, _amount(amount))
    _sub(fa, "P_15", _amount(gross))
    adn = _sub(fa, "Adnotacje")
    _sub(adn, "P_16", "2")
    _sub(adn, "P_17", "2")
    _sub(adn, "P_18", "1" if kind == "eu" or reverse else "2")
    _sub(adn, "P_18A", "2")
    _sub(_sub(adn, "Zwolnienie"), "P_19N", "1")
    _sub(_sub(adn, "NoweSrodkiTransportu"), "P_22N", "1")
    _sub(adn, "P_23", "2")
    _sub(_sub(adn, "PMarzy"), "P_PMarzyN", "1")
    _sub(fa, "RodzajFaktury", "VAT")
    notes = []
    if kind == "eu" or reverse:
        notes.append(("Adnotacja", "Odwrotne obciążenie / Reverse charge"))
    notes += [("Uwagi", _text(n, "notes", 256)) for n in (spec.get("notes") or [])]
    for key, value in notes:
        do = _sub(fa, "DodatkowyOpis")
        _sub(do, "Klucz", key)
        _sub(do, "Wartosc", value)
    for ln in lines:
        w = _sub(fa, "FaWiersz")
        _sub(w, "NrWierszaFa", ln["n"])
        _sub(w, "P_7", ln["description"])
        _sub(w, "P_8A", ln["unit"])
        _sub(w, "P_8B", _plain(ln["quantity"]))
        _sub(w, "P_9A", _plain(ln["unit_price"]))
        _sub(w, "P_11", _amount(ln["net"]))
        _sub(w, "P_12", ln["p12"])
    return etree.tostring(root, xml_declaration=True, encoding="UTF-8", pretty_print=True)


# ---------------------------------------------------------------- read back (PDF, VIES)

def _safe_parser():
    return etree.XMLParser(resolve_entities=False, no_network=True, load_dtd=False, huge_tree=False)


def parse(xml_bytes: bytes) -> dict:
    """The fields of an FA(3) invoice this module builds: for the PDF and the pre-send checks."""
    root = etree.fromstring(xml_bytes, _safe_parser())
    q = lambda path: root.find(path, {"f": NS})                       # noqa: E731
    t = lambda path: (q(path).text or "").strip() if q(path) is not None else None   # noqa: E731
    fa = q("f:Fa")
    if fa is None:
        raise Fa3Error("not an FA invoice: no Fa element")
    ident = q("f:Podmiot2/f:DaneIdentyfikacyjne")
    if t("f:Podmiot2/f:DaneIdentyfikacyjne/f:NIP"):
        kind, buyer_id = "pl", t("f:Podmiot2/f:DaneIdentyfikacyjne/f:NIP")
    elif t("f:Podmiot2/f:DaneIdentyfikacyjne/f:KodUE"):
        kind = "eu"
        buyer_id = t("f:Podmiot2/f:DaneIdentyfikacyjne/f:KodUE") + t("f:Podmiot2/f:DaneIdentyfikacyjne/f:NrVatUE")
    else:
        kind = "non_eu"
        buyer_id = ((t("f:Podmiot2/f:DaneIdentyfikacyjne/f:KodKraju") or "") +
                    " " + (t("f:Podmiot2/f:DaneIdentyfikacyjne/f:NrID") or "")).strip() or None
    lines = []
    for w in fa.findall("f:FaWiersz", {"f": NS}):
        g = lambda tag: (w.find(f"f:{tag}", {"f": NS}).text or "").strip() if w.find(f"f:{tag}", {"f": NS}) is not None else ""  # noqa: E731,E501
        lines.append({"n": g("NrWierszaFa"), "description": g("P_7"), "unit": g("P_8A"), "quantity": g("P_8B"),
                      "unit_price": g("P_9A"), "net": g("P_11"), "rate": g("P_12")})
    sums = {}
    for c in fa:
        if isinstance(c.tag, str):
            name = etree.QName(c).localname
            if re.fullmatch(r"P_1[34]_\d+(_\d)?W?", name):
                sums[name] = (c.text or "").strip()

    def addr(prefix):
        return {"line1": t(f"{prefix}/f:Adres/f:AdresL1"), "line2": t(f"{prefix}/f:Adres/f:AdresL2"),
                "country": t(f"{prefix}/f:Adres/f:KodKraju")}
    return {"number": t("f:Fa/f:P_2"), "issue_date": t("f:Fa/f:P_1"), "sale_date": t("f:Fa/f:P_6"),
            "currency": t("f:Fa/f:KodWaluty"), "gross": t("f:Fa/f:P_15"),
            "reverse_charge": t("f:Fa/f:Adnotacje/f:P_18") == "1",
            "seller": {"nip": t("f:Podmiot1/f:DaneIdentyfikacyjne/f:NIP"),
                       "name": t("f:Podmiot1/f:DaneIdentyfikacyjne/f:Nazwa"), **addr("f:Podmiot1")},
            "buyer": {"kind": kind, "id": buyer_id, "name": t("f:Podmiot2/f:DaneIdentyfikacyjne/f:Nazwa"),
                      **addr("f:Podmiot2"), "no_id": ident is not None and t(
                          "f:Podmiot2/f:DaneIdentyfikacyjne/f:BrakID") == "1"},
            "lines": lines, "sums": sums,
            "notes": [((d.findtext("f:Klucz", "", {"f": NS})).strip(), (d.findtext("f:Wartosc", "", {"f": NS})).strip())
                      for d in fa.findall("f:DodatkowyOpis", {"f": NS})]}


# ---------------------------------------------------------------- XSD

def xsd_dir(config: dict | None = None) -> Path | None:
    env = os.environ.get("SHRAMKO_FA3_XSD_DIR")
    if env:
        return Path(env)
    if config is None:
        from .ledger import load_config
        config = load_config()
    configured = (config.get("ksef") or {}).get("xsd_dir")
    return Path(configured).expanduser() if configured else None


class _LocalResolver(etree.Resolver):
    """Imports of the MF base types resolve to the local folder; the network is never touched."""

    def __init__(self, folder: Path):
        super().__init__()
        self.folder = folder

    def resolve(self, url, pubid, context):
        name = url.replace("\\", "/").rsplit("/", 1)[-1]
        for cand in (self.folder / name, self.folder / "bazowe" / name):
            if cand.exists():
                return self.resolve_filename(str(cand), context)
        raise Fa3Error(f"XSD import not found in {self.folder}: {name} (run scripts/fetch_fa3_xsd.py)")


@functools.lru_cache(maxsize=4)
def _schema(folder: str) -> etree.XMLSchema:
    path = Path(folder) / XSD_NAME
    if not path.exists():
        raise Fa3Error(f"{XSD_NAME} not found in {folder} (run scripts/fetch_fa3_xsd.py)")
    parser = etree.XMLParser(no_network=True, resolve_entities=False)
    parser.resolvers.add(_LocalResolver(Path(folder)))
    return etree.XMLSchema(etree.parse(str(path), parser))


def validate(xml_bytes: bytes, folder=None) -> list[str]:
    """XSD errors of the invoice (empty list: valid). Raises Fa3Error when no XSD folder is known."""
    folder = folder or xsd_dir()
    if not folder:
        raise Fa3Error("no FA(3) XSD: set `ksef.xsd_dir` in the private config or SHRAMKO_FA3_XSD_DIR")
    schema = _schema(str(Path(folder)))
    doc = etree.fromstring(xml_bytes, _safe_parser())
    if schema.validate(doc):
        return []
    return [f"line {e.line}: {e.message}" for e in schema.error_log]


# ---------------------------------------------------------------- numbering

def next_number(entries, issue_date, prefix=None) -> str:
    """<prefix>{n}/{MM}/{YYYY}: one more than the highest n of the taxpayer's own sales (pit = revenue) numbered in the
    month of the issue date. Purchase invoices are skipped: their numbers belong to other people.
    prefix: `invoice_prefix` of the private config; without it, the one prefix that the own sales in the register have.
    None or several of them: no guess, because a second series would begin."""
    day = date.fromisoformat(_date(issue_date, "issue_date"))
    highest, prefixes = 0, set()
    for e in entries:
        if e.get("pit") != "revenue":
            continue
        m = NUMBER.match(str(e.get("number") or "").strip())
        if not m or prefix not in (None, m.group(1)):
            continue
        prefixes.add(m.group(1))
        if int(m.group(3)) == day.month and int(m.group(4)) == day.year:
            highest = max(highest, int(m.group(2)))
    if prefix is None and len(prefixes) != 1:
        raise Fa3Error(f"{len(prefixes)} kinds of own invoice numbers in this and the neighbouring months: ask the owner which series his invoices have and set invoice_prefix in the private config (\"\" for none)")
    return f"{prefixes.pop() if prefix is None else prefix}{highest + 1}/{day.month:02d}/{day.year}"


def _neighbour_periods(day: date) -> list[str]:
    y, m = day.year, day.month
    prev = (y - 1, 12) if m == 1 else (y, m - 1)
    nxt = (y + 1, 1) if m == 12 else (y, m + 1)
    return [f"{a:04d}-{b:02d}" for a, b in (prev, (y, m), nxt)]


# ---------------------------------------------------------------- CLI

def main(argv=None) -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(prog="python -m shramko_ksiegowy.fa3",
                                 description="Build and validate an FA(3) invoice for KSeF.")
    sub = ap.add_subparsers(dest="cmd", required=True)
    b = sub.add_parser("build", help="spec (YAML/JSON) -> FA(3) XML, validated against the XSD")
    b.add_argument("spec", type=Path)
    b.add_argument("--out", type=Path, required=True)
    b.add_argument("--no-validate", action="store_true", help="skip the XSD (the send refuses such a file)")
    b.add_argument("--home", help="ledger home for the seller NIP (default: config)")
    v = sub.add_parser("validate", help="validate an FA(3) XML against the XSD")
    v.add_argument("xml", type=Path)
    n = sub.add_parser("next-number", help="next <prefix>{n}/{MM}/{YYYY} from the ledger register")
    n.add_argument("--date", required=True, help="issue date YYYY-MM-DD")
    n.add_argument("--home", help="ledger home (default: SHRAMKO_LEDGER_HOME or the config)")
    a = ap.parse_args(argv)
    try:
        if a.cmd == "next-number":
            from .ledger import Ledger, ledger_home, load_config
            day = date.fromisoformat(_date(a.date, "--date"))
            entries = []
            with Ledger(ledger_home(a.home)) as led:
                known = set(led.periods())
                for p in _neighbour_periods(day):
                    if p in known:
                        entries += led.register(p)
            prefix = load_config().get("invoice_prefix")
            if prefix is not None and not any(m and m.group(1) == prefix for m in (NUMBER.match(str(e.get("number") or "").strip()) for e in entries if e.get("pit") == "revenue")):
                print(f"NOTE: no own invoice of this and the neighbouring months has the prefix {prefix!r} of the config: a new series, or a slip?", file=sys.stderr)
            print(next_number(entries, day, prefix))
            return 0
        if a.cmd == "build":
            if a.out.exists():
                raise Fa3Error(f"{a.out} exists; an issued invoice file is never overwritten")
            xml = build(load_spec(a.spec), home=a.home)
            errors = [] if a.no_validate else validate(xml)
            if errors:
                print("INVALID, " + "\nINVALID, ".join(errors))
                return 4
            a.out.write_bytes(xml)
            info = parse(xml)
            print(json.dumps({"written": str(a.out), "number": info["number"], "buyer_kind": info["buyer"]["kind"],
                              "gross": info["gross"], "currency": info["currency"],
                              "xsd": "skipped" if a.no_validate else "valid"}, ensure_ascii=False))
            return 0
        errors = validate(a.xml.read_bytes())
        print("valid" if not errors else "INVALID, " + "\nINVALID, ".join(errors))
        return 4 if errors else 0
    except Fa3Error as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 4 if a.cmd == "build" and "XSD" not in str(exc) and "config" not in str(exc) else 2
    except (OSError, ValueError, yaml.YAMLError, etree.XMLSyntaxError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
