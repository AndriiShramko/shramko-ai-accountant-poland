"""KSeF send against a mocked KSeF: the whole flow, the 21165 retry, the hash compare, the host allow-list, the
PROD guard, VIES before an EU sale, certificate renewal. The mock decrypts what the client encrypts, so the
encryption is checked too. Every party is invented; NIPs are built at run time."""
import base64
import datetime as dt
import json
import re
from pathlib import Path

import pytest

pytest.importorskip("requests")
pytest.importorskip("cryptography")

from cryptography import x509                                                     # noqa: E402
from cryptography.hazmat.primitives import hashes, padding as sympad, serialization  # noqa: E402
from cryptography.hazmat.primitives.asymmetric import padding, rsa                  # noqa: E402
from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes        # noqa: E402
from cryptography.x509.oid import NameOID                                           # noqa: E402

from shramko_ksiegowy import counterparty_check as cc, fa3, ksef_send as ks         # noqa: E402
from tests.ksef_helpers import synthetic_nip                                        # noqa: E402

NIP = synthetic_nip("123456788")
PW = "Test" + "-key-" + "Pass1!"
AUTH_TOKEN, ACCESS = "auth-" + "tok-0001", "acc-" + "secret-0002"
KSEF_NO = f"{NIP}-20300320-0123456789AB-CD"
API = "https://api-test.ksef.mf.gov.pl"
UTC = dt.timezone.utc


class Resp:
    def __init__(self, status, body=b"", headers=None):
        self.status_code = status
        self.content = body if isinstance(body, bytes) else json.dumps(body).encode()
        self.text = self.content.decode("utf-8", "replace")
        self.headers = headers or {}

    def json(self):
        return json.loads(self.content)


def name(cn):
    return x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, cn)])


def cert_for(key, days, start=None, issuer_key=None, cn="Jan Testowy"):
    start = start or dt.datetime.now(UTC) - dt.timedelta(hours=1)
    return (x509.CertificateBuilder().subject_name(name(cn)).issuer_name(name("TEST CA"))
            .public_key(key.public_key()).serial_number(x509.random_serial_number())
            .not_valid_before(start).not_valid_after(start + dt.timedelta(days=days))
            .sign(issuer_key or key, hashes.SHA256()))


class FakeKsef:
    """Answers like KSeF TEST did , including 21165 on the first download."""

    def __init__(self, tamper=False, reject=False, upo_url=API + "/storage/upo-inv.xml?sv=1&sig=x"):
        self.mf_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        self.ca_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        self.calls, self.tamper, self.reject, self.upo_url = [], tamper, reject, upo_url
        self.polls, self.downloads, self.invoice, self.csr, self.enroll_body = {}, 0, None, None, None

    def _count(self, key):
        self.polls[key] = self.polls.get(key, 0) + 1
        return self.polls[key]

    def request(self, method, url, headers=None, timeout=None, verify=None, allow_redirects=None, **kw):
        self.calls.append({"method": method, "url": url, "headers": dict(headers or {}), "verify": verify,
                           "allow_redirects": allow_redirects})
        assert verify is True and allow_redirects is False
        path = url.split("?")[0].replace(API, "").replace("/v2", "", 1) if url.startswith(API) else url
        bearer = (headers or {}).get("Authorization", "")
        if path == "/auth/challenge":
            return Resp(200, {"challenge": "20300320-CR-0000000000-0000000000-00", "timestampMs": 1})
        if path == "/auth/xades-signature":
            assert b"SignatureValue" in kw["data"] and f"<Nip>{NIP}</Nip>".encode() in kw["data"]
            return Resp(202, {"referenceNumber": "AU1", "authenticationToken": {"token": AUTH_TOKEN}})
        if path == "/auth/AU1":
            return Resp(200, {"status": {"code": 100 if self._count("auth") == 1 else 200}})
        if path == "/auth/token/redeem":
            return Resp(200, {"accessToken": {"token": ACCESS}})
        if path != "/security/public-key-certificates" and not path.startswith("/storage") \
                and path != "/auth/sessions/current":
            assert bearer == "Bearer " + ACCESS, path
        if path == "/security/public-key-certificates":
            der = cert_for(self.mf_key, 3650).public_bytes(serialization.Encoding.DER)
            return Resp(200, [{"certificate": base64.b64encode(der).decode(), "publicKeyId": "K1",
                               "validFrom": "2020-01-01T00:00:00Z", "validTo": "2100-01-01T00:00:00Z",
                               "usage": ["SymmetricKeyEncryption", "KsefTokenEncryption"]}])
        if path == "/sessions/online":
            enc = kw["json"]["encryption"]
            self.sym = self.mf_key.decrypt(base64.b64decode(enc["encryptedSymmetricKey"]), padding.OAEP(
                mgf=padding.MGF1(hashes.SHA256()), algorithm=hashes.SHA256(), label=None))
            self.iv = base64.b64decode(enc["initializationVector"])
            return Resp(201, {"referenceNumber": "SO1"})
        if path == "/sessions/online/SO1/invoices":
            d = Cipher(algorithms.AES(self.sym), modes.CBC(self.iv)).decryptor()
            raw = d.update(base64.b64decode(kw["json"]["encryptedInvoiceContent"])) + d.finalize()
            u = sympad.PKCS7(128).unpadder()
            self.invoice = u.update(raw) + u.finalize()
            assert kw["json"]["invoiceSize"] == len(self.invoice)
            return Resp(202, {"referenceNumber": "EE1"})
        if path == "/sessions/SO1/invoices/EE1":
            if self._count("inv") == 1:
                return Resp(200, {"status": {"code": 150}})
            if self.reject:
                return Resp(200, {"status": {"code": 450, "description": "Błąd weryfikacji semantyki"}})
            return Resp(200, {"status": {"code": 200}, "ksefNumber": KSEF_NO, "upoDownloadUrl": self.upo_url})
        if path == "/storage/upo-inv.xml":
            return Resp(200, b"<UPO>invoice</UPO>")
        if path == f"/sessions/SO1/invoices/ksef/{KSEF_NO}/upo":
            return Resp(200, b"<UPO>invoice via API</UPO>")
        if path == "/sessions/online/SO1/close":
            return Resp(204)
        if path == "/sessions/SO1":
            return Resp(200, {"status": {"code": 200}, "upo": {"pages": [
                {"referenceNumber": "UP1", "downloadUrl": API + "/storage/upo-s.xml"}]}})
        if path == "/storage/upo-s.xml":
            return Resp(200, b"<UPO>session</UPO>")
        if path == f"/invoices/ksef/{KSEF_NO}":
            assert headers["Accept"] == "*/*"
            self.downloads += 1
            if self.downloads == 1:
                return Resp(400, {"exception": {"exceptionDetailList": [
                    {"exceptionCode": 21165, "exceptionDescription": "Faktura nie jest jeszcze dostępna"}]}})
            return Resp(200, self.invoice + (b"<!-- changed -->" if self.tamper else b""))
        if path == "/auth/sessions/current":
            return Resp(204)
        if path == "/certificates/enrollments/data":
            return Resp(200, {"commonName": "Jan Testowy", "countryName": "PL", "givenName": "Jan",
                              "surname": "Testowy", "serialNumber": "TINPL-" + NIP})
        if path == "/certificates/enrollments":
            self.enroll_body = kw["json"]
            self.csr = x509.load_der_x509_csr(base64.b64decode(kw["json"]["csr"]))
            return Resp(202, {"referenceNumber": "CE1"})
        if path == "/certificates/enrollments/CE1":
            return Resp(200, {"status": {"code": 200}, "certificateSerialNumber": "SN1"})
        if path == "/certificates/retrieve":
            start = dt.datetime.fromisoformat(self.enroll_body["validFrom"].replace("Z", "+00:00"))
            c = (x509.CertificateBuilder().subject_name(self.csr.subject).issuer_name(name("TEST CCK KSeF"))
                 .public_key(self.csr.public_key()).serial_number(x509.random_serial_number())
                 .not_valid_before(start).not_valid_after(start + dt.timedelta(days=730))
                 .sign(self.ca_key, hashes.SHA256()))
            return Resp(200, {"certificates": [{"certificate": base64.b64encode(
                c.public_bytes(serialization.Encoding.DER)).decode()}]})
        if path == "/certificates/query":
            return Resp(200, {"certificates": [{"name": "agent", "type": "Authentication", "status": "Active",
                                                "subjectIdentifier": {"value": "secret-id"},
                                                "validFrom": "2030-03-20T00:00:00Z", "validTo": "2032-03-20T00:00:00Z",
                                                "certificateSerialNumber": "SN0"}]})
        raise AssertionError(f"unexpected call {method} {url}")

    def hosts(self):
        return {re.sub(r"^https://([^/]+).*$", r"\1", c["url"]) for c in self.calls}


@pytest.fixture
def seller_env(tmp_path, monkeypatch):
    """A synthetic TEST seller: key under PW, a certificate valid `days` days, config and secrets note."""
    def make(days=400, extra="", start=None):
        keydir = tmp_path / "keys"
        keydir.mkdir(exist_ok=True)
        key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        (keydir / "agent.key").write_bytes(key.private_bytes(
            serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
            serialization.BestAvailableEncryption(PW.encode())))
        (keydir / "agent.crt").write_bytes(cert_for(key, days, start).public_bytes(serialization.Encoding.PEM))
        note = tmp_path / "secrets.md"
        note.write_text(f"| KSeF key password | `{PW}` | test |\n", encoding="utf-8")
        cfg = tmp_path / "config.yaml"
        cfg.write_text(f"ledger_home: '{(tmp_path / 'ledger').as_posix()}'\nksef:\n"
                       f"  test_cert: '{(keydir / 'agent.crt').as_posix()}'\n"
                       f"  test_key: '{(keydir / 'agent.key').as_posix()}'\n  test_nip: '{NIP}'\n"
                       f"  test_secrets_note: '{note.as_posix()}'\n{extra}", encoding="utf-8")
        monkeypatch.setenv("SHRAMKO_KSIEGOWY_CONFIG", str(cfg))
        return keydir
    monkeypatch.setattr(ks, "SLEEP", lambda s: None)
    monkeypatch.setattr(fa3, "validate", lambda xml, folder=None: [])
    return make


def install(monkeypatch, fake):
    monkeypatch.setattr(ks, "make_http", lambda: fake)
    return fake


def invoice(tmp_path, buyer=None):
    buyer = buyer or {"kind": "non_eu", "country": "US", "reverse_charge": False, "name": "Example LLC (fictitious)",
                      "address": {"line1": "1 Example Ave", "line2": "Springfield"}}
    xml = fa3.build({"number": "TEST/5/03/2030", "issue_date": "2030-03-20", "sale_date": "2030-03-15",
                     "currency": "USD", "seller": {"nip": NIP, "name": "Jan Testowy (fikcyjny)", "address": {
                         "line1": "ul. Przykładowa 1", "line2": "00-001 Warszawa"}}, "buyer": buyer,
                     "lines": [{"description": "Usługa testowa", "quantity": "2", "unit_price": "10.10"}]})
    path = tmp_path / "out" / "TEST-5-03-2030.xml"
    path.parent.mkdir(exist_ok=True)
    path.write_bytes(xml)
    return path


@pytest.mark.regression
def test_send_flow_keeps_upos_retries_21165_compares_the_hash_and_prints_no_secret(
        tmp_path, seller_env, monkeypatch, capsys):
    seller_env()
    fake = install(monkeypatch, FakeKsef())
    xml = invoice(tmp_path)
    assert ks.main(["send", str(xml)]) == 0
    out, err = capsys.readouterr()
    result = json.loads(out)
    assert result["ksef_number"] == KSEF_NO and result["download_hash_matches"] is True
    assert fake.invoice == xml.read_bytes()                       # what KSeF decrypted is the file
    assert fake.downloads == 2                                    # 21165 first, then the invoice
    digest = base64.urlsafe_b64encode(__import__("hashlib").sha256(xml.read_bytes()).digest()).rstrip(b"=").decode()
    assert result["kod_i_url"] == f"https://qr-test.ksef.mf.gov.pl/invoice/{NIP}/20-03-2030/{digest}"
    assert (xml.parent / "TEST-5-03-2030.upo.xml").read_bytes() == b"<UPO>invoice</UPO>"
    assert (xml.parent / "TEST-5-03-2030.session-upo-0.xml").read_bytes() == b"<UPO>session</UPO>"
    record = json.loads((xml.parent / "TEST-5-03-2030.ksef.json").read_text(encoding="utf-8"))
    assert record["status"] == "accepted" and record["ksef_number"] == KSEF_NO
    written = "".join(p.read_text(encoding="utf-8", errors="replace") for p in xml.parent.iterdir())
    for secret in (ACCESS, AUTH_TOKEN, PW):
        assert secret not in out + err + written
    assert "sig=x" not in err                                     # signed query strings are not logged
    assert fake.hosts() == {"api-test.ksef.mf.gov.pl"}
    assert any(c["url"].endswith("/close") for c in fake.calls)


@pytest.mark.regression
def test_a_download_that_differs_is_refused_but_the_ksef_number_is_kept(tmp_path, seller_env, monkeypatch):
    seller_env()
    install(monkeypatch, FakeKsef(tamper=True))
    xml = invoice(tmp_path)
    assert ks.main(["send", str(xml)]) == 4
    record = json.loads((xml.parent / "TEST-5-03-2030.ksef.json").read_text(encoding="utf-8"))
    assert record["ksef_number"] == KSEF_NO and record["download_hash_matches"] is False
    assert (xml.parent / "TEST-5-03-2030.downloaded.xml").exists()


def test_a_file_already_sent_is_never_sent_again(tmp_path, seller_env, monkeypatch):
    seller_env()
    install(monkeypatch, FakeKsef())
    xml = invoice(tmp_path)
    assert ks.main(["send", str(xml)]) == 0
    again = install(monkeypatch, FakeKsef())
    assert ks.main(["send", str(xml)]) == 4
    assert again.calls == []


def test_a_rejected_invoice_closes_the_session_and_is_recorded(tmp_path, seller_env, monkeypatch):
    seller_env()
    fake = install(monkeypatch, FakeKsef(reject=True))
    xml = invoice(tmp_path)
    assert ks.main(["send", str(xml)]) == 4
    record = json.loads((xml.parent / "TEST-5-03-2030.ksef.json").read_text(encoding="utf-8"))
    assert record["status"] == "rejected" and "ksef_number" not in record
    assert any(c["url"].endswith("/sessions/online/SO1/close") for c in fake.calls)


@pytest.mark.parametrize("url", ["https://api.ksef.mf.gov.pl/v2/auth/challenge", "http://api-test.ksef.mf.gov.pl/v2/x",
                                 "https://api-test.ksef.mf.gov.pl.example.com/v2/x", "https://example.com/x",
                                 "https://api-test.ksef.mf.gov.pl:8443/v2/x", "https://u:p@api-test.ksef.mf.gov.pl/x",
                                 "https://api-demo.ksef.mf.gov.pl/v2/x"])
def test_test_client_calls_only_test_hosts(url):
    with pytest.raises(ks.KsefError, match="refused URL"):
        ks.Client("test", http=object()).check_url(url)


def test_prod_client_refuses_test_hosts_and_allow_list_is_fixed():
    with pytest.raises(ks.KsefError):
        ks.Client("prod", http=object()).check_url("https://api-test.ksef.mf.gov.pl/v2/x")
    assert ks.ALLOWED_HOSTS == {"api-test.ksef.mf.gov.pl", "qr-test.ksef.mf.gov.pl", "api.ksef.mf.gov.pl",
                                "qr.ksef.mf.gov.pl"}


def test_a_upo_link_to_a_foreign_host_is_not_followed(tmp_path, seller_env, monkeypatch):
    seller_env()
    fake = install(monkeypatch, FakeKsef(upo_url="https://storage.example.net/upo.xml"))
    xml = invoice(tmp_path)
    assert ks.main(["send", str(xml)]) == 0
    assert (xml.parent / "TEST-5-03-2030.upo.xml").read_bytes() == b"<UPO>invoice via API</UPO>"
    assert fake.hosts() == {"api-test.ksef.mf.gov.pl"}


@pytest.mark.parametrize("args, extra", [
    (["--env", "prod"], "  cert: c.crt\n  key: c.key\n"),       # no --prod
    (["--env", "prod", "--prod"], ""),                          # no certificate paths in the config
    (["--prod"], "  cert: c.crt\n  key: c.key\n"),              # --prod with the TEST environment
])
def test_prod_needs_the_flag_and_the_certificate_paths_before_any_call(tmp_path, seller_env, monkeypatch, args,
                                                                        extra):
    seller_env(extra=extra)
    fake = install(monkeypatch, FakeKsef())
    xml = invoice(tmp_path)
    for cmd in (["send", str(xml)], ["ping"], ["cert", "renew"]):
        assert ks.main(cmd + args) == 4
    assert fake.calls == []


def test_an_invalid_eu_vat_id_stops_the_send_and_the_answer_is_kept(tmp_path, seller_env, monkeypatch):
    seller_env()
    fake = install(monkeypatch, FakeKsef())
    monkeypatch.setattr(cc, "vies", lambda vid, requester=None: {
        "vat_id": vid, "valid": False, "request_date": "2030-03-20", "request_identifier": "WAPI-TEST",
        "checked_on": "2030-03-20"})
    xml = invoice(tmp_path, {"kind": "eu", "vat_id": "DE123456789", "name": "Example GmbH (invented)"})
    assert ks.main(["send", str(xml)]) == 4
    assert fake.calls == []
    assert json.loads(xml.with_suffix(".vies.json").read_text(encoding="utf-8"))["valid"] is False


def test_a_valid_eu_vat_id_is_recorded_and_the_invoice_goes(tmp_path, seller_env, monkeypatch, capsys):
    seller_env()
    install(monkeypatch, FakeKsef())
    monkeypatch.setattr(cc, "vies", lambda vid, requester=None: {
        "vat_id": vid, "valid": True, "request_date": "2030-03-20", "request_identifier": "WAPI-TEST",
        "checked_on": "2030-03-20"})
    xml = invoice(tmp_path, {"kind": "eu", "vat_id": "DE123456789", "name": "Example GmbH (invented)"})
    assert ks.main(["send", str(xml)]) == 0
    assert json.loads(capsys.readouterr().out)["vies"] == "TEST-5-03-2030.vies.json"


def test_skip_vies_is_refused_outside_test(tmp_path, seller_env, monkeypatch):
    seller_env()
    xml = invoice(tmp_path, {"kind": "eu", "vat_id": "DE123456789", "name": "Example GmbH (invented)"})
    args = type("A", (), {"xml": str(xml), "env": "prod", "home": None, "skip_vies": True})()
    monkeypatch.setattr(ks, "context_nip", lambda config, env, home=None: NIP)
    with pytest.raises(ks.Refused, match="TEST only"):
        ks.cmd_send(args, {})


@pytest.mark.parametrize("not_after", [
    dt.datetime(2031, 1, 15, 12, 0, 0, 500000, tzinfo=UTC),   # winter, with microseconds
    dt.datetime(2028, 7, 10, 10, 0, tzinfo=UTC),                # summer
    dt.datetime(2028, 3, 26, 1, 30, tzinfo=UTC),                # DST change in Poland
])
def test_successor_overlaps_the_old_certificate_so_there_is_no_gap(not_after):
    start = ks.successor_valid_from(not_after)
    assert start < not_after and not_after - start <= dt.timedelta(days=1, seconds=1) and start.microsecond == 0


def test_renewal_is_due_within_30_days():
    now = dt.datetime(2028, 11, 1, tzinfo=UTC)
    assert ks.renew_due(now + dt.timedelta(days=30), now)
    assert not ks.renew_due(now + dt.timedelta(days=30, seconds=1), now)


# The file is named after the day in Warsaw: 22:30 UTC is still the same day there in winter (+1 h) and the next one in summer (+2 h).
@pytest.mark.parametrize("now,tag", [("2027-01-15T23:30", "2027-01-24"), ("2027-07-15T23:30", "2027-07-25")])
def test_renew_writes_a_successor_next_to_the_old_pair_and_never_overwrites(tmp_path, seller_env, monkeypatch,
                                                                          capsys, now, tag):
    now = dt.datetime.fromisoformat(now).replace(tzinfo=UTC)
    monkeypatch.setattr(ks, "utcnow", lambda: now)
    keydir = seller_env(days=10, start=now - dt.timedelta(hours=1))
    old = {p.name: p.read_bytes() for p in keydir.iterdir()}
    fake = install(monkeypatch, FakeKsef())
    assert ks.main(["cert", "renew"]) == 0
    result = json.loads(capsys.readouterr().out)
    assert result["renewed"] is True
    old_cert = x509.load_pem_x509_certificate(old["agent.crt"])
    start = ks.successor_valid_from(old_cert.not_valid_after_utc)
    assert fake.enroll_body["validFrom"] == ks.iso(start) and fake.enroll_body["certificateType"] == "Authentication"
    new_key, new_crt = keydir / f"agent.from-{tag}.key", keydir / f"agent.from-{tag}.crt"
    assert result["key_file"] == new_key.name and result["cert_file"] == new_crt.name
    assert {p.name: p.read_bytes() for p in keydir.iterdir() if p.name in old} == old
    key = serialization.load_pem_private_key(new_key.read_bytes(), password=PW.encode())
    assert x509.load_pem_x509_certificate(new_crt.read_bytes()).public_key().public_numbers() == \
        key.public_key().public_numbers()
    # the successor is on disk now: no second renewal
    install(monkeypatch, FakeKsef())
    assert ks.main(["cert", "renew"]) == 0
    assert json.loads(capsys.readouterr().out)["renewed"] is False
    with pytest.raises(FileExistsError):
        ks.write_new(new_key, b"x")


def test_cert_status_lists_local_and_ksef_certificates_without_the_subject(seller_env, monkeypatch, capsys):
    seller_env(days=400)
    install(monkeypatch, FakeKsef())
    assert ks.main(["cert", "status"]) == 0
    out = capsys.readouterr().out
    result = json.loads(out)
    assert result["local"][0]["valid_now"] is True and result["renewal_due"] is False
    assert result["ksef"][0]["status"] == "Active"
    assert "Jan Testowy" not in out and "secret-id" not in out


def test_the_pair_valid_now_is_used():
    now = dt.datetime(2028, 12, 20, tzinfo=UTC)
    old = {"not_before": now - dt.timedelta(days=700), "not_after": now - dt.timedelta(days=1), "n": "old"}
    new = {"not_before": now - dt.timedelta(days=1), "not_after": now + dt.timedelta(days=729), "n": "new"}
    assert ks.pick_pair([old, new], now)["n"] == "new"
    with pytest.raises(ks.KsefError, match="expired"):
        ks.pick_pair([old], now)
    with pytest.raises(ks.KsefError, match="successor starts"):
        ks.pick_pair([old, dict(new, not_before=now + dt.timedelta(hours=3))], now)


def test_the_key_password_comes_from_the_labelled_row_only(tmp_path):
    note = tmp_path / "s.md"
    note.write_text("| other | `nope` |\n| KSeF key password | `" + PW + "` |\n", encoding="utf-8")
    assert ks.key_password(note) == PW.encode()
    note.write_text("| KSeF key password | (ask) |\n", encoding="utf-8")
    with pytest.raises(ks.KsefError) as err:
        ks.key_password(note)
    assert "ask" not in str(err.value)


def test_pdf_has_the_qr_and_refuses_another_ksef_number(tmp_path, seller_env, monkeypatch):
    pytest.importorskip("reportlab")
    seller_env()
    install(monkeypatch, FakeKsef())
    xml = invoice(tmp_path)
    assert ks.main(["send", str(xml)]) == 0
    assert ks.main(["pdf", str(xml), "--ksef-number", "other"]) == 4
    assert ks.main(["pdf", str(xml), "--ksef-number", KSEF_NO]) == 0
    pdf = xml.with_suffix(".pdf").read_bytes()
    assert pdf.startswith(b"%PDF") and len(pdf) > 2000
