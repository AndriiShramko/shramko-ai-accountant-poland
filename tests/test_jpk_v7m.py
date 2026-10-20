"""JPK_V7M(3) generator tests. Synthetic data only (examples/*.example.*): no real taxpayer,
counterparty or amount appears here. Every generated document is validated against the official
Ministry of Finance XSD, and a negative control proves that the validator really rejects bad files."""
import copy
import json
import re
from decimal import Decimal as D
from pathlib import Path

import pytest
import yaml
from lxml import etree

from shramko_ksiegowy import jpk_v7m, vat
from shramko_ksiegowy.jpk_v7m import NS

ROOT = Path(__file__).resolve().parent.parent
MONTH = json.loads((ROOT / "examples" / "jpk_v7m_month.example.json").read_text(encoding="utf-8"), parse_float=D)
TAXPAYER = yaml.safe_load((ROOT / "examples" / "taxpayer.example.yaml").read_text(encoding="utf-8"))
STAMP = "2026-10-20T10:00:00Z"


def build(month=None, taxpayer=None, **kw):
    month = month or MONTH
    return jpk_v7m.build_from_month(month, taxpayer or TAXPAYER, generated_at=STAMP, **kw)


def month_with(**changes):
    m = copy.deepcopy(MONTH)
    m.update(changes)
    return m


def entry(month, number):
    for e in month["sales"] + month["purchases"]:
        if e["number"] == number:
            return e
    raise KeyError(number)


def q(name):
    return f"{{{NS}}}{name}"


def rows(xml, tag):
    root = etree.fromstring(xml)
    return [{etree.QName(c).localname: c.text for c in r} for r in root.iterfind(f"{q('Ewidencja')}/{q(tag)}")]


def by_number(xml, tag, key, number):
    return next(r for r in rows(xml, tag) if r[key] == number)


def declaration(xml):
    root = etree.fromstring(xml)
    pos = root.find(f"{q('Deklaracja')}/{q('PozycjeSzczegolowe')}")
    return {etree.QName(c).localname: c.text for c in pos}


def tamper(xml, fn):
    root = etree.fromstring(xml)
    fn(root)
    return etree.tostring(root, xml_declaration=True, encoding="UTF-8")


# ------------------------------------------------------------------ the synthetic month

def test_month_validates_against_official_xsd():
    xml = build()
    assert jpk_v7m.validate(xml) == []
    assert jpk_v7m.consistency_issues(xml) == []
    root = etree.fromstring(xml)
    assert root.tag == q("JPK")
    head = root.find(q("Naglowek"))
    assert head.findtext(q("WariantFormularza")) == "3"
    assert head.findtext(q("NazwaSystemu")) == "Shramko AI Accountant"
    assert head.find(q("CelZlozenia")).text == "1" and head.find(q("CelZlozenia")).get("poz") == "P_7"
    assert (head.findtext(q("Rok")), head.findtext(q("Miesiac"))) == ("2026", "10")
    assert head.findtext(q("DataWytworzeniaJPK")) == STAMP


def test_control_sums():
    xml = build()
    s, p = rows(xml, "SprzedazWiersz"), rows(xml, "ZakupWiersz")
    assert len(s) == 4 and len(p) == 4        # 2 sales + 2 output-VAT rows of the reverse-charge purchases
    root = etree.fromstring(xml)
    ctrl_s = root.find(f"{q('Ewidencja')}/{q('SprzedazCtrl')}")
    ctrl_z = root.find(f"{q('Ewidencja')}/{q('ZakupCtrl')}")
    assert ctrl_s.findtext(q("LiczbaWierszySprzedazy")) == "4"
    # K_20 230 + K_28 460 + K_30 690 (the EU art. 28b service sale has no output VAT)
    assert ctrl_s.findtext(q("PodatekNalezny")) == "1380.00"
    assert ctrl_z.findtext(q("LiczbaWierszyZakupow")) == "4"
    # K_43: 460 + 690 + 92 + 23
    assert ctrl_z.findtext(q("PodatekNaliczony")) == "1265.00"


def test_declaration_with_carryover_from_previous_period():
    decl = declaration(build())
    assert decl["P_39"] == "150"                      # surplus carried over from the previous period
    assert decl["P_38"] == "1380" and decl["P_43"] == "1265"
    assert decl["P_48"] == "1415"                     # 150 + 1265
    assert decl["P_51"] == "0" and decl["P_53"] == "35" and decl["P_62"] == "35"
    assert decl["P_11"] == "5000" and decl["P_12"] == "5000"      # art. 28b service: P_11 and P_12
    assert (decl["P_27"], decl["P_28"]) == ("2000", "460")        # import of services, non-EU
    assert (decl["P_29"], decl["P_30"]) == ("3000", "690")        # import of services, EU art. 28b
    assert decl["P_37"] == "11000"                    # P_11 + P_19 + P_27 + P_29 (P_12 is not summed)
    assert decl["P_42"] == "5500"                     # input base of the four purchases


def test_record_level_markers_and_fields():
    xml = build()
    # domestic sale 23%: KSeF number, K_19 / K_20
    r = by_number(xml, "SprzedazWiersz", "DowodSprzedazy", "FS/2026/10/001")
    assert r["NrKSeF"] == "1234563218-20261005-0100001AF629-AF" and "BFK" not in r
    assert (r["K_19"], r["K_20"]) == ("1000.00", "230.00") and "KodKrajuNadaniaTIN" not in r
    # EU art. 28b service sale: K_11 and K_12, country code split from the VAT id, sale date differs
    r = by_number(xml, "SprzedazWiersz", "DowodSprzedazy", "FS/2026/10/002")
    assert (r["K_11"], r["K_12"]) == ("5000.00", "5000.00")
    assert (r["KodKrajuNadaniaTIN"], r["NrKontrahenta"], r["DataSprzedazy"]) == ("DE", "123456789", "2026-10-10")
    # import of services from a non-EU supplier: BFK on both rows, K_27/K_28 and the input in K_42/K_43
    r = by_number(xml, "SprzedazWiersz", "DowodSprzedazy", "INV-US-0001")
    assert r["BFK"] == "1" and (r["K_27"], r["K_28"]) == ("2000.00", "460.00") and r["NrKontrahenta"] == "brak"
    r = by_number(xml, "ZakupWiersz", "DowodZakupu", "INV-US-0001")
    assert r["BFK"] == "1" and (r["K_42"], r["K_43"]) == ("2000.00", "460.00")
    # import of services from an EU supplier (art. 28b): K_29/K_30 and input
    r = by_number(xml, "SprzedazWiersz", "DowodSprzedazy", "IE-2026-0042")
    assert (r["K_29"], r["K_30"]) == ("3000.00", "690.00") and r["KodKrajuNadaniaTIN"] == "IE"
    r = by_number(xml, "ZakupWiersz", "DowodZakupu", "IE-2026-0042")
    assert (r["K_42"], r["K_43"]) == ("3000.00", "690.00") and r["BFK"] == "1"
    # domestic purchase with a KSeF number; purchase outside KSeF with BFK
    r = by_number(xml, "ZakupWiersz", "DowodZakupu", "FV/2026/10/55")
    assert r["NrKSeF"].split("-")[0] == "7770000001" and "BFK" not in r
    r = by_number(xml, "ZakupWiersz", "DowodZakupu", "PAR-2026-10-77")
    assert r["BFK"] == "1" and "NrKSeF" not in r
    # numbering is sequential
    assert [x["LpSprzedazy"] for x in rows(xml, "SprzedazWiersz")] == ["1", "2", "3", "4"]
    assert [x["LpZakupu"] for x in rows(xml, "ZakupWiersz")] == ["1", "2", "3", "4"]


def test_foreign_document_without_invoice_is_di_with_wew():
    m = month_with()
    entry(m, "IE-2026-0042")["document_kind"] = "internal"
    xml = build(m)
    assert jpk_v7m.validate(xml) == []
    s = by_number(xml, "SprzedazWiersz", "DowodSprzedazy", "IE-2026-0042")
    z = by_number(xml, "ZakupWiersz", "DowodZakupu", "IE-2026-0042")
    assert s["DI"] == "1" and s["TypDokumentu"] == "WEW" and "BFK" not in s
    assert z["DI"] == "1" and z["DokumentZakupu"] == "WEW"


def test_import_of_goods_33a_customs_document_is_di_and_imp():
    m = month_with()
    m["purchases"].append({"number": "CUSTOMS-2026-0001", "vat_treatment": "import_goods_33a", "issue_date": "2026-10-15",
                           "counterparty_name": "Customs declaration", "net_pln": "800.00", "vat_pln": "184.00"})
    xml = build(m)
    assert jpk_v7m.validate(xml) == [] and jpk_v7m.consistency_issues(xml) == []
    s = by_number(xml, "SprzedazWiersz", "DowodSprzedazy", "CUSTOMS-2026-0001")
    z = by_number(xml, "ZakupWiersz", "DowodZakupu", "CUSTOMS-2026-0001")
    assert s["DI"] == "1" and (s["K_25"], s["K_26"]) == ("800.00", "184.00")
    assert z["DI"] == "1" and z["IMP"] == "1" and (z["K_42"], z["K_43"]) == ("800.00", "184.00")
    assert (declaration(xml)["P_25"], declaration(xml)["P_26"]) == ("800", "184")


def test_wnt_and_non_deductible_purchase():
    m = month_with()
    m["purchases"].append({"number": "WNT-1", "vat_treatment": "wnt", "issue_date": "2026-10-03", "counterparty_name": "Muster AG",
                           "counterparty_vat_id": "DE987654321", "net_pln": "100.00", "vat_pln": "23.00", "deductible": False})
    xml = build(m)
    assert jpk_v7m.validate(xml) == [] and jpk_v7m.consistency_issues(xml) == []
    s = by_number(xml, "SprzedazWiersz", "DowodSprzedazy", "WNT-1")
    assert s["BFK"] == "1" and (s["K_23"], s["K_24"]) == ("100.00", "23.00")
    assert all(r["DowodZakupu"] != "WNT-1" for r in rows(xml, "ZakupWiersz"))     # no input VAT when not deductible


def test_gtu_procedure_markers_and_fp_exclusion():
    m = month_with()
    entry(m, "FS/2026/10/001").update(gtu=["GTU_12", 13], procedures=["TP"])
    m["sales"].append({"number": "FP/1", "vat_treatment": "domestic_23", "issue_date": "2026-10-06", "ksef_marker": "BFK",
                       "doc_type": "FP", "net_pln": "50.00", "vat_pln": "11.50"})
    xml = build(m)
    assert jpk_v7m.validate(xml) == [] and jpk_v7m.consistency_issues(xml) == []
    r = by_number(xml, "SprzedazWiersz", "DowodSprzedazy", "FS/2026/10/001")
    assert (r["GTU_12"], r["GTU_13"], r["TP"]) == ("1", "1", "1")
    fp = by_number(xml, "SprzedazWiersz", "DowodSprzedazy", "FP/1")
    assert fp["TypDokumentu"] == "FP" and fp["K_20"] == "11.50"
    root = etree.fromstring(xml)
    ctrl = root.find(f"{q('Ewidencja')}/{q('SprzedazCtrl')}")
    assert ctrl.findtext(q("LiczbaWierszySprzedazy")) == "5"               # the row counts ...
    assert ctrl.findtext(q("PodatekNalezny")) == "1380.00"                 # ... its tax does not (art. 109 ust. 3d)
    assert declaration(xml)["P_20"] == "230"


def test_greek_counterparty_uses_el():
    m = month_with()
    entry(m, "FS/2026/10/002").update(counterparty_country="GR", counterparty_vat_id="123456789")
    xml = build(m)
    assert by_number(xml, "SprzedazWiersz", "DowodSprzedazy", "FS/2026/10/002")["KodKrajuNadaniaTIN"] == "EL"


def test_company_taxpayer():
    company = {"nip": "1234563218", "full_name": "Example Sp. z o.o.", "email": "office@example.com", "tax_office_code": "0202"}
    xml = build(taxpayer=company)
    assert jpk_v7m.validate(xml) == []
    assert etree.fromstring(xml).find(f"{q('Podmiot1')}/{q('OsobaNiefizyczna')}/{q('PelnaNazwa')}").text == "Example Sp. z o.o."


# ------------------------------------------------------------------ input checks

def test_correction_needs_reason_and_filing_must_not_have_one():
    with pytest.raises(ValueError, match="P_ORDZU"):
        build(purpose=2)
    xml = build(month_with(correction_reason="Added a purchase invoice received late"), purpose=2)
    assert jpk_v7m.validate(xml) == []
    assert etree.fromstring(xml).find(f"{q('Naglowek')}/{q('CelZlozenia')}").text == "2"
    assert declaration(xml)["P_ORDZU"].startswith("Added")
    with pytest.raises(ValueError, match="allowed only"):
        build(month_with(correction_reason="x"))


@pytest.mark.parametrize("period", ["2026-01", "2025-12", "2026-13", "26-10", "2026/10"])
def test_period_outside_the_schema_is_rejected(period):
    with pytest.raises(ValueError):
        build(month_with(period=period))


def test_invalid_input_is_rejected_loudly():
    bad_nip = dict(TAXPAYER, nip="1234563219")
    with pytest.raises(ValueError, match="NIP"):
        build(taxpayer=bad_nip)
    m = month_with()
    del entry(m, "FS/2026/10/001")["ksef_number"]
    with pytest.raises(ValueError, match="ksef_number"):
        build(m)                                                        # a domestic document needs a KSeF number or a marker
    m = month_with()
    entry(m, "INV-US-0001")["gtu"] = ["GTU_12"]
    with pytest.raises(ValueError, match="GTU"):
        build(m)
    m = month_with()
    entry(m, "FS/2026/10/001")["vat_treatment"] = "wnt"
    with pytest.raises(ValueError, match="not a sales treatment"):
        build(m)
    with pytest.raises(ValueError, match="not in the JPK_V7M"):
        jpk_v7m.build_jpk_v7m("2026-10", TAXPAYER, [], [], {"P_38": 0, "P_51": 0, "P_9": 1}, generated_at=STAMP)
    with pytest.raises(TypeError):
        build(month_with(sales=[dict(entry(MONTH, "FS/2026/10/001"), net_pln=1000.5)]))      # floats are not money


def test_json_numbers_are_read_as_decimal(tmp_path):
    text = (ROOT / "examples" / "jpk_v7m_month.example.json").read_text(encoding="utf-8").replace('"1000.00"', "1000.00")
    path = tmp_path / "month.json"
    path.write_text(text, encoding="utf-8")
    month = jpk_v7m._load_month(path)
    assert isinstance(month["sales"][0]["net_pln"], D)
    assert jpk_v7m.validate(build(month)) == []


def test_money_formatting():
    assert jpk_v7m._money_text("-0.001") == "0.00"
    assert jpk_v7m._money_text(D("1234.5")) == "1234.50"
    assert jpk_v7m._money_text("-12.345") == "-12.35"
    assert jpk_v7m._int_text("12") == "12"
    with pytest.raises(ValueError):
        jpk_v7m._int_text("12.5")


# ------------------------------------------------------------------ the validator is real (negative control)

def test_negative_control_broken_documents_fail_validation():
    good = build()
    assert jpk_v7m.validate(good) == []                                  # the control: the intact file passes

    def drop_buyer_number(root):
        el = next(root.iter(q("NrKontrahenta")))
        el.getparent().remove(el)

    def swap_k_order(root):
        row = next(root.iter(q("SprzedazWiersz")))
        k19, k20 = row.find(q("K_19")), row.find(q("K_20"))
        row.remove(k20)
        k19.addprevious(k20)

    def year_before_schema(root):
        next(root.iter(q("Rok"))).text = "2025"

    def bad_ksef_number(root):
        next(root.iter(q("NrKSeF"))).text = "123-NOT-A-KSEF-NUMBER"

    def amount_with_three_decimals(root):
        next(root.iter(q("K_19"))).text = "1000.001"

    def both_markers(root):
        row = next(root.iter(q("ZakupWiersz")))
        etree.SubElement(row.find(q("DataZakupu")).getparent(), q("DI"))

    def unknown_element(root):
        etree.SubElement(next(root.iter(q("Naglowek"))), q("Nonsense")).text = "x"

    for broken in (drop_buyer_number, swap_k_order, year_before_schema, bad_ksef_number,
                   amount_with_three_decimals, both_markers, unknown_element):
        errors = jpk_v7m.validate(tamper(good, broken))
        assert errors, f"{broken.__name__} must fail validation"
        assert all(e.startswith("line ") for e in errors)
    assert any("NrKontrahenta" in e or "K_19" in e or "LpSprzedazy" in e or "expected" in e.lower()
               for e in jpk_v7m.validate(tamper(good, drop_buyer_number)))
    assert jpk_v7m.validate(b"<not-xml") and jpk_v7m.validate(b"<JPK/>")        # malformed and wrong root


def test_validator_error_names_the_offending_element():
    good = build()
    errors = jpk_v7m.validate(tamper(good, lambda r: setattr(next(r.iter(q("Rok"))), "text", "2025")))
    assert any("Rok" in e for e in errors)


def test_schema_loads_offline_from_the_catalog():
    resolver = jpk_v7m.CatalogResolver()
    schema = jpk_v7m.load_schema(resolver)
    assert schema is not None
    imports = set(jpk_v7m.catalog()["imports"])
    assert len(imports) == 3 and set(resolver.resolved) == imports        # all three imports came from local files
    for name in jpk_v7m.catalog()["imports"].values():
        assert (jpk_v7m.SCHEMA_DIR / name).is_file()
    assert resolver.resolve("http://example.invalid/other.xsd", None, None) is None          # nothing else is resolved
    declared = re.findall(r'schemaLocation="([^"]+)"', (jpk_v7m.SCHEMA_DIR / "JPK_V7M_3.xsd").read_text(encoding="utf-8"))
    assert set(declared) == imports                                       # the catalog covers every import of the XSD


# ------------------------------------------------------------------ names and formulas come from the XSD

def test_rulebook_field_names_exist_in_the_xsd():
    order = jpk_v7m._orders()
    decl, srow, prow = set(order["declaration"]), set(order["sales"]), set(order["purchase"])
    f = vat.FIELDS
    for treatment, m in {**f["sales"], **f["reverse_charge_purchases"], **f["purchases"]}.items():
        names = jpk_v7m._as_list(m["net"]) + ([m["vat"]] if "vat" in m else []) + list(m.get("input", []))
        for p in names:
            assert p in decl, f"{treatment}: {p} is not a declaration field of the XSD"
            k = jpk_v7m._k(p)
            assert k in srow | prow, f"{treatment}: {k} is not an ewidencja field of the XSD"
    for key in ("output_vat", "carryover_from_previous", "input_vat_total", "to_pay", "surplus", "surplus_carried_forward"):
        assert f["totals"][key] in decl
    for name in ("NrKSeF", "OFF", "BFK", "DI"):
        assert name in srow and name in prow
    assert "IMP" in prow and "IMP" not in srow


def test_control_formulas_match_the_xsd_documentation():
    tree = etree.parse(str(jpk_v7m.SCHEMA_DIR / "JPK_V7M_3.xsd"))
    xsd = "{http://www.w3.org/2001/XMLSchema}"

    def doc(name):
        el = next(e for e in tree.iter(xsd + "element") if e.get("name") == name)
        return el.find(f"{xsd}annotation/{xsd}documentation").text

    def split(text):
        head, _, tail = text.partition("pomniejszona o")
        return re.findall(r"[PK]_\d+", head), re.findall(r"[PK]_\d+", tail)

    assert split(doc("PodatekNalezny")) == (list(jpk_v7m.SALES_TAX_PLUS), list(jpk_v7m.SALES_TAX_MINUS))
    assert split(doc("PodatekNaliczony")) == (list(jpk_v7m.PURCHASE_TAX), [])
    assert split(doc("P_38").split("Suma kwot z")[1]) == (list(jpk_v7m.P38_PLUS), list(jpk_v7m.P38_MINUS))
    assert split(doc("P_37").split("Suma kwot z")[1])[0] == list(jpk_v7m.P37_BASES)
    assert split(doc("P_48").split("Suma kwot z")[1])[0] == list(jpk_v7m.P48_PARTS)


def test_element_order_is_read_from_the_xsd():
    order = jpk_v7m._orders()
    assert order["sales"][0] == "LpSprzedazy" and order["purchase"][0] == "LpZakupu"
    assert order["declaration"][0] == "P_10" and order["declaration"][-1] == "P_ORDZU"
    assert "GTU_13" in order["gtu"] and order["procedures"][0] == "WSTO_EE" and order["procedures"][-1] == "B_MPV_PROWIZJA"


# ------------------------------------------------------------------ consistency checks (beyond the XSD)

def test_consistency_check_catches_a_declaration_that_disagrees_with_the_records():
    good = build()
    assert jpk_v7m.consistency_issues(good) == []
    # still schema-valid, but the declaration no longer matches the ewidencja
    bad = tamper(good, lambda r: setattr(next(r.iter(q("P_20"))), "text", "300"))
    assert jpk_v7m.validate(bad) == []
    issues = jpk_v7m.consistency_issues(bad)
    assert any("P_20" in i for i in issues) and any("P_38" in i for i in issues)
    bad = tamper(good, lambda r: setattr(next(r.iter(q("PodatekNaliczony"))), "text", "1.00"))
    assert any("PodatekNaliczony" in i for i in jpk_v7m.consistency_issues(bad))


# ------------------------------------------------------------------ command line

def test_cli_writes_a_valid_file_and_validates_files(tmp_path, capsys):
    out = tmp_path / "JPK.xml"
    argv = ["--input", str(ROOT / "examples" / "jpk_v7m_month.example.json"),
            "--taxpayer", str(ROOT / "examples" / "taxpayer.example.yaml"), "--out", str(out), "--generated-at", STAMP]
    assert jpk_v7m.main(argv) == 0
    assert "valid against the JPK_V7M(3) XSD" in capsys.readouterr().out
    assert out.read_bytes() == build()                                   # deterministic for a fixed timestamp
    assert jpk_v7m.main(["--validate", str(out)]) == 0
    broken = tmp_path / "broken.xml"
    broken.write_bytes(tamper(out.read_bytes(), lambda r: setattr(next(r.iter(q("Rok"))), "text", "2025")))
    assert jpk_v7m.main(["--validate", str(broken)]) == 1
    assert "INVALID" in capsys.readouterr().err


def test_cli_reports_input_errors(tmp_path, capsys):
    month = copy.deepcopy(MONTH)
    month["period"] = "2026-01"
    path = tmp_path / "month.json"
    path.write_text(json.dumps(month), encoding="utf-8")
    code = jpk_v7m.main(["--input", str(path), "--taxpayer", str(ROOT / "examples" / "taxpayer.example.yaml"),
                         "--out", str(tmp_path / "x.xml")])
    assert code == 2 and "ERROR" in capsys.readouterr().err and not (tmp_path / "x.xml").exists()
