"""JPK gateway send against a mocked MF gateway: encryption, the InitUpload with AuthData, the host allow-list, the
PROD guard, the record and the UPO, the DPAPI store. The mock decrypts what the client encrypts and answers like the
MF TEST gateway does with authorising data (an even NIP is verified, an odd one is not). Every value is invented;
NIPs are built at run time."""
import base64
import datetime as dt
import hashlib
import io
import json
import sys
import zipfile
from pathlib import Path

import pytest
import yaml

pytest.importorskip("requests")
pytest.importorskip("cryptography")

from cryptography.hazmat.primitives import padding as sympad                   # noqa: E402
from cryptography.hazmat.primitives.asymmetric import padding, rsa              # noqa: E402
from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes    # noqa: E402
from lxml import etree                                                          # noqa: E402

from shramko_ksiegowy import auth_store, jpk_send as js, jpk_v7m                 # noqa: E402
from tests.ksef_helpers import synthetic_nip                                    # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
EVEN = synthetic_nip("123456703")                  # check digit 8: the MF mock verifies an even NIP
ODD = synthetic_nip("123456700")                   # check digit 9: the MF mock answers 419 to an odd NIP
API = "https://test-e-dokumenty.mf.gov.pl/api/Storage/"
BLOB = "https://taxdocumentstorage05tst.blob.core.windows.net/c0/b0?sv=2020&sig=SAS-SECRET-0001"
REF = "cce3264600bb97b6000000b526f12c84"
NS = {"m": js.NS_INIT}


def auth(nip=EVEN, **kw):
    return {"nip": nip, "first_name": "Jan", "last_name": "Testowy", "birth_date": "1980-01-01", "amount": "0", **kw}


def jpk(tmp_path, nip=EVEN, name="jpk-test.xml"):
    month = json.loads((ROOT / "examples" / "jpk_v7m_month.example.json").read_text(encoding="utf-8"))
    taxpayer = yaml.safe_load((ROOT / "examples" / "taxpayer.example.yaml").read_text(encoding="utf-8"))
    taxpayer["nip"] = nip
    path = tmp_path / name
    path.write_bytes(jpk_v7m.build_from_month(month, taxpayer, generated_at="2030-03-20T10:00:00Z"))
    return path


def aes_decrypt(data, key, iv):
    d = Cipher(algorithms.AES(key), modes.CBC(iv)).decryptor()
    u = sympad.PKCS7(128).unpadder()
    return u.update(d.update(data) + d.finalize()) + u.finalize()


class Resp:
    def __init__(self, status, body=b""):
        self.status_code = status
        self.content = body if isinstance(body, bytes) else json.dumps(body).encode()
        self.text = self.content.decode("utf-8", "replace")

    def json(self):
        return json.loads(self.content)


class FakeGateway:
    """InitUploadSigned, Put Blob, FinishUpload, Status the way the MF TEST gateway answered on 31.12.2026."""

    def __init__(self, blob_url=BLOB, headers=None, pending=1):
        self.key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        self.calls, self.blob_url, self.pending = [], blob_url, pending
        self.headers = headers
        self.xml = self.auth = self.sha = None

    def request(self, method, url, headers=None, timeout=None, verify=None, allow_redirects=None, **kw):
        self.calls.append({"method": method, "url": url, "headers": dict(headers or {})})
        assert verify is True and allow_redirects is False
        if url == API + "InitUploadSigned":
            init = etree.fromstring(kw["data"])
            self.init = init
            sym = self.key.decrypt(base64.b64decode(init.findtext("m:EncryptionKey", namespaces=NS)), padding.PKCS1v15())
            self.sym = sym
            self.iv = base64.b64decode(init.findtext(".//m:IV", namespaces=NS))
            self.md5 = init.findtext(".//m:FileSignature/m:HashValue", namespaces=NS)
            self.sha = init.findtext("m:DocumentList/m:Document/m:HashValue", namespaces=NS)
            self.part = init.findtext(".//m:FileSignature/m:FileName", namespaces=NS)
            self.auth = aes_decrypt(base64.b64decode(init.findtext("m:AuthData", namespaces=NS)), sym, self.iv)
            hl = [{"Key": "Content-MD5", "Value": self.md5}, {"Key": "x-ms-blob-type", "Value": "BlockBlob"}]
            if self.headers == "lower":
                hl = [{"Key": h["Key"].lower() if i else h["Key"].upper(), "Value": h["Value"]} for i, h in enumerate(hl)]
            elif self.headers is not None:
                hl = self.headers
            return Resp(200, {"ReferenceNumber": REF, "TimeoutInSec": 900, "RequestToUploadFileList": [
                {"BlobName": "b0", "FileName": self.part, "Url": self.blob_url, "Method": "PUT", "HeaderList": hl}]})
        if url == self.blob_url and method == "PUT":
            sent = {k.lower(): v for k, v in headers.items()}
            assert base64.b64encode(hashlib.md5(kw["data"]).digest()).decode() == sent["content-md5"]
            with zipfile.ZipFile(io.BytesIO(aes_decrypt(kw["data"], self.sym, self.iv))) as z:
                self.xml = z.read(z.namelist()[0])
            return Resp(201)
        if url == API + "FinishUpload":
            assert kw["json"] == {"ReferenceNumber": REF, "AzureBlobNameList": ["b0"]}
            return Resp(200)
        if url == API + f"Status/{REF}":
            if self.pending:
                self.pending -= 1
                return Resp(200, {"Code": 120, "Description": "Trwa weryfikacja dokumentu"})
            nip = etree.fromstring(self.auth).findtext(f"{{{js.NS_SIG}}}NIP")
            if int(nip[-1]) % 2:
                return Resp(200, {"Code": 419, "Description": "Weryfikacja negatywna – błąd w danych autoryzujących",
                                  "Details": "Dane niezgodne z prawdą"})
            return Resp(200, {"Code": 200, "Description": "Przetwarzanie dokumentu zakończone poprawnie. Wygenerowano UPO",
                              "Upo": f"<Potwierdzenie><NumerReferencyjny>{REF}</NumerReferencyjny>"
                                     f"<SkrotDokumentu>{self.sha}</SkrotDokumentu></Potwierdzenie>",
                              "Timestamp": "2030-03-20T10:00:03Z"})
        raise AssertionError(f"unexpected call {method} {url}")


@pytest.fixture
def gateway(monkeypatch):
    fake = FakeGateway()
    monkeypatch.setattr(js, "make_http", lambda: fake)
    monkeypatch.setattr(js, "SLEEP", lambda s: None)
    monkeypatch.setattr(js, "mf_public_key", lambda env, now=None: fake.key.public_key())
    return fake


def write_auth(tmp_path, data):
    p = tmp_path / "auth-test.yaml"
    p.write_text(yaml.safe_dump(data), encoding="utf-8")
    return p


# ---------------------------------------------------------------- encryption and documents

def test_aes_256_cbc_matches_nist_sp800_38a_f25():
    key = bytes.fromhex("603deb1015ca71be2b73aef0857d77811f352c073b6108d72d9810a30914dff4")
    iv = bytes.fromhex("000102030405060708090a0b0c0d0e0f")
    plain = bytes.fromhex("6bc1bee22e409f96e93d7e117393172aae2d8a571e03ac9c9eb76fac45af8e51"
                          "30c81c46a35ce411e5fbc1191a0a52eff69f2445df4f9b17ad2b417be66c3710")
    out = js.aes_cbc(plain, key, iv)
    assert out[:64].hex() == ("f58c4c04d6e5f1ba779eabfb5f7bfbd69cfc4e967edb808d679f777bc6702c7d"
                              "39f23369a9d9bacfa530e26304231461b2eb05e2c39be9fcda6c19078c6a9d1b")
    assert len(out) == 80                           # PKCS#7 adds a whole block to a multiple of 16
    assert aes_decrypt(out, key, iv) == plain


def test_initupload_carries_the_key_hashes_and_authdata_last(tmp_path):
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    xml = jpk(tmp_path).read_bytes()
    p = js.prepare(xml, "jpk-test", key.public_key(), js.auth_xml(auth()))
    assert p.init_xml.startswith(b'<?xml version="1.0" encoding="UTF-8"?>')
    init = etree.fromstring(p.init_xml)
    assert [etree.QName(c).localname for c in init] == ["DocumentType", "Version", "EncryptionKey", "DocumentList",
                                                        "AuthData"]
    fc = init.find(".//m:FormCode", NS)
    assert (fc.get("systemCode"), fc.get("schemaVersion"), fc.text) == ("JPK_V7M (3)", "1-0E", "JPK_VAT")
    sym = key.decrypt(base64.b64decode(init.findtext("m:EncryptionKey", namespaces=NS)), padding.PKCS1v15())
    iv = base64.b64decode(init.findtext(".//m:IV", namespaces=NS))
    with zipfile.ZipFile(io.BytesIO(aes_decrypt(p.blob, sym, iv))) as z:
        assert z.read("jpk-test.xml") == xml
    assert init.findtext("m:DocumentList/m:Document/m:HashValue", namespaces=NS) == \
        base64.b64encode(hashlib.sha256(xml).digest()).decode()
    assert init.findtext(".//m:FileSignature/m:HashValue", namespaces=NS) == \
        base64.b64encode(hashlib.md5(p.blob).digest()).decode()
    assert init.findtext("m:DocumentList/m:Document/m:ContentLength", namespaces=NS) == str(len(xml))
    signed = aes_decrypt(base64.b64decode(init.findtext("m:AuthData", namespaces=NS)), sym, iv)
    assert js.sig_schema().validate(etree.fromstring(signed))
    assert etree.fromstring(signed).findtext(f"{{{js.NS_SIG}}}Kwota") == "0.00"


@pytest.mark.parametrize("bad, field", [
    ({"first_name": ""}, "ImiePierwsze"),
    ({"birth_date": "1899-12-31"}, "DataUrodzenia"),
    ({"nip": "0" + EVEN[1:]}, "NIP"),
    ({"nip": None, "pesel": "123"}, "PESEL"),
])
def test_authorising_data_errors_name_the_field_never_the_value(bad, field):
    with pytest.raises(ValueError) as e:
        js.auth_xml(auth(**bad))
    assert field in str(e.value)
    for v in bad.values():
        if v and len(str(v)) > 2:
            assert str(v) not in str(e.value)


def test_nip_and_pesel_together_and_a_bad_amount_are_refused():
    with pytest.raises(ValueError, match="exactly one"):
        js.auth_xml(auth(pesel="12345678901"))
    for amount in ("-1", "1.234", "abc"):
        with pytest.raises(ValueError, match="Kwota"):
            js.auth_xml(auth(amount=amount))
    assert js.amount_text("123 456,7") == "123456.70"


def test_authdata_only_for_the_forms_the_specification_lists(tmp_path):
    xml = jpk(tmp_path).read_bytes().replace(b'kodSystemowy="JPK_V7M (3)"', b'kodSystemowy="JPK_FA (4)"')
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    with pytest.raises(js.Refused, match="allowed only"):
        js.prepare(xml, "x", key.public_key(), js.auth_xml(auth()))


def test_the_mf_certificate_is_pinned_and_expires():
    assert js.mf_public_key("test", now=dt.datetime(2026, 1, 1, tzinfo=dt.timezone.utc)).key_size == 2048
    assert js.mf_public_key("prod", now=dt.datetime(2026, 1, 1, tzinfo=dt.timezone.utc)).key_size == 2048
    with pytest.raises(js.Refused, match="valid"):
        js.mf_public_key("prod", now=dt.datetime(2027, 8, 1, tzinfo=dt.timezone.utc))


def test_a_changed_certificate_or_schema_is_refused(monkeypatch, tmp_path):
    from shramko_ksiegowy import mf_jpk_certs
    monkeypatch.setitem(mf_jpk_certs.CERTS, "test", {**mf_jpk_certs.CERTS["test"], "sha256": "0" * 64})
    with pytest.raises(js.Refused, match="pinned"):
        js.mf_public_key("test", now=dt.datetime(2026, 1, 1, tzinfo=dt.timezone.utc))
    copy = tmp_path / "sig.xsd"
    copy.write_bytes(js.SIG_XSD.read_bytes() + b"\n")
    monkeypatch.setattr(js, "SIG_XSD", copy)
    with pytest.raises(js.Refused, match="SIG-2008"):
        js.auth_xml(auth())


# ---------------------------------------------------------------- the flow

def test_send_gets_the_upo_writes_the_record_and_prints_no_secret(tmp_path, gateway, capsys):
    xml = jpk(tmp_path)
    rc = js.main(["send", str(xml), "--auth-test", str(write_auth(tmp_path, auth()))])
    out, err = capsys.readouterr()
    assert rc == 0, err
    assert gateway.xml == xml.read_bytes()
    record = json.loads((tmp_path / "jpk-test.jpk-send.json").read_text(encoding="utf-8"))
    assert record["status_code"] == 200 and record["reference"] == REF
    assert record["upo_sha256_matches"] and record["upo_reference_matches"]
    assert (tmp_path / "jpk-test.upo.xml").read_text(encoding="utf-8").startswith("<Potwierdzenie>")
    for secret in (EVEN, "Testowy", "1980-01-01", "SAS-SECRET", "sig="):
        assert secret not in err and secret not in json.dumps(record)
    hosts = {c["url"].split("/")[2] for c in gateway.calls}
    assert hosts == {"test-e-dokumenty.mf.gov.pl", "taxdocumentstorage05tst.blob.core.windows.net"}


def test_negative_verification_is_refused_and_recorded(tmp_path, gateway):
    xml = jpk(tmp_path, nip=ODD)
    assert js.main(["send", str(xml), "--auth-test", str(write_auth(tmp_path, auth(ODD)))]) == 4
    record = json.loads((tmp_path / "jpk-test.jpk-send.json").read_text(encoding="utf-8"))
    assert record["status_code"] == 419 and "two years back" in record["status_meaning"]
    assert not (tmp_path / "jpk-test.upo.xml").exists()


def test_a_file_already_sent_is_not_sent_again(tmp_path, gateway):
    xml = jpk(tmp_path)
    a = str(write_auth(tmp_path, auth()))
    assert js.main(["send", str(xml), "--auth-test", a]) == 0
    n = len(gateway.calls)
    assert js.main(["send", str(xml), "--auth-test", a]) == 4
    assert len(gateway.calls) == n


@pytest.mark.parametrize("blob_url, headers", [
    ("https://taxdocumentstorage05.blob.core.windows.net/c0/b0?sig=x", None),        # a PROD host from TEST
    ("https://evil.example.net/c0/b0", None),
    ("http://taxdocumentstorage05tst.blob.core.windows.net/c0/b0", None),
    (BLOB, [{"Key": "Content-MD5", "Value": "x"}, {"Key": "x-ms-blob-type", "Value": "BlockBlob"}]),
    (BLOB, [{"Key": "Authorization", "Value": "x"}]),
])
def test_the_upload_goes_only_to_the_storage_of_the_environment_with_our_headers(tmp_path, gateway, blob_url,
                                                                                headers):
    gateway.blob_url, gateway.headers = blob_url, headers
    xml = jpk(tmp_path)
    assert js.main(["send", str(xml), "--auth-test", str(write_auth(tmp_path, auth()))]) == 4
    assert [c["method"] for c in gateway.calls] == ["POST"]


@pytest.mark.parametrize("url", ["https://e-dokumenty.mf.gov.pl/api/Storage/Status/x",
                                 "https://test-e-dokumenty.mf.gov.pl.example.com/api/Storage/x",
                                 "https://test-e-dokumenty.mf.gov.pl:8443/api/Storage/x",
                                 "https://test-e-dokumenty.mf.gov.pl/other/x",
                                 "https://u:p@test-e-dokumenty.mf.gov.pl/api/Storage/x"])
def test_test_client_calls_only_the_test_gateway(url):
    with pytest.raises(js.Refused, match="refused URL"):
        js.Client("test", http=object()).check_url(url)


@pytest.mark.parametrize("args", [["--env", "prod"], ["--env", "prod", "--prod", "--auth-test", "a.yaml"],
                                  ["--prod", "--auth-test", "a.yaml"], []])
def test_guard_runs_before_any_call(tmp_path, gateway, args):
    xml = jpk(tmp_path)
    assert js.main(["send", str(xml)] + args) == 4
    assert gateway.calls == []


def test_prod_sends_only_after_the_taxpayer_pressed_send(tmp_path, gateway, monkeypatch):
    monkeypatch.setattr(js, "ENVS", {**js.ENVS, "prod": js.ENVS["test"]})          # the fake answers on TEST hosts
    monkeypatch.setattr(auth_store, "load_for_year", lambda year, path=None: auth())
    seen = {}

    def confirm(summary, name, env):
        seen.update(summary=summary, env=env)
        return False
    monkeypatch.setattr(auth_store, "confirm_send", confirm)
    xml = jpk(tmp_path)
    assert js.main(["send", str(xml), "--env", "prod", "--prod"]) == 4
    assert gateway.calls == [] and seen["env"] == "prod"
    assert seen["summary"]["fields"]["P_51"] == "0" and seen["summary"]["period"] == "2026-10"
    assert seen["summary"]["nip"] == EVEN
    monkeypatch.setattr(auth_store, "confirm_send", lambda *a, **k: True)
    assert js.main(["send", str(xml), "--env", "prod", "--prod"]) == 0


@pytest.fixture
def prod(gateway, monkeypatch):
    monkeypatch.setattr(js, "ENVS", {**js.ENVS, "prod": js.ENVS["test"]})
    monkeypatch.setattr(auth_store, "load_for_year", lambda year, path=None: auth())
    return gateway


def test_prod_sends_the_very_bytes_the_taxpayer_saw(tmp_path, prod, monkeypatch):
    xml = jpk(tmp_path)

    def rebuilt_while_open(summary, name, env):      # another job rewrites the file while the window is open
        xml.write_bytes(xml.read_bytes() + b"\n<!-- rebuilt -->\n")
        return True
    monkeypatch.setattr(auth_store, "confirm_send", rebuilt_while_open)
    assert js.main(["send", str(xml), "--env", "prod", "--prod"]) == 4
    assert prod.calls == []


def test_prod_refuses_a_file_of_another_nip_before_the_window(tmp_path, prod, monkeypatch):
    monkeypatch.setattr(auth_store, "load_for_year", lambda year, path=None: auth(nip=synthetic_nip("987654321")))
    monkeypatch.setattr(auth_store, "confirm_send", lambda *a: pytest.fail("the window must not open"))
    assert js.main(["send", str(jpk(tmp_path)), "--env", "prod", "--prod"]) == 4
    assert prod.calls == []


def test_there_is_no_way_to_prod_but_the_window(tmp_path, prod):
    with pytest.raises(js.Refused, match="send_prod"):
        js.send(jpk(tmp_path), "prod", auth())
    v7k = tmp_path / "v7k.xml"
    v7k.write_bytes(jpk(tmp_path).read_bytes().replace(b'kodSystemowy="JPK_V7M (3)"', b'kodSystemowy="JPK_V7K (3)"'))
    with pytest.raises(js.Refused, match="PRODUCTION takes only"):
        js.send_prod(v7k)
    assert prod.calls == []
    assert not hasattr(auth_store.confirm_send, "__wrapped__")
    for fn in (auth_store.confirm_send, auth_store.ask_and_save):
        assert not [p for p in fn.__code__.co_varnames[:fn.__code__.co_argcount] if p.startswith("_")]


def test_the_reference_is_kept_when_the_upload_breaks_off(tmp_path, gateway, monkeypatch):
    xml = jpk(tmp_path)
    a = str(write_auth(tmp_path, auth()))
    real = gateway.request

    def broken_blob(method, url, **kw):
        if method == "PUT":
            return Resp(500, {"Message": "storage down"})
        return real(method, url, **kw)
    monkeypatch.setattr(gateway, "request", broken_blob)
    assert js.main(["send", str(xml), "--auth-test", a]) == 2
    record = json.loads((tmp_path / "jpk-test.jpk-send.json").read_text(encoding="utf-8"))
    assert record["reference"] == REF and record["stage"] == "initialised" and record["status_code"] is None
    monkeypatch.setattr(gateway, "request", real)
    n = len(gateway.calls)
    assert js.main(["send", str(xml), "--auth-test", a]) == 4             # within the hours: `status` first
    assert len(gateway.calls) == n
    record["sent_at"] = (js.utcnow() - dt.timedelta(hours=js.UNFINISHED_UPLOAD_HOURS + 1)).isoformat()
    (tmp_path / "jpk-test.jpk-send.json").write_text(json.dumps(record), encoding="utf-8")

    def old_session(code):
        answered = []

        def answer(method, url, **kw):
            if url.endswith(f"Status/{REF}") and not answered:
                answered.append(code)
                return Resp(200, {"Code": code, "Description": "invented"})
            return real(method, url, **kw)
        return answer
    monkeypatch.setattr(gateway, "request", old_session(120))           # the gateway still verifies it: no resend
    n = len(gateway.calls)
    assert js.main(["send", str(xml), "--auth-test", a]) == 4
    assert not any("InitUpload" in c["url"] for c in gateway.calls[n:])
    monkeypatch.setattr(gateway, "request", old_session(300))           # no such session any more: a new send
    assert js.main(["send", str(xml), "--auth-test", a]) == 0


def test_a_document_the_gateway_already_holds_is_refused(tmp_path, gateway, monkeypatch):
    real = gateway.request

    def duplicate(method, url, **kw):
        if url.endswith("InitUploadSigned"):
            return Resp(400, {"Message": "Przesłano duplikat przetworzonego dokumentu. Numer referencyjny "
                                         "oryginału: " + REF, "Code": 170})
        return real(method, url, **kw)
    monkeypatch.setattr(gateway, "request", duplicate)
    assert js.main(["send", str(jpk(tmp_path)), "--auth-test", str(write_auth(tmp_path, auth()))]) == 4
    assert not (tmp_path / "jpk-test.jpk-send.json").exists()


def test_upload_headers_are_matched_without_regard_to_case(tmp_path, gateway):
    gateway.headers = "lower"
    assert js.main(["send", str(jpk(tmp_path)), "--auth-test", str(write_auth(tmp_path, auth()))]) == 0


def test_the_income_is_asked_for_the_year_of_the_next_send(monkeypatch):
    assert js.sending_year(dt.date(2026, 12, 25)) == 2026
    assert js.sending_year(dt.date(2026, 12, 26)) == 2027 and js.sending_year(dt.date(2027, 1, 2)) == 2027
    asked = {}
    monkeypatch.setattr(auth_store, "ask_and_save", lambda year=None, path=None: asked.update(year=year) or False)
    monkeypatch.setattr(auth_store, "status", lambda: {"stored": False})
    assert js.main(["auth", "set", "--year", "2030"]) == 4 and asked["year"] == 2030


def test_a_broken_test_data_file_is_not_quoted(tmp_path, gateway, capsys):
    bad = tmp_path / "auth-test.yaml"
    bad.write_text("nip: [" + EVEN + "\n first_name: Jan", encoding="utf-8")
    assert js.main(["send", str(jpk(tmp_path)), "--auth-test", str(bad)]) == 2
    assert EVEN not in capsys.readouterr().err and gateway.calls == []


def test_status_resumes_a_send_and_keeps_the_upo(tmp_path, gateway):
    xml = jpk(tmp_path)
    gateway.pending = 0
    gateway.auth, gateway.sha = js.auth_xml(auth()), base64.b64encode(hashlib.sha256(xml.read_bytes()).digest()).decode()
    assert js.main(["status", REF, "--xml", str(xml), "--wait", "0"]) == 0
    assert json.loads((tmp_path / "jpk-test.jpk-send.json").read_text(encoding="utf-8"))["upo_sha256_matches"]


# ---------------------------------------------------------------- the store

@pytest.fixture
def plain_dpapi(monkeypatch):
    """The store's logic on any system: DPAPI replaced by a reversible marker (the real one is tested on Windows)."""
    monkeypatch.setattr(auth_store, "protect", lambda b: b"P" + b[::-1])
    monkeypatch.setattr(auth_store, "unprotect", lambda b: b[1:][::-1])


def test_store_status_never_shows_a_value_and_keeps_years(tmp_path, plain_dpapi):
    path = tmp_path / "store" / "auth.dpapi"
    ident = {k: v for k, v in auth().items() if k != "amount"}
    auth_store.save(auth_store.merge({}, ident, 2027, "0.00"), path)
    auth_store.save(auth_store.merge(auth_store.load(path), ident, 2028, "1000.00"), path)
    st = auth_store.status(path)
    assert st["stored"] and st["identifier"] == "NIP" and st["years_with_income"] == ["2027", "2028"]
    assert EVEN not in json.dumps(st) and "Testowy" not in json.dumps(st)
    assert auth_store.load_for_year(2028, path)["amount"] == "1000.00"
    with pytest.raises(js.Refused, match="2027"):
        auth_store.load_for_year(2029, path)


def test_auth_runs_without_a_console(monkeypatch):
    """A desktop shortcut starts `auth set` with pythonw, where sys.stdout is None."""
    monkeypatch.setattr(sys, "stdout", None)
    monkeypatch.setattr(auth_store, "status", lambda: {"stored": False})
    assert js.main(["auth", "status"]) == 0


def test_store_refuses_a_folder_inside_a_git_worktree(tmp_path, plain_dpapi):
    (tmp_path / "repo" / ".git").mkdir(parents=True)
    with pytest.raises(auth_store.StoreError, match="outside every repository"):
        auth_store.save({"identity": {}, "amounts": {}}, tmp_path / "repo" / "sub" / "auth.dpapi")


@pytest.mark.skipif(sys.platform != "win32", reason="Windows DPAPI")
def test_dpapi_round_trip_and_the_file_holds_no_plain_value(tmp_path):
    path = tmp_path / "auth.dpapi"
    data = {"identity": {k: v for k, v in auth().items() if k != "amount"}, "amounts": {"2027": "0.00"}}
    auth_store.save(data, path)
    raw = path.read_bytes()
    assert EVEN.encode() not in raw and b"Testowy" not in raw and "Testowy".encode("utf-16-le") not in raw
    assert auth_store.load(path) == data
    with pytest.raises(auth_store.StoreError):
        auth_store.unprotect(raw[:-8] + b"\0" * 8)


@pytest.mark.skipif(sys.platform == "win32", reason="the refusal is for systems without DPAPI")
def test_no_plain_text_fallback_without_dpapi(tmp_path):
    with pytest.raises(auth_store.StoreError, match="no plain-text fallback"):
        auth_store.protect(b"x")
