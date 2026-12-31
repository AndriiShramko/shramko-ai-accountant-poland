"""VAT-UE(5): the lines of the form from the documents of a month, and the XML. Invented data only: the VAT numbers are built
here with a valid check digit and belong to nobody, the amounts are in PLN, so nothing touches the network."""
import copy
import json
import re
from pathlib import Path

import pytest
import yaml
from lxml import etree

from shramko_ksiegowy import jpk_v7m, ledger as L, vat, vat_ue
from shramko_ksiegowy.close import close_month
from tests.ksef_helpers import checked, pulled

ROOT = Path(__file__).resolve().parent.parent
TAXPAYER = yaml.safe_load((ROOT / "examples" / "taxpayer.example.yaml").read_text(encoding="utf-8"))


def de(first8: str) -> str:
    """A German VAT ID with its check digit (ISO 7064, MOD 11,10)."""
    p = 10
    for c in first8:
        s = (int(c) + p) % 10 or 10
        p = 2 * s % 11
    return "DE" + first8 + str((11 - p) % 10)


def be(first8: str) -> str:
    """A Belgian VAT ID with its two check digits (97 minus the remainder)."""
    return f"BE{first8}{97 - int(first8) % 97:02d}"


ANNA, BERT, CLARA = de("11122233"), de("44455566"), be("01112223")
STATE = {"period": "2026-09", "cumulative_income_before": "40000", "advances_due_before": "1200", "depreciation_month": "0",
         "vat_carryover": "0", "vat_carryover_source": "assumed 0: invented month"}


def doc(number, net, vat_id=ANNA, treatment="services_eu_28b", **more):
    pit = {"pit": "cost"} if treatment == "wnt" else {"pit": "revenue"}
    return {"number": number, "issue_date": "2026-09-10", "currency": "PLN", "net": net, "vat": "0", "vat_treatment": treatment,
            "counterparty_name": "Example GmbH", "counterparty_vat_id": vat_id, "ksef_marker": "BFK", **pit, **more}


MONTH = [
    doc("FS/1", "100.25"), doc("FS/2", "200.25"),                        # one customer, two services: 300.50
    doc("FS/3", "700.49", CLARA),                                        # another customer
    doc("FS/4", "500.10", treatment="wdt"),                              # the first customer again, but goods
    doc("WNT/1", "300.00", BERT, "wnt"), doc("WNT/2", "0.49", BERT, "wnt"),
    {"number": "FS/5", "issue_date": "2026-09-11", "currency": "PLN", "net": "100.00", "vat": "23.00", "pit": "revenue",
     "vat_treatment": "domestic_23", "counterparty_name": "Klient Testowy", "ksef_marker": "BFK"},
]


def closed(register=MONTH, period="2026-09", final=True):
    result = close_month(register, dict(STATE, period=period), final=final)
    result["rulebook"] = {"draft": False, "not_verified": []}
    return result


def lines_of(register):
    jpk = closed(register)["jpk_input"]
    return vat_ue.form_lines(vat_ue.documents(jpk["sales"], jpk["purchases"]))


def short(lines):
    return [(x["part"], x["country"] + x["vat_number"], x["amount"]) for x in lines]


# ------------------------------------------------------------------ lines of the form

def test_one_line_per_customer_and_kind_in_whole_zloty():
    assert short(lines_of(MONTH)) == [("C", ANNA, "500"), ("D", BERT, "300"), ("E", CLARA, "700"), ("E", ANNA, "301")]
    before = closed()["vat_ue"]                                          # the close keeps what it had: a line per document, with grosze
    assert len(before) == 6 and {"part": "E", "vat_id": ANNA, "net_pln": "100.25"} in before


def test_the_short_numbers_of_romania_and_northern_ireland_are_customers():
    """VIES, questions and answers, Q11: Romania 2 to 10 digits, XIGD999 and XIHA999; no other country is under 8."""
    register = [doc("FS/1", "10.00", "RO12"), doc("FS/2", "20.00", "RO 1234567"), doc("FS/3", "30.00", "RO1234567890"),
                doc("FS/4", "40.00", "XIGD123", "wdt", counterparty_country="GB")]
    lines = made(register, jpk_xml=jpk_file(register))["lines"]           # through the close, the JPK file and both schemas
    assert short(lines) == [("C", "XIGD123", "40"), ("E", "RO12", "10"), ("E", "RO1234567", "20"), ("E", "RO1234567890", "30")]
    for wrong in ("RO1", "RO12345678901", "ROAB12", "DE1234567", "XIAB123", "BE1234567890123"):
        with pytest.raises(ValueError, match="EU VAT ID"):
            lines_of([doc("FS/1", "10.00", wrong, "wdt")])


def test_a_firm_of_northern_ireland_has_one_number_in_both_files():
    register = [doc("FS/1", "10.00", "XI" + ANNA[2:], "wdt", counterparty_country="GB")]
    assert short(made(register, jpk_xml=jpk_file(register))["lines"]) == [("C", "XI" + ANNA[2:], "10")]


def test_the_documents_behind_a_line_stay_in_reach():
    line = next(x for x in lines_of(MONTH) if x["part"] == "E" and x["country"] == "DE")
    assert line["documents"] == ["FS/1", "FS/2"] and line["net_pln"] == "300.50"


@pytest.mark.parametrize("nets, total", [
    (("100.25", "100.25"), "201"),                                       # rounded one by one: 200
    (("100.50", "100.50"), "201"),                                       # rounded one by one: 202
    (("100.24", "100.25"), "200"), (("100.49",), "100"), (("100.50",), "101"),
])
def test_the_sum_is_rounded_once(nets, total):
    assert [x["amount"] for x in lines_of([doc(f"FS/{i}", net) for i, net in enumerate(nets)])] == [total]


def test_the_same_number_written_in_two_ways_is_one_customer():
    spaced = f"{ANNA[:2].lower()} {ANNA[2:5]}.{ANNA[5:8]}-{ANNA[8:]}"
    assert short(lines_of([doc("FS/1", "10.00"), doc("FS/2", "20.00", spaced)])) == [("E", ANNA, "30")]


def test_a_correction_lowers_the_line_of_its_month():
    register = [doc("FS/1", "1000.00"), doc("FK/1", "-200.60", correction_of="FS/0")]
    assert short(lines_of(register)) == [("E", ANNA, "799")]             # 799.40
    below, zero = lines_of([doc("FK/1", "-200.60")]), lines_of([doc("FS/1", "50.00"), doc("FK/1", "-50.00")])
    assert short(below) == [("E", ANNA, "-201")] and short(zero) == [("E", ANNA, "0")]
    assert "below zero" in vat_ue.remarks(below, [])[0] and "comes to 0" in vat_ue.remarks(zero, [])[0]
    assert vat_ue.remarks(lines_of(MONTH), closed()["jpk_input"]["sales"]) == []
    assert short(lines_of([doc("FK/1", "-0.40")])) == [("E", ANNA, "0")]  # never "-0"


def test_a_triangular_purchase_has_a_line_of_its_own():
    lines = lines_of([doc("WNT/1", "100.00", BERT, "wnt"), doc("WNT/2", "50.00", BERT, "wnt", procedures=["TT_WNT"])])
    assert [(x["amount"], x["triangular"]) for x in lines] == [("100", False), ("50", True)]


@pytest.mark.parametrize("change, words", [
    ({"vat_treatment": None}, "no kind of transaction"), ({"vat_treatment": "service"}, "no kind of transaction"),
    ({"counterparty_vat_id": None}, "EU VAT ID"), ({"counterparty_vat_id": "DE12"}, "EU VAT ID"),
    ({"counterparty_vat_id": "PL1234563218"}, "EU VAT ID"), ({"counterparty_country": "FR"}, "does not match"),
    ({"counterparty_vat_id": "XI" + ANNA[2:]}, "XI is for goods only"),
    ({"procedures": ["TT_D"]}, "triangular"), ({"procedures": ["TT_WNT"]}, "triangular"),
])
def test_a_document_without_a_certain_place_is_refused(change, words):
    (entry,) = closed([doc("FS/1", "10.00")])["jpk_input"]["sales"]
    assert vat_ue.documents([entry], [])
    with pytest.raises(ValueError, match=words):
        vat_ue.documents([{**entry, **change}], [])


def test_a_service_to_an_eu_firm_outside_the_form_is_named():
    sales = closed([doc("FS/1", "10.00", treatment="services_outside_pl")])["jpk_input"]["sales"]
    assert vat_ue.documents(sales, []) == [] and "art. 28b" in vat_ue.remarks([], sales)[0]
    outside = dict(copy.deepcopy(sales[0]), counterparty_vat_id="US123456789")
    assert vat_ue.remarks([], [outside]) == []


def test_every_treatment_of_the_field_map_has_its_part():
    assert set(vat_ue.PART_OF) == vat.VAT_UE_TREATMENTS and set(vat_ue.PART_OF.values()) == set(vat_ue.PARTS)
    fields = {**vat.FIELDS["sales"], **vat.FIELDS["reverse_charge_purchases"]}
    for treatment, part in vat_ue.PART_OF.items():
        assert jpk_v7m._as_list(fields[treatment]["net"])[-1] == vat_ue.JPK_FIELD[part]


# ------------------------------------------------------------------ the XML and its schema

def made(register=MONTH, **more):
    return vat_ue.from_close(closed(register), TAXPAYER, **more)


def texts(xml, name):
    return [el.text for el in etree.fromstring(xml).iter(f"{{*}}{name}")]


def test_the_month_becomes_a_valid_file():
    xml = made()["xml"]
    assert vat_ue.validate(xml) == []
    assert [texts(xml, n) for n in ("Rok", "Miesiac", "CelZlozenia", "KodUrzedu", "NIP")] == [["2026"], ["9"], ["1"], ["0202"], [TAXPAYER["nip"]]]
    head = etree.fromstring(xml).find(f"{{{vat_ue.NS}}}Naglowek/{{{vat_ue.NS}}}KodFormularza")
    assert (head.text, head.get("kodSystemowy"), head.get("wersjaSchemy")) == ("VAT-UE", "VAT-UE (5)", "2-0E")
    assert short(vat_ue.read_back(xml)) == short(lines_of(MONTH))
    assert (texts(xml, "P_Dc"), texts(xml, "P_Nc"), texts(xml, "P_Uc")) == (["500"], ["300"], ["700", "301"])
    assert texts(xml, "P_Dd") == texts(xml, "P_Nd") == ["1"]
    assert TAXPAYER["email"].encode() not in xml                          # the form has no place for it


def test_a_company_a_minus_a_zero_and_a_triangular_mark_pass_the_schema():
    company = {"nip": "1234563218", "full_name": "Example Sp. z o.o.", "tax_office_code": "0202"}
    register = [doc("FK/1", "-200.60"), doc("FS/1", "5.00", CLARA), doc("FK/2", "-5.00", CLARA), doc("WNT/1", "50.00", BERT, "wnt"),
                doc("WNT/2", "50.00", BERT, "wnt", procedures=["TT_WNT"])]
    xml = vat_ue.from_close(closed(register), company)["xml"]
    assert vat_ue.validate(xml) == [] and texts(xml, "P_Uc") == ["0", "-201"] and texts(xml, "P_Nd") == ["1", "2"]
    assert texts(xml, "PelnaNazwa") == ["Example Sp. z o.o."]


def test_negative_control_the_lines_of_the_close_are_not_the_form():
    """What was typed or read from `vat_ue` of close.json before: a line per document, with grosze. The schema refuses both."""
    old = [{"part": x["part"], "country": x["vat_id"][:2], "vat_number": x["vat_id"][2:], "amount": x["net_pln"]} for x in closed()["vat_ue"]]
    with pytest.raises(ValueError, match="whole złoty"):
        vat_ue.build_vat_ue("2026-09", TAXPAYER, old)
    whole = [dict(x, amount=x["amount"].split(".")[0]) for x in old]
    errors = vat_ue.validate(vat_ue.build_vat_ue("2026-09", TAXPAYER, whole, validate_output=False))
    assert {name for e in errors for name in ("kluczPozycjaUslugi", "kluczPozycjaNabycia") if name in e} == {"kluczPozycjaUslugi", "kluczPozycjaNabycia"}
    with_grosze = made()["xml"].replace(b">301<", b">300.50<")
    assert any("P_Uc" in e for e in vat_ue.validate(with_grosze))
    assert vat_ue.validate(b"<not-xml") and vat_ue.validate(b"<Deklaracja/>")
    with pytest.raises(ValueError, match="does not validate"):
        vat_ue.build_vat_ue("2026-09", TAXPAYER, whole)


def test_schema_loads_offline_from_the_catalog():
    resolver = jpk_v7m.CatalogResolver(vat_ue.SCHEMA_DIR)
    assert jpk_v7m.load_schema(resolver) is not None
    catalog = jpk_v7m.catalog(vat_ue.SCHEMA_DIR)
    assert set(resolver.resolved) == set(catalog["imports"]) and catalog["targetNamespace"] == vat_ue.NS
    declared = {u for f in vat_ue.SCHEMA_DIR.glob("*.xsd") for u in re.findall(r'schemaLocation="([^"]+)"', f.read_text(encoding="utf-8"))}
    assert declared == set(catalog["imports"])                            # nothing is left for the network


# ------------------------------------------------------------------ refusals

@pytest.mark.parametrize("change, words", [
    ({"mode": "draft"}, "not final"), ({"mode": None}, "not final"),
    ({"rulebook": {"draft": True, "not_verified": ["vat.x 2026: unverified"]}}, "not verified"),
    ({"vat": {}}, "disagree"),
])
def test_only_a_final_close_that_agrees_gives_a_file(change, words):
    with pytest.raises(ValueError, match=words):
        vat_ue.from_close({**closed(), **change}, TAXPAYER)


def test_a_month_without_eu_lines_and_a_filed_month_give_no_file():
    with pytest.raises(ValueError, match="no VAT-UE is due"):
        made(MONTH[-1:])
    filed = [{"form": "JPK_V7M", "upo": "UPO-1", "submitted_on": "2026-10-20"}, {"form": "VAT-UE", "upo": "UPO-2", "submitted_on": "2026-10-20"}]
    assert made(filings=filed[:1])["xml"]
    with pytest.raises(ValueError, match="VAT-UEK"):
        made(filings=filed)
    with pytest.raises(ValueError, match="stale"):
        made(stale=["stale close: the register changed"])


@pytest.mark.parametrize("period, taxpayer, line, words", [
    ("2020-12", {}, {}, "from 2021-01"), ("2026-13", {}, {}, "YYYY-MM"), ("2026-09", {"nip": TAXPAYER["nip"][:-1] + "9"}, {}, "NIP"),
    ("2026-09", {"tax_office_code": "9"}, {}, "KodUrzedu"), ("2026-09", {}, {"part": None}, "needs its part"),
    ("2026-09", {}, {"part": "F"}, "needs its part"), ("2026-09", {}, {"country": "US"}, "P_Ua"),
])
def test_the_builder_refuses_what_the_form_does_not_take(period, taxpayer, line, words):
    lines = [{**lines_of([doc("FS/1", "10.00")])[0], **line}]
    with pytest.raises(ValueError, match=words):
        vat_ue.build_vat_ue(period, {**TAXPAYER, **taxpayer}, lines)


# ------------------------------------------------------------------ agreement with JPK_V7M

def jpk_file(register=MONTH, period="2026-09"):
    return jpk_v7m.build_from_month(closed(register, period)["jpk_input"], TAXPAYER, generated_at="2026-10-20T10:00:00Z")


def test_the_lines_agree_with_the_jpk_file_customer_by_customer():
    assert made(jpk_xml=jpk_file())["remarks"] == []
    fewer = jpk_file([x for x in MONTH if x["number"] != "FS/2"])
    with pytest.raises(ValueError, match=rf"part E, {ANNA}: the documents come to 300\.50, K_12 of the JPK file to 100\.25"):
        made(jpk_xml=fewer)
    swapped = copy.deepcopy(MONTH)                                        # the same total, another customer: only the rows show it
    swapped[1]["counterparty_vat_id"] = CLARA
    with pytest.raises(ValueError) as told:
        made(jpk_xml=jpk_file(swapped))
    assert ANNA in str(told.value) and CLARA in str(told.value) and "P_12" not in str(told.value)
    with pytest.raises(ValueError, match="for 2026-10, not for 2026-09"):
        made(jpk_xml=jpk_file(period="2026-10"))
    with pytest.raises(ValueError, match="not a valid JPK_V7M"):
        made(jpk_xml=made()["xml"])


@pytest.mark.parametrize("field", ["P_12", "P_21", "P_23"])
def test_a_field_of_the_close_that_differs_stops_the_file(field):
    close_result = closed()
    close_result["vat"][field] = str(int(close_result["vat"][field]) + 1)
    with pytest.raises(ValueError, match=field):
        vat_ue.from_close(close_result, TAXPAYER)


def test_rounding_of_the_lines_is_not_a_difference():
    register = [doc("FS/1", "0.50"), doc("FS/2", "0.50", BERT), doc("FS/3", "0.50", CLARA)]
    done = made(register, jpk_xml=jpk_file(register))
    assert [x["amount"] for x in done["lines"]] == ["1", "1", "1"] and closed(register)["vat"]["P_12"] == "2"


# ------------------------------------------------------------------ command line

@pytest.fixture
def home(tmp_path, monkeypatch):
    monkeypatch.setenv("SHRAMKO_KSIEGOWY_CONFIG", str(tmp_path / "no-config.yaml"))
    monkeypatch.delenv("SHRAMKO_LEDGER_HOME", raising=False)
    return tmp_path / "ledger"


def test_from_the_ledger_to_a_file(home, tmp_path, capsys):
    out, taxpayer = tmp_path / "VAT-UE.xml", str(ROOT / "examples" / "taxpayer.example.yaml")
    argv = ["--home", str(home), "--period", "2026-09", "--taxpayer", taxpayer, "--out", str(out)]
    with L.Ledger(home, write=True) as led:
        led.import_register(MONTH, "2026-09", state=STATE)
        pulled(home, "2026-09")
        checked(home, "2026-09", MONTH)
        led.run_close("2026-09")
    assert vat_ue.main(argv) == 2 and "not final" in capsys.readouterr().err and not out.exists()
    with L.Ledger(home, write=True) as led:
        led.run_close("2026-09", final=True)
        assert led.required_forms("2026-09") == ["JPK_V7M", "VAT-UE"]
    jpk = tmp_path / "JPK.xml"
    jpk.write_bytes(jpk_file())
    assert vat_ue.main([*argv, "--jpk", str(jpk)]) == 0
    said = capsys.readouterr().out
    assert f"part E  DE {ANNA[2:]}  301 PLN  (300.50: FS/1, FS/2)" in said and "not signed and not sent" in said and "CHECK" not in said
    assert vat_ue.main(["--validate", str(out)]) == 0 and "301 PLN" in capsys.readouterr().out
    out.write_bytes(out.read_bytes().replace(b">301<", b">300.50<"))
    assert vat_ue.main(["--validate", str(out)]) == 1 and "INVALID" in capsys.readouterr().err
    out.unlink()
    with L.Ledger(home, write=True) as led:
        led.import_register([doc("FS/9", "1.00")], "2026-09", reason="a late invoice")
    assert vat_ue.main(argv) == 2 and "stale" in capsys.readouterr().err and not out.exists()


def test_from_a_close_file_the_register_must_be_the_same(home, tmp_path, capsys):
    result, register = closed(), [L.normalize_entry(x) for x in MONTH]
    result["inputs"] = {"register_sha256": L.sha256(L.canonical(register))}
    names = {"close.json": result, "register.json": MONTH, "other.json": MONTH[:-1]}
    for name, content in names.items():
        (tmp_path / name).write_text(json.dumps(content), encoding="utf-8")
    out = tmp_path / "VAT-UE.xml"
    argv = ["--close", str(tmp_path / "close.json"), "--taxpayer", str(ROOT / "examples" / "taxpayer.example.yaml"), "--out", str(out)]
    assert vat_ue.main([*argv, "--register", str(tmp_path / "other.json")]) == 2 and "stale close" in capsys.readouterr().err
    assert vat_ue.main([*argv, "--register", str(tmp_path / "register.json")]) == 0
    assert "not compared with a JPK_V7M file" in capsys.readouterr().out and vat_ue.validate(out.read_bytes()) == []
    with pytest.raises(SystemExit):
        vat_ue.main(argv)                                                 # without the register nobody knows if the close is current
