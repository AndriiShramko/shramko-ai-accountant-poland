"""FA(3) builder: the three buyer kinds against the official XSD, the amounts, the refusals, the numbering.
All parties are invented; NIPs are built at run time."""
from datetime import datetime, timezone
from decimal import Decimal

import pytest
from lxml import etree

from shramko_ksiegowy import fa3
from tests.ksef_helpers import synthetic_nip

F = {"f": fa3.NS}
XSD = fa3.xsd_dir()
needs_xsd = pytest.mark.skipif(not XSD or not (XSD / fa3.XSD_NAME).exists(),
                               reason="FA(3) XSD not found: set SHRAMKO_FA3_XSD_DIR or `ksef.xsd_dir` in the private "
                                      "config (scripts/fetch_fa3_xsd.py downloads it)")
CREATED = datetime(2030, 3, 20, 12, 0, tzinfo=timezone.utc)


def seller():
    return {"nip": synthetic_nip("123456788"), "name": "Jan Testowy Usługi (dane fikcyjne)",
            "address": {"line1": "ul. Przykładowa 1", "line2": "00-001 Warszawa", "country": "PL"}}


def spec(buyer, lines, currency="EUR"):
    return {"number": "TEST/5/03/2030", "issue_date": "2030-03-20", "sale_date": "2030-03-15", "currency": currency,
            "seller": seller(), "buyer": buyer, "lines": lines}


def tree(xml):
    return etree.fromstring(xml)


def text(root, path):
    el = root.find(path, F)
    return None if el is None else el.text


EU_BUYER = {"kind": "eu", "vat_id": "DE123456789", "name": "Example GmbH (invented)",
            "address": {"line1": "Beispielweg 1", "line2": "10000 Musterstadt", "country": "DE"}}
PL_LINES = [{"description": "Usługa testowa", "quantity": "1", "unit_price": "100", "rate": 23},
            {"description": "Książka", "quantity": "2", "unit_price": "10.50", "rate": "8"},
            {"description": "Bilet", "quantity": "3", "unit_price": "3.33", "rate": "5%"}]


@needs_xsd
def test_polish_business_gets_the_rate_fields_and_passes_the_xsd():
    buyer = {"kind": "pl", "nip": synthetic_nip("987654321"), "name": "Kupiec Sp. z o.o. (fikcyjna)",
             "address": {"line1": "ul. Testowa 2", "line2": "30-001 Kraków"}}
    xml = fa3.build(spec(buyer, PL_LINES, "PLN"), created=CREATED)
    assert fa3.validate(xml, XSD) == []
    r = tree(xml)
    assert text(r, "f:Podmiot2/f:DaneIdentyfikacyjne/f:NIP") == buyer["nip"]
    assert [text(r, f"f:Fa/f:{k}") for k in ("P_13_1", "P_14_1", "P_13_2", "P_14_2", "P_13_3", "P_14_3")] == \
        ["100.00", "23.00", "21.00", "1.68", "9.99", "0.50"]
    assert text(r, "f:Fa/f:P_15") == "156.17"
    assert [w.findtext("f:P_12", namespaces=F) for w in r.findall("f:Fa/f:FaWiersz", F)] == ["23", "8", "5"]
    assert text(r, "f:Fa/f:Adnotacje/f:P_18") == "2"
    assert text(r, "f:Podmiot2/f:JST") == "2" and text(r, "f:Podmiot2/f:GV") == "2"


@needs_xsd
def test_eu_business_gets_np_ii_reverse_charge_and_passes_the_xsd():
    lines = [{"description": "Usługa testowa", "unit": "szt.", "quantity": "2", "unit_price": "10.10"}]
    xml = fa3.build(spec(EU_BUYER, lines), created=CREATED)
    assert fa3.validate(xml, XSD) == []
    r = tree(xml)
    assert text(r, "f:Podmiot2/f:DaneIdentyfikacyjne/f:KodUE") == "DE"
    assert text(r, "f:Podmiot2/f:DaneIdentyfikacyjne/f:NrVatUE") == "123456789"       # no prefix
    assert text(r, "f:Fa/f:P_13_9") == "20.20" and text(r, "f:Fa/f:P_15") == "20.20"
    assert text(r, "f:Fa/f:FaWiersz/f:P_12") == "np II"
    assert text(r, "f:Fa/f:Adnotacje/f:P_18") == "1"
    assert r.find("f:Fa/f:P_14_1", F) is None
    assert text(r, "f:Podmiot2/f:JST") == "2" and text(r, "f:Podmiot2/f:GV") == "2"


@needs_xsd
def test_a_one_line_address_in_the_spec_is_accepted():
    buyer = dict(EU_BUYER, address="Beispielweg 1, 10000 Musterstadt", country="DE")
    xml = fa3.build(spec(buyer, [{"description": "Usługa", "quantity": "1", "unit_price": "10"}], "USD"), created=CREATED)
    assert fa3.validate(xml, XSD) == []
    assert text(tree(xml), "f:Podmiot2/f:Adres/f:AdresL1") == "Beispielweg 1, 10000 Musterstadt"

@needs_xsd
@pytest.mark.parametrize("tax_id", ["98-7654321", None])
def test_non_eu_business_gets_np_i_with_nrid_or_brakid_and_passes_the_xsd(tax_id):
    buyer = {"kind": "non_eu", "country": "US", "name": "Example Media LLC (fictitious)", "reverse_charge": False,
             "address": {"line1": "1 Example Ave", "line2": "Springfield"}}
    if tax_id:
        buyer["tax_id"] = tax_id
    lines = [{"description": "consulting", "quantity": "1.5", "unit_price": "40"}]
    xml = fa3.build(spec(buyer, lines, "USD"), created=CREATED)
    assert fa3.validate(xml, XSD) == []
    r = tree(xml)
    ident = "f:Podmiot2/f:DaneIdentyfikacyjne/"
    if tax_id:
        assert text(r, ident + "f:KodKraju") == "US" and text(r, ident + "f:NrID") == tax_id
    else:
        assert text(r, ident + "f:BrakID") == "1"
    assert text(r, "f:Fa/f:P_13_8") == "60.00" and text(r, "f:Fa/f:FaWiersz/f:P_12") == "np I"
    assert text(r, "f:Fa/f:Adnotacje/f:P_18") == "2"


@needs_xsd
def test_xsd_catches_a_broken_invoice():
    xml = fa3.build(spec(EU_BUYER, [{"description": "x", "quantity": "1", "unit_price": "1"}]), created=CREATED)
    broken = xml.replace(b"<P_15>", b"<P_99>1</P_99><P_15>")
    assert fa3.validate(broken, XSD)


@pytest.mark.parametrize("change, message", [
    (lambda s: s.update(currency="EUR") or s["buyer"].update(kind="pl", nip=synthetic_nip("987654321")) or
     [ln.update(rate=23) for ln in s["lines"]], "P_14_xW"),
    (lambda s: s["buyer"].update(kind="non_eu", country="US"), "reverse_charge"),
    (lambda s: s["buyer"].update(vat_id="PL" + synthetic_nip("987654321")), "EU VAT ID"),
    (lambda s: s["lines"][0].update(rate=23), "np"),
    (lambda s: s["lines"][0].update(unit_price=1.5), "not float"),
    (lambda s: s["buyer"].update(kind="non_eu", country="DE", reverse_charge=False), "outside the EU"),
])
def test_refuses_specs_that_are_not_valid_invoices(change, message):
    s = spec(dict(EU_BUYER), [{"description": "x", "quantity": "1", "unit_price": "10"}])
    change(s)
    with pytest.raises(fa3.Fa3Error, match=message):
        fa3.build(s, created=CREATED)


def test_yaml_numbers_stay_exact_decimals(tmp_path):
    p = tmp_path / "inv.yaml"
    p.write_text("lines:\n  - unit_price: 10.10\n    quantity: 2\n", encoding="utf-8")
    loaded = fa3.load_spec(p)
    assert loaded["lines"][0]["unit_price"] == Decimal("10.10")
    assert isinstance(loaded["lines"][0]["unit_price"], Decimal)


def test_seller_comes_from_the_config_and_the_secrets_note_row(tmp_path, monkeypatch):
    nip = synthetic_nip("123456788")
    note = tmp_path / "secrets.md"
    note.write_text("| what | x | value |\n|---|---|---|\n| office address | CEIDG | "
                    "`ul. Wymyślona 5/7, 00-950 Warszawa; od 2026` |\n", encoding="utf-8")
    cfg = tmp_path / "cfg.yaml"
    cfg.write_text(f"own_vat_id: PL{nip}\n", encoding="utf-8")
    monkeypatch.setenv("SHRAMKO_KSIEGOWY_CONFIG", str(cfg))
    s = fa3.seller({}, {"secrets_note": str(note), "ksef": {"seller_name": "Firma Testowa",
                                                            "seller_address_row": "office address"}}, tmp_path)
    assert s["nip"] == "PL" + nip and s["name"] == "Firma Testowa"
    assert s["address"] == {"line1": "ul. Wymyślona 5/7", "line2": "00-950 Warszawa", "country": "PL"}
    with pytest.raises(fa3.Fa3Error) as err:
        fa3.address_from_note(note, "no such row")
    assert "Wymyślona" not in str(err.value)                 # the value is never echoed


def test_next_number_continues_own_sales_of_the_month():
    entries = [{"pit": "revenue", "number": "TEST/2/03/2030"}, {"pit": "revenue", "number": "TEST/6/03/2030"},
               {"pit": "revenue", "number": "TEST/8/02/2030"}, {"pit": "cost", "number": "OTHER/9/03/2030"}]
    assert fa3.next_number(entries, "2030-03-25") == "TEST/7/03/2030"
    assert fa3.next_number(entries, "2030-04-02") == "TEST/1/04/2030"
    assert fa3.next_number(entries, "2030-03-25", "NEW") == "NEW1/03/2030"
    assert fa3.next_number(entries, "2030-03-25", "") == "1/03/2030"


@pytest.mark.parametrize("numbers", [[], ["TEST/1/03/2030", "T1/03/2030"], ["TEST 2030 1"]])
def test_a_series_of_numbers_is_never_guessed(numbers):
    with pytest.raises(fa3.Fa3Error, match="invoice_prefix"):
        fa3.next_number([{"pit": "revenue", "number": n} for n in numbers], "2030-03-25")


@pytest.mark.parametrize("prefix,note", [("TEST/", False), ("TEST", True), (None, False)])
def test_a_slip_in_the_prefix_of_the_config_is_named(prefix, note, tmp_path, monkeypatch, capsys):
    from shramko_ksiegowy import ledger
    monkeypatch.setattr(ledger, "load_config", lambda: {"invoice_prefix": prefix} if prefix else {})
    ledger.Ledger(tmp_path / "books", write=True).close()
    monkeypatch.setattr(ledger.Ledger, "periods", lambda self: ["2030-03"])
    monkeypatch.setattr(ledger.Ledger, "register", lambda self, period: [{"pit": "revenue", "number": "TEST/6/03/2030"}, {"pit": "cost", "number": "TEST9/03/2030"}])
    assert fa3.main(["next-number", "--date", "2030-03-25", "--home", str(tmp_path / "books")]) == 0
    out = capsys.readouterr()
    assert out.out.strip() == ("TEST1/03/2030" if note else "TEST/7/03/2030") and ("NOTE: no own invoice" in out.err) == note


def test_parse_reads_back_what_build_wrote():
    xml = fa3.build(spec(EU_BUYER, [{"description": "x", "quantity": "2", "unit_price": "10.10"}]),
                    created=CREATED)
    info = fa3.parse(xml)
    assert info["buyer"]["kind"] == "eu" and info["buyer"]["id"] == "DE123456789"
    assert info["gross"] == "20.20" and info["reverse_charge"] is True and info["sums"] == {"P_13_9": "20.20"}
