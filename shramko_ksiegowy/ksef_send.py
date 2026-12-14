"""Issue invoices in KSeF 2.0 without the owner, and keep the KSeF certificate alive without him.

The owner once takes a KSeF certificate of type "Uwierzytelnienie w systemie KSeF" in Aplikacja Podatnika
(a `.crt` and a password-protected `.key`). From then on this module logs in with XAdES signed by that
certificate, sends FA(3) invoices in an online session, keeps both UPOs, downloads each invoice back by its KSeF
number and compares SHA-256, and gives the KOD I link. Before the certificate expires it enrolls a successor from
a certificate session (a KSeF token cannot renew itself without the owner; a certificate can).

  send <fa3.xml> [--env test|prod --prod] [--skip-vies]   (--skip-vies: TEST only, synthetic buyers)
  ping [--env test|prod --prod]                           login, open and close an empty session
  cert status [--env ...] [--local]                       local pairs, and the KSeF list unless --local
  cert renew [--env ...]                                  within 30 days of expiry: enroll a successor
  pdf <fa3.xml> --ksef-number N [--env test|prod] [--out file.pdf]

TEST (api-test.ksef.mf.gov.pl) is the default. PROD needs both `--env prod` and `--prod`, and `ksef.cert` and
`ksef.key` in the private config. Only the hosts of the chosen environment are ever called (TLS verified, no
redirects). Tokens, the key password and the certificate subject (it carries a PESEL or NIP) are never printed,
logged or written.

Private config (~/.shramko_ksiegowy.yaml):
  ksef.cert, ksef.key             PROD pair (outside every git worktree: not in the repo, not in the vault)
  secrets_note                    its row containing "KSeF key password" holds the password in backticks
  own_vat_id                      the seller NIP on PROD (as counterparty_check reads it)
  ksef.test_cert, ksef.test_key, ksef.test_nip, ksef.test_secrets_note
                                  a synthetic TEST seller (scripts/ksef_test_seller.py makes one)
  ksef.xsd_dir                    the FA(3) XSD (fa3.py)
A successor pair is written next to the old one as `<name>.from-YYYY-MM-DD.crt/.key` (key under the same
password); the old pair is never overwritten, and every command uses the pair that is valid now.

Files next to the invoice XML after `send`: <stem>.ksef.json (the record: KSeF number, KOD I, hashes; it also
stops a second send of the same file), <stem>.upo.xml (UPO of the invoice), <stem>.session-upo-<i>.xml,
<stem>.vies.json (EU buyer). On PROD the VIES answer is also merged into the counterparty evidence of the month
of the sale date (counterparty_check).
Exit codes: 0 done, 2 the config, the input or a service could not be used, 4 refused (XSD, VIES, KSeF
rejection, hash mismatch, already sent, PROD guard).
"""
from __future__ import annotations

import argparse
import base64
import datetime as dt
import hashlib
import json
import re
import secrets
import sys
import time
from pathlib import Path
from urllib.parse import urlparse
from xml.sax.saxutils import escape

import requests
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives import padding as sympad
from cryptography.hazmat.primitives.asymmetric import ec, padding, rsa
from cryptography.hazmat.primitives.asymmetric.utils import decode_dss_signature
from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
from cryptography.x509.oid import NameOID, ObjectIdentifier
from lxml import etree

from . import fa3

ENVS = {"test": {"api": "api-test.ksef.mf.gov.pl", "qr": "qr-test.ksef.mf.gov.pl"},
        "prod": {"api": "api.ksef.mf.gov.pl", "qr": "qr.ksef.mf.gov.pl"}}
ALLOWED_HOSTS = frozenset(h for e in ENVS.values() for h in e.values())
PASSWORD_LABEL = "KSeF key password"
RENEW_WITHIN_DAYS = 30
NOT_READY = "21165"                      # "faktura nie jest jeszcze dostępna": download right after acceptance
FORM_CODE = {"systemCode": "FA (3)", "schemaVersion": "1-0E", "value": "FA"}
SUCCESSOR = re.compile(r"\.from-\d{4}-\d{2}-\d{2}$")

DS = "http://www.w3.org/2000/09/xmldsig#"
XADES = "http://uri.etsi.org/01903/v1.3.2#"
C14N_EXC = "http://www.w3.org/2001/10/xml-exc-c14n#"
ENVELOPED = "http://www.w3.org/2000/09/xmldsig#enveloped-signature"
SHA256_URI = "http://www.w3.org/2001/04/xmlenc#sha256"
RSA_SHA256 = "http://www.w3.org/2001/04/xmldsig-more#rsa-sha256"
ECDSA_SHA256 = "http://www.w3.org/2001/04/xmldsig-more#ecdsa-sha256"
DN_FIELDS = [("givenName", NameOID.GIVEN_NAME), ("surname", NameOID.SURNAME),
             ("serialNumber", NameOID.SERIAL_NUMBER), ("uniqueIdentifier", NameOID.X500_UNIQUE_IDENTIFIER),
             ("organizationName", NameOID.ORGANIZATION_NAME),
             ("organizationIdentifier", ObjectIdentifier("2.5.4.97")),
             ("organizationalUnitName", NameOID.ORGANIZATIONAL_UNIT_NAME),
             ("commonName", NameOID.COMMON_NAME), ("countryName", NameOID.COUNTRY_NAME)]


class KsefError(Exception):
    """Something could not be used: config, input, network, an unexpected answer (exit 2)."""


class Refused(KsefError):
    """The send was stopped on purpose: XSD, VIES, KSeF rejection, hash mismatch, guard (exit 4)."""


class ApiError(KsefError):
    def __init__(self, step, status, body):
        self.status, self.body = status, body or ""
        super().__init__(f"{step}: HTTP {status}: {self.body[:1000]}")


def b64(b: bytes) -> str:
    return base64.b64encode(b).decode()


def sha256(b: bytes) -> bytes:
    return hashlib.sha256(b).digest()


def utcnow() -> dt.datetime:
    return dt.datetime.now(dt.timezone.utc)


def iso(t: dt.datetime) -> str:
    return t.astimezone(dt.timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def make_http():
    s = requests.Session()
    s.trust_env = False                   # no proxy or .netrc from the environment can add or reroute anything
    return s


SLEEP = time.sleep


# ---------------------------------------------------------------- HTTP with the host allow-list

class Client:
    def __init__(self, env: str, http=None, sleep=None, quiet=False):
        if env not in ENVS:
            raise KsefError(f"unknown environment {env!r}")
        self.env = env
        self.hosts = frozenset(ENVS[env].values())
        self.root = f"https://{ENVS[env]['api']}"
        self.base = self.root + "/v2"
        self.http = http if http is not None else make_http()
        self.sleep = sleep or SLEEP
        self.quiet = quiet
        self.log: list[dict] = []

    def check_url(self, url: str):
        """Only https to a host of this environment, default port, no credentials in the URL."""
        p = urlparse(url)
        if p.scheme != "https" or p.hostname not in self.hosts or p.port not in (None, 443) or p.username \
                or p.password:
            raise KsefError(f"refused URL: host {p.hostname!r} is not a {self.env} KSeF host "
                            f"({', '.join(sorted(self.hosts))})")
        return p

    def allowed(self, url: str) -> bool:
        try:
            self.check_url(url)
            return True
        except KsefError:
            return False

    def absolute(self, url: str) -> str:
        return url if "://" in url else self.root + url

    def call(self, step, method, path, token=None, expect=(200,), headers=None, **kw):
        url = path if "://" in path else self.base + path
        p = self.check_url(url)
        h = {"Accept": "application/json", "User-Agent": "shramko-ksiegowy"}
        h.update(headers or {})
        if token:
            h["Authorization"] = "Bearer " + token
        t0 = time.perf_counter()
        try:
            r = self.http.request(method, url, headers=h, timeout=90, verify=True, allow_redirects=False, **kw)
        except requests.RequestException as exc:
            raise KsefError(f"{step}: {type(exc).__name__} on {p.hostname}{p.path}") from None
        entry = {"step": step, "method": method, "path": p.path, "status": r.status_code,
                 "ms": round((time.perf_counter() - t0) * 1000)}
        self.log.append(entry)
        if not self.quiet:
            print(f"  {step:<34} {method:<6} {p.path[:70]:<70} -> {r.status_code}", file=sys.stderr, flush=True)
        if r.status_code not in expect:
            raise ApiError(step, r.status_code, r.text)
        return r

    def poll(self, fn, done, timeout=180.0, first=0.5, cap=4.0):
        waited, wait = 0.0, first
        while True:
            j = fn()
            if done(j):
                return j
            if waited >= timeout:
                raise KsefError(f"no final answer after {timeout:.0f} s: {json.dumps(j, ensure_ascii=False)[:300]}")
            self.sleep(wait)
            waited += wait
            wait = min(cap, wait * 1.6)


# ---------------------------------------------------------------- XAdES-BES login

def _c14n(el) -> bytes:
    return etree.tostring(el, method="c14n", exclusive=True, with_comments=False)


def _sub(parent, ns, tag, text=None, **attrib):
    el = etree.SubElement(parent, f"{{{ns}}}{tag}", attrib)
    if text is not None:
        el.text = text
    return el


def xades_sign(xml_bytes: bytes, key, cert) -> bytes:
    """Enveloped XAdES-BES over the whole document, exclusive c14n, SHA-256; RSA or ECDSA (R||S)."""
    root = etree.fromstring(xml_bytes, etree.XMLParser(resolve_entities=False, no_network=True))
    uid = secrets.token_hex(6)
    sig_id, sp_id = f"Signature-{uid}", f"SignedProperties-{uid}"
    is_ec = isinstance(key, ec.EllipticCurvePrivateKey)
    der = cert.public_bytes(serialization.Encoding.DER)
    sig = etree.SubElement(root, f"{{{DS}}}Signature", {"Id": sig_id}, nsmap={"ds": DS})
    si = _sub(sig, DS, "SignedInfo")
    _sub(si, DS, "CanonicalizationMethod", Algorithm=C14N_EXC)
    _sub(si, DS, "SignatureMethod", Algorithm=ECDSA_SHA256 if is_ec else RSA_SHA256)
    ref1 = _sub(si, DS, "Reference", URI="")
    tr1 = _sub(ref1, DS, "Transforms")
    _sub(tr1, DS, "Transform", Algorithm=ENVELOPED)
    _sub(tr1, DS, "Transform", Algorithm=C14N_EXC)
    _sub(ref1, DS, "DigestMethod", Algorithm=SHA256_URI)
    dv1 = _sub(ref1, DS, "DigestValue")
    ref2 = _sub(si, DS, "Reference", Type="http://uri.etsi.org/01903#SignedProperties", URI="#" + sp_id)
    _sub(_sub(ref2, DS, "Transforms"), DS, "Transform", Algorithm=C14N_EXC)
    _sub(ref2, DS, "DigestMethod", Algorithm=SHA256_URI)
    dv2 = _sub(ref2, DS, "DigestValue")
    sv = _sub(sig, DS, "SignatureValue")
    _sub(_sub(_sub(sig, DS, "KeyInfo"), DS, "X509Data"), DS, "X509Certificate", b64(der))
    qp = etree.SubElement(_sub(sig, DS, "Object"), f"{{{XADES}}}QualifyingProperties", {"Target": "#" + sig_id},
                          nsmap={"xades": XADES})
    sp = _sub(qp, XADES, "SignedProperties", Id=sp_id)
    ssp = _sub(sp, XADES, "SignedSignatureProperties")
    _sub(ssp, XADES, "SigningTime", iso(utcnow() - dt.timedelta(seconds=5)))
    c = _sub(_sub(ssp, XADES, "SigningCertificate"), XADES, "Cert")
    cd = _sub(c, XADES, "CertDigest")
    _sub(cd, DS, "DigestMethod", Algorithm=SHA256_URI)
    _sub(cd, DS, "DigestValue", b64(sha256(der)))
    iss = _sub(c, XADES, "IssuerSerial")
    _sub(iss, DS, "X509IssuerName", cert.issuer.rfc4514_string())
    _sub(iss, DS, "X509SerialNumber", str(cert.serial_number))
    doc = etree.fromstring(etree.tostring(root))
    for s in doc.findall(f"{{{DS}}}Signature"):
        doc.remove(s)
    dv1.text = b64(sha256(_c14n(doc)))
    dv2.text = b64(sha256(_c14n(sp)))
    data = _c14n(si)
    if is_ec:
        r, s_ = decode_dss_signature(key.sign(data, ec.ECDSA(hashes.SHA256())))
        n = (key.curve.key_size + 7) // 8
        sv.text = b64(r.to_bytes(n, "big") + s_.to_bytes(n, "big"))
    else:
        sv.text = b64(key.sign(data, padding.PKCS1v15(), hashes.SHA256()))
    return etree.tostring(root, xml_declaration=True, encoding="utf-8")


def login(client: Client, nip: str, key, cert) -> str:
    """accessToken of a XAdES login in the context of `nip` (kept in memory only)."""
    if not re.fullmatch(r"\d{10}", nip or ""):
        raise KsefError("context NIP: 10 digits expected")
    ch = client.call("auth challenge", "POST", "/auth/challenge").json()
    req = ('<?xml version="1.0" encoding="utf-8"?>'
           '<AuthTokenRequest xmlns="http://ksef.mf.gov.pl/auth/token/2.0">'
           f'<Challenge>{escape(str(ch["challenge"]))}</Challenge>'
           f'<ContextIdentifier><Nip>{nip}</Nip></ContextIdentifier>'
           '<SubjectIdentifierType>certificateSubject</SubjectIdentifierType>'
           '</AuthTokenRequest>').encode()
    init = client.call("auth xades-signature", "POST", "/auth/xades-signature", expect=(202,),
                       data=xades_sign(req, key, cert), headers={"Content-Type": "application/xml"}).json()
    ref, auth_token = init["referenceNumber"], init["authenticationToken"]["token"]
    st = client.poll(lambda: client.call("auth status", "GET", f"/auth/{ref}", token=auth_token).json(),
                     lambda j: j["status"]["code"] != 100, timeout=120)
    if st["status"]["code"] != 200:
        raise Refused(f"login refused: {json.dumps(st['status'], ensure_ascii=False)[:500]}")
    return client.call("auth redeem", "POST", "/auth/token/redeem", token=auth_token).json()["accessToken"]["token"]


def logout(client: Client, token: str):
    try:
        client.call("auth session end", "DELETE", "/auth/sessions/current", token=token, expect=(200, 202, 204))
    except KsefError:
        pass                              # the access token expires by itself; nothing to keep


# ---------------------------------------------------------------- encryption

def mf_public_keys(client: Client) -> dict:
    out, now = {}, utcnow()
    for k in client.call("MF public keys", "GET", "/security/public-key-certificates").json():
        vf = dt.datetime.fromisoformat(k["validFrom"].replace("Z", "+00:00"))
        vt = dt.datetime.fromisoformat(k["validTo"].replace("Z", "+00:00"))
        if vf <= now <= vt:
            pub = x509.load_der_x509_certificate(base64.b64decode(k["certificate"])).public_key()
            for usage in k["usage"]:
                out.setdefault(usage, (pub, k["publicKeyId"]))
    if "SymmetricKeyEncryption" not in out:
        raise KsefError("no valid MF key for SymmetricKeyEncryption")
    return out


def rsa_oaep(pub, data: bytes) -> bytes:
    return pub.encrypt(data, padding.OAEP(mgf=padding.MGF1(hashes.SHA256()), algorithm=hashes.SHA256(), label=None))


def aes_cbc(key: bytes, iv: bytes, data: bytes) -> bytes:
    p = sympad.PKCS7(128).padder()
    e = Cipher(algorithms.AES(key), modes.CBC(iv)).encryptor()
    return e.update(p.update(data) + p.finalize()) + e.finalize()


def open_session(client: Client, acc: str):
    pub, kid = mf_public_keys(client)["SymmetricKeyEncryption"]
    sym, iv = secrets.token_bytes(32), secrets.token_bytes(16)
    sess = client.call("open online session", "POST", "/sessions/online", token=acc, expect=(201,), json={
        "formCode": FORM_CODE, "encryption": {"encryptedSymmetricKey": b64(rsa_oaep(pub, sym)),
                                              "initializationVector": b64(iv), "publicKeyId": kid}}).json()
    return sess["referenceNumber"], sym, iv


# ---------------------------------------------------------------- KOD I

def kod_i_url(xml_bytes: bytes, env: str) -> str:
    info = fa3.parse(xml_bytes)
    day = dt.date.fromisoformat(info["issue_date"])
    digest = base64.urlsafe_b64encode(sha256(xml_bytes)).rstrip(b"=").decode()
    return f"https://{ENVS[env]['qr']}/invoice/{info['seller']['nip']}/{day:%d-%m-%Y}/{digest}"


# ---------------------------------------------------------------- the send

def _download(client: Client, acc: str, ksef_number: str):
    def attempt():
        try:
            return client.call("download by KSeF number", "GET", f"/invoices/ksef/{ksef_number}", token=acc,
                               headers={"Accept": "*/*"})     # application/xml gives 406 on TEST (14.12.2026)
        except ApiError as exc:
            if exc.status == 404 or (exc.status == 400 and NOT_READY in exc.body):
                return None
            raise
    return client.poll(attempt, lambda r: r is not None, timeout=120)


def _fetch(client: Client, step: str, url: str | None, fallback: str, acc: str) -> bytes:
    """A UPO from the URL KSeF gave when its host is allowed, else (or on failure) from the API path."""
    if url and client.allowed(client.absolute(url)):
        try:
            return client.call(step, "GET", client.absolute(url), headers={"Accept": "*/*"}).content
        except ApiError:
            pass
    return client.call(step + " (API)", "GET", fallback, token=acc, headers={"Accept": "*/*"}).content


def send_invoice(client: Client, xml_bytes: bytes, nip: str, key, cert, record: dict, save) -> dict:
    """Send one invoice; `save(name, bytes)` writes a file next to the XML; `record` is updated and saved as the
    KSeF number becomes known, so an interrupted run never leads to a second send."""
    acc = login(client, nip, key, cert)
    inv_hash = sha256(xml_bytes)
    sref, sym, iv = open_session(client, acc)
    record.update(session_reference=sref, status="submitted")
    try:
        enc = aes_cbc(sym, iv, xml_bytes)
        sent = client.call("send invoice", "POST", f"/sessions/online/{sref}/invoices", token=acc, expect=(202,),
                           json={"invoiceHash": b64(inv_hash), "invoiceSize": len(xml_bytes),
                                 "encryptedInvoiceHash": b64(sha256(enc)), "encryptedInvoiceSize": len(enc),
                                 "encryptedInvoiceContent": b64(enc), "offlineMode": False}).json()
        iref = sent["referenceNumber"]
        record["invoice_reference"] = iref
        save(None, None)
        st = client.poll(lambda: client.call("invoice status", "GET", f"/sessions/{sref}/invoices/{iref}",
                                             token=acc).json(),
                         lambda j: j["status"]["code"] not in (100, 150), timeout=240)
        record["invoice_status"] = st["status"]
        if st["status"]["code"] != 200:
            record["status"] = "rejected"
            save(None, None)
            raise Refused(f"KSeF rejected the invoice: {json.dumps(st['status'], ensure_ascii=False)[:800]}")
        ksef_number = st["ksefNumber"]
        record.update(status="accepted", ksef_number=ksef_number, acquisition_date=st.get("acquisitionDate"),
                      invoicing_mode=st.get("invoicingMode"))
        save(None, None)
        upo = _fetch(client, "invoice UPO", st.get("upoDownloadUrl"),
                     f"/sessions/{sref}/invoices/ksef/{ksef_number}/upo", acc)
        record["upo_invoice"] = save("upo.xml", upo)
    finally:
        client.call("close session", "POST", f"/sessions/online/{sref}/close", token=acc, expect=(204,))
        ss = client.poll(lambda: client.call("session status", "GET", f"/sessions/{sref}", token=acc).json(),
                         lambda j: j["status"]["code"] == 200 or j["status"]["code"] >= 400, timeout=300)
        record["session_status"] = ss.get("status")
        files = []
        for i, page in enumerate((ss.get("upo") or {}).get("pages") or []):
            body = _fetch(client, "session UPO", page.get("downloadUrl"),
                          f"/sessions/{sref}/upo/{page.get('referenceNumber')}", acc)
            files.append(save(f"session-upo-{i}.xml", body))
        record["upo_session"] = files
        save(None, None)
    dl = _download(client, acc, record["ksef_number"])
    record["download_hash_matches"] = sha256(dl.content) == inv_hash
    record["kod_i_url"] = kod_i_url(xml_bytes, client.env)
    if not record["download_hash_matches"]:
        record["download_mismatch_file"] = save("downloaded.xml", dl.content)
    save(None, None)
    logout(client, acc)
    if not record["download_hash_matches"]:
        raise Refused(f"the invoice downloaded from KSeF ({record['ksef_number']}) differs from the file sent")
    return record


# ---------------------------------------------------------------- credentials and certificates

def credentials(config: dict, env: str) -> dict:
    ks = config.get("ksef") or {}
    if env == "prod":
        names = ("ksef.cert", "ksef.key", "secrets_note")
        values = (ks.get("cert"), ks.get("key"), config.get("secrets_note"))
    else:
        names = ("ksef.test_cert", "ksef.test_key", "ksef.test_secrets_note")
        values = (ks.get("test_cert"), ks.get("test_key"), ks.get("test_secrets_note") or config.get("secrets_note"))
    missing = [n for n, v in zip(names, values) if not v]
    if missing:
        hint = " (scripts/ksef_test_seller.py makes a synthetic TEST seller)" if env == "test" else ""
        raise KsefError(f"set {', '.join(missing)} in the private config{hint}")
    from .ledger import git_worktree_of
    paths = [Path(v).expanduser() for v in values]
    for n, p in zip(names, paths):
        if not p.exists():
            raise KsefError(f"{n}: the file named in the config does not exist")
        if n != "secrets_note" and git_worktree_of(p.parent) is not None:
            raise KsefError(f"{n}: refusing a key or certificate inside a git worktree; move it outside the "
                            "repository and the vault")
    return {"cert": paths[0], "key": paths[1], "note": paths[2]}


def key_password(note: Path) -> bytes:
    """The value in backticks on the secrets-note line containing PASSWORD_LABEL. Never printed."""
    for line in Path(note).read_text(encoding="utf-8").splitlines():
        if PASSWORD_LABEL in line:
            values = re.findall(r"`([^`]+)`", line.split(PASSWORD_LABEL, 1)[1])
            if values:
                return values[0].encode("utf-8")
    raise KsefError(f"the secrets note has no line '{PASSWORD_LABEL}' with the value in backticks")


def load_cert(path: Path):
    data = Path(path).read_bytes()
    return x509.load_pem_x509_certificate(data) if b"-----BEGIN" in data else x509.load_der_x509_certificate(data)


def load_key(path: Path, password: bytes):
    data = Path(path).read_bytes()
    try:
        if b"-----BEGIN" in data:
            return serialization.load_pem_private_key(data, password=password)
        return serialization.load_der_private_key(data, password=password)
    except (ValueError, TypeError):
        raise KsefError(f"{Path(path).name}: the key cannot be opened with the password from the secrets note") \
            from None


def _base(path: Path) -> str:
    return SUCCESSOR.sub("", path.stem)


def pairs_on_disk(cert_path: Path, key_path: Path) -> list[tuple[Path, Path]]:
    """The configured pair and its successors `<name>.from-YYYY-MM-DD.crt/.key` in the same folders."""
    cert_path, key_path = Path(cert_path), Path(key_path)
    cbase, kbase = _base(cert_path), _base(key_path)
    out = [(cert_path, key_path)]
    for c in sorted(cert_path.parent.glob(f"{cbase}.from-*{cert_path.suffix}")):
        tag = c.stem[len(cbase):]
        k = key_path.parent / f"{kbase}{tag}{key_path.suffix}"
        if SUCCESSOR.search(c.stem) and k.exists() and (c, k) not in out:
            out.append((c, k))
    return out


def load_pairs(cred: dict, password: bytes) -> list[dict]:
    out = []
    for c, k in pairs_on_disk(cred["cert"], cred["key"]):
        cert = load_cert(c)
        out.append({"cert_file": c, "key_file": k, "cert": cert, "key": load_key(k, password),
                    "not_before": cert.not_valid_before_utc, "not_after": cert.not_valid_after_utc})
    return out


def pick_pair(pairs: list[dict], now: dt.datetime) -> dict:
    valid = [p for p in pairs if p["not_before"] <= now < p["not_after"]]
    if valid:
        return max(valid, key=lambda p: p["not_after"])
    future = sorted((p for p in pairs if p["not_before"] > now), key=lambda p: p["not_before"])
    if future:
        raise KsefError(f"no certificate is valid now; the successor starts {iso(future[0]['not_before'])}")
    raise KsefError("the KSeF certificate has expired: the owner must take a new one in Aplikacja Podatnika "
                    "(Certyfikaty, Wnioskuj o certyfikat, Uwierzytelnienie w systemie KSeF)")


def _warsaw_offset(t: dt.datetime) -> dt.timedelta:
    """CET/CEST: +2 h from the last Sunday of March 01:00 UTC to the last Sunday of October 01:00 UTC."""
    def last_sunday(year, month):
        d = dt.date(year, month, 31)
        return d - dt.timedelta(days=(d.weekday() + 1) % 7)
    t = t.astimezone(dt.timezone.utc)
    start = dt.datetime.combine(last_sunday(t.year, 3), dt.time(1), dt.timezone.utc)
    end = dt.datetime.combine(last_sunday(t.year, 10), dt.time(1), dt.timezone.utc)
    return dt.timedelta(hours=2 if start <= t < end else 1)


def successor_valid_from(not_after: dt.datetime) -> dt.datetime:
    """00:00 Polish time of the day after the day on which the old certificate expires (UTC result)."""
    local_day = (not_after + _warsaw_offset(not_after)).date()
    midnight = dt.datetime.combine(local_day + dt.timedelta(days=1), dt.time(0), dt.timezone.utc)
    return midnight - _warsaw_offset(midnight - dt.timedelta(hours=2))


def renew_due(not_after: dt.datetime, now: dt.datetime, within: int = RENEW_WITHIN_DAYS) -> bool:
    return not_after - now <= dt.timedelta(days=within)


def _new_key_like(key):
    if isinstance(key, ec.EllipticCurvePrivateKey):
        return ec.generate_private_key(key.curve)
    if isinstance(key, rsa.RSAPrivateKey):
        return rsa.generate_private_key(public_exponent=65537, key_size=max(2048, key.key_size))
    raise KsefError(f"unsupported key type {type(key).__name__}")


def write_new(path: Path, data: bytes) -> str:
    """Create a file that must not exist yet: an old key or certificate is never overwritten."""
    with open(path, "xb") as fh:
        fh.write(data)
    return path.name


def renew(client: Client, nip: str, pairs: list[dict], password: bytes, now: dt.datetime,
          within: int = RENEW_WITHIN_DAYS) -> dict:
    newest = max(pairs, key=lambda p: p["not_after"])
    days_left = (newest["not_after"] - now).days
    if not renew_due(newest["not_after"], now, within):
        return {"renewed": False, "days_left": days_left, "expires": iso(newest["not_after"]),
                "renew_from": iso(newest["not_after"] - dt.timedelta(days=within))}
    current = pick_pair(pairs, now)
    valid_from = successor_valid_from(newest["not_after"])
    tag = f".from-{(valid_from + _warsaw_offset(valid_from)).date().isoformat()}"
    base = newest["cert_file"].parent / (_base(newest["cert_file"]) + tag + newest["cert_file"].suffix)
    kbase = newest["key_file"].parent / (_base(newest["key_file"]) + tag + newest["key_file"].suffix)
    for p in (base, kbase):
        if p.exists():
            raise Refused(f"{p.name} exists already; never overwritten")
    acc = login(client, nip, current["key"], current["cert"])
    data = client.call("enrollment data", "GET", "/certificates/enrollments/data", token=acc).json()
    name = x509.Name([x509.NameAttribute(oid, data[k]) for k, oid in DN_FIELDS if data.get(k)])
    new_key = _new_key_like(current["key"])
    csr = x509.CertificateSigningRequestBuilder().subject_name(name).sign(new_key, hashes.SHA256())
    enr = client.call("enroll successor", "POST", "/certificates/enrollments", token=acc, expect=(202,), json={
        "certificateName": f"shramko agent from {tag[6:]}", "certificateType": "Authentication",
        "csr": b64(csr.public_bytes(serialization.Encoding.DER)), "validFrom": iso(valid_from)}).json()
    st = client.poll(lambda: client.call("enrollment status", "GET",
                                         f"/certificates/enrollments/{enr['referenceNumber']}", token=acc).json(),
                     lambda j: j["status"]["code"] != 100, timeout=240)
    if st["status"]["code"] != 200:
        raise Refused(f"enrollment refused: {json.dumps(st['status'], ensure_ascii=False)[:500]}")
    got = client.call("retrieve certificate", "POST", "/certificates/retrieve", token=acc,
                      json={"certificateSerialNumbers": [st["certificateSerialNumber"]]}).json()
    cert = x509.load_der_x509_certificate(base64.b64decode(got["certificates"][0]["certificate"]))
    spki = serialization.PublicFormat.SubjectPublicKeyInfo
    if cert.public_key().public_bytes(serialization.Encoding.DER, spki) != \
            new_key.public_key().public_bytes(serialization.Encoding.DER, spki):
        raise KsefError("the certificate KSeF returned does not match the new key")
    key_pem = new_key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                                    serialization.BestAvailableEncryption(password))
    out = {"renewed": True, "key_file": write_new(kbase, key_pem),
           "cert_file": write_new(base, cert.public_bytes(serialization.Encoding.PEM)),
           "serial": st["certificateSerialNumber"], "valid_from": iso(cert.not_valid_before_utc),
           "valid_to": iso(cert.not_valid_after_utc), "requested_valid_from": iso(valid_from),
           "old_expires": iso(newest["not_after"])}
    logout(client, acc)
    return out


def describe(pair: dict, now: dt.datetime) -> dict:
    """What can be shown of a local pair: no subject (it carries a PESEL or NIP)."""
    key = pair["key"]
    kind = f"EC {key.curve.name}" if isinstance(key, ec.EllipticCurvePrivateKey) else f"RSA {key.key_size}"
    serial = format(pair["cert"].serial_number, "X")
    return {"cert_file": pair["cert_file"].name, "serial": serial.zfill(len(serial) + len(serial) % 2),
            "valid_from": iso(pair["not_before"]), "valid_to": iso(pair["not_after"]),
            "days_left": (pair["not_after"] - now).days, "valid_now": pair["not_before"] <= now < pair["not_after"],
            "key": kind}


def remote_list(client: Client, acc: str) -> list[dict]:
    got = client.call("list certificates", "POST", "/certificates/query?pageSize=50", token=acc, json={}).json()
    keep = ("name", "type", "status", "validFrom", "validTo", "certificateSerialNumber")
    return [{k: c.get(k) for k in keep} for c in got.get("certificates") or []]


# ---------------------------------------------------------------- PDF for the buyer

FONT_CANDIDATES = (("C:/Windows/Fonts/arial.ttf", "C:/Windows/Fonts/arialbd.ttf"),
                   ("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
                    "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"),
                   ("/Library/Fonts/Arial.ttf", "/Library/Fonts/Arial Bold.ttf"))


def _fonts():
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont
    for regular, bold in FONT_CANDIDATES:
        if Path(regular).exists() and Path(bold).exists():
            pdfmetrics.registerFont(TTFont("Inv", regular))
            pdfmetrics.registerFont(TTFont("InvBd", bold))
            return "Inv", "InvBd"
    return "Helvetica", "Helvetica-Bold"


def render_pdf(xml_bytes: bytes, ksef_number: str, env: str, out: Path) -> dict:
    """A readable bilingual invoice with the KOD I QR and the KSeF number under it."""
    try:
        from reportlab.graphics import renderPDF
        from reportlab.graphics.barcode.qr import QrCodeWidget
        from reportlab.graphics.shapes import Drawing
        from reportlab.lib.pagesizes import A4
        from reportlab.lib.utils import simpleSplit
        from reportlab.pdfgen import canvas
    except ImportError:
        raise KsefError("the PDF needs reportlab: pip install .[pdf]") from None
    info = fa3.parse(xml_bytes)
    url = kod_i_url(xml_bytes, env)
    regular, bold = _fonts()
    c = canvas.Canvas(str(out), pagesize=A4)
    c.setTitle(f"Faktura {info['number']}")
    W, H = A4
    y = H - 60

    def line(text, size=10, strong=False, x=50, dy=14):
        nonlocal y
        c.setFont(bold if strong else regular, size)
        c.drawString(x, y, text)
        y -= dy

    qr = QrCodeWidget(url)
    x0, y0, x1, y1 = qr.getBounds()
    side = 120
    d = Drawing(side, side, transform=[side / (x1 - x0), 0, 0, side / (y1 - y0), 0, 0])
    d.add(qr)
    renderPDF.draw(d, c, W - 50 - side, H - 40 - side)
    c.setFont(regular, 7)
    c.drawCentredString(W - 50 - side / 2, H - 50 - side, ksef_number)
    line(f"Faktura nr {info['number']}  /  Invoice No. {info['number']}", 15, True, dy=22)
    line(f"Data wystawienia / Issue date: {info['issue_date']}")
    line(f"Data sprzedaży / Date of supply: {info['sale_date']}")
    line(f"Waluta / Currency: {info['currency']}")
    line(f"Numer KSeF / KSeF number: {ksef_number}", dy=24)
    y = min(y, H - 50 - side - 22)                 # the parties start below the QR and its caption
    top = y
    s, b = info["seller"], info["buyer"]
    line("Sprzedawca / Seller", 11, True)
    for t in (s["name"], s["line1"], s["line2"], f"NIP / VAT ID: PL{s['nip']}"):
        if t:
            line(t)
    after_seller = y
    y = top
    line("Nabywca / Buyer", 11, True, x=320)
    label = {"pl": "NIP", "eu": "Numer VAT / VAT ID", "non_eu": "Nr identyfikacyjny / Tax ID"}[b["kind"]]
    ident = f"{label}: {b['id']}" if b["id"] else "Brak identyfikatora / No tax ID"
    for t in (b["name"], b["line1"], b["line2"], b["country"] if b["kind"] != "pl" else None, ident):
        if t:
            for part in simpleSplit(t, regular, 10, W - 320 - 50):
                line(part, x=320)
    y = min(y, after_seller) - 16
    line("Pozycje / Items", 11, True, dy=16)
    cols = [50, 72, 330, 375, 430, 495]
    c.setFont(bold, 8)
    for x, h in zip(cols, ["Lp.", "Nazwa / Description", "Ilość", "Cena netto", "Wartość netto", "Stawka"]):
        c.drawString(x, y, h)
    y -= 13
    for ln in info["lines"]:
        c.setFont(regular, 8)
        c.drawString(cols[0], y, ln["n"])
        c.drawString(cols[2], y, f"{ln['quantity']} {ln['unit']}")
        c.drawString(cols[3], y, ln["unit_price"])
        c.drawString(cols[4], y, f"{ln['net']} {info['currency']}")
        c.drawString(cols[5], y, ln["rate"])
        for part in simpleSplit(ln["description"], regular, 8, cols[2] - cols[1] - 6):
            c.drawString(cols[1], y, part)
            y -= 11
        y -= 3
        if y < 140:
            c.showPage()
            y = H - 60
    y -= 8
    names = {"P_13_1": "Netto 23% / Net 23%", "P_14_1": "VAT 23%", "P_13_2": "Netto 8% / Net 8%",
             "P_14_2": "VAT 8%", "P_13_3": "Netto 5% / Net 5%", "P_14_3": "VAT 5%",
             "P_13_8": "Netto, np. (poza terytorium kraju) / Net, outside the scope of Polish VAT",
             "P_13_9": "Netto, np. art. 100 ust. 1 pkt 4 / Net, reverse charge"}
    for field, amount in info["sums"].items():
        line(f"{names.get(field, field)}: {amount} {info['currency']}")
    line(f"Do zapłaty / Total due: {info['gross']} {info['currency']}", 11, True, dy=20)
    if info["reverse_charge"]:
        line("Odwrotne obciążenie / Reverse charge: VAT to be accounted for by the recipient.", 9)
    for key, value in info["notes"]:
        if key != "Adnotacja":
            for part in simpleSplit(value, regular, 9, W - 100):
                line(part, 9)
    y -= 6
    line("Faktura wystawiona w Krajowym Systemie e-Faktur (KSeF). Kod QR: weryfikacja faktury w KSeF.", 8)
    line("Invoice issued in the Polish National e-Invoicing System (KSeF). Scan the QR code to verify it.", 8)
    c.showPage()
    c.save()
    return {"pdf": str(out), "kod_i_url": url, "font": regular}


# ---------------------------------------------------------------- VIES before an EU sale

def check_vies(info: dict, xml_path: Path, env: str, home=None) -> dict:
    """VIES on the day of the send for an EU buyer; the answer is kept next to the XML (and on PROD in the
    counterparty evidence of the month of the sale). An invalid number stops the send."""
    from . import counterparty_check as cc
    requester = None
    if env == "prod":
        from .ledger import ledger_home
        home = ledger_home(home)
        requester = cc.own_vat_id(home, info["sale_date"][:7])
    try:
        rec = cc.vies(info["buyer"]["id"], requester)
    except cc.CheckError as exc:
        raise KsefError(f"VIES gave no answer, the send waits: {exc}") from None
    rec["invoice"] = info["number"]
    xml_path.with_suffix(".vies.json").write_text(json.dumps(rec, ensure_ascii=False, indent=1), encoding="utf-8")
    if env == "prod":
        period = info["sale_date"][:7]
        path = cc.checks_path(Path(home) / period[:4] / period[5:7], period)
        checks = cc.load(path)
        cc._merge(checks, "vies", cc.VIES_URL, [rec])
        checks.update(checked_on=rec["checked_on"], checked_by="ksef_send send")
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(checks, ensure_ascii=False, indent=1), encoding="utf-8")
    if rec["valid"] is not True:
        ref = rec.get("request_identifier") or "no consultation number"
        raise Refused(f"VIES: {rec['vat_id']} is not valid ({ref}); the invoice is not sent")
    return rec


# ---------------------------------------------------------------- commands

def guard(env: str, prod_flag: bool, config: dict):
    if env == "prod":
        if not prod_flag:
            raise Refused("PROD needs --prod as well as --env prod")
        ks = config.get("ksef") or {}
        if not ks.get("cert") or not ks.get("key"):
            raise Refused("PROD needs ksef.cert and ksef.key in the private config")
    elif prod_flag:
        raise Refused("--prod given with --env test")


def context_nip(config: dict, env: str, home=None) -> str:
    if env == "test":
        nip = fa3.nip_of((config.get("ksef") or {}).get("test_nip"))
        if not nip:
            raise KsefError("set ksef.test_nip (the synthetic TEST seller) in the private config")
        return nip
    from .counterparty_check import own_vat_id
    from .ledger import ledger_home
    nip = fa3.nip_of(own_vat_id(ledger_home(home)))
    if not nip:
        raise KsefError("set own_vat_id in the private config: the seller NIP on PROD")
    return nip


def _record_path(xml_path: Path) -> Path:
    return xml_path.with_suffix(".ksef.json")


def cmd_send(a, config) -> dict:
    xml_path = Path(a.xml)
    xml = xml_path.read_bytes()
    errors = fa3.validate(xml)
    if errors:
        raise Refused("XSD: " + "; ".join(errors[:5]))
    info = fa3.parse(xml)
    nip = context_nip(config, a.env, a.home)
    if info["seller"]["nip"] != nip:
        raise Refused(f"the seller NIP of the invoice is not the {a.env} context NIP of the config")
    rec_path = _record_path(xml_path)
    if rec_path.exists():
        old = json.loads(rec_path.read_text(encoding="utf-8"))
        if old.get("ksef_number") or old.get("status") == "submitted":
            raise Refused(f"{xml_path.name} was sent already ({old.get('ksef_number') or 'status unknown'}, "
                          f"{rec_path.name}); a second send would issue the invoice twice")
    warnings = []
    vies = None
    if info["buyer"]["kind"] == "eu":
        if a.skip_vies:
            if a.env != "test":
                raise Refused("--skip-vies is for TEST only")
            warnings.append("VIES skipped (TEST, synthetic buyer)")
        else:
            vies = check_vies(info, xml_path, a.env, a.home)
            if vies.get("request_date") and vies["request_date"] != info["issue_date"]:
                warnings.append(f"VIES answered for {vies['request_date']}, the invoice is dated {info['issue_date']}")
    cred = credentials(config, a.env)
    password = key_password(cred["note"])
    now = utcnow()
    pair = pick_pair(load_pairs(cred, password), now)
    record = {"env": a.env, "xml": xml_path.name, "number": info["number"], "issue_date": info["issue_date"],
              "buyer_kind": info["buyer"]["kind"], "gross": info["gross"], "currency": info["currency"],
              "invoice_sha256": b64(sha256(xml)), "sent_at": iso(now), "certificate": pair["cert_file"].name,
              "vies": xml_path.with_suffix(".vies.json").name if vies else None, "warnings": warnings}

    def save(suffix, data):
        if suffix:
            target = xml_path.with_name(f"{xml_path.stem}.{suffix}")
            target.write_bytes(data)
            return target.name
        rec_path.write_text(json.dumps(record, ensure_ascii=False, indent=1), encoding="utf-8")
        return rec_path.name

    client = Client(a.env)
    try:
        send_invoice(client, xml, nip, pair["key"], pair["cert"], record, save)
    finally:
        if record.get("session_reference"):
            save(None, None)
    return {k: record.get(k) for k in ("env", "number", "ksef_number", "kod_i_url", "download_hash_matches",
                                       "upo_invoice", "upo_session", "vies", "warnings")} | {"record": rec_path.name}


def cmd_ping(a, config) -> dict:
    cred = credentials(config, a.env)
    pair = pick_pair(load_pairs(cred, key_password(cred["note"])), utcnow())
    client = Client(a.env)
    acc = login(client, context_nip(config, a.env, a.home), pair["key"], pair["cert"])
    sref, _, _ = open_session(client, acc)
    client.call("close session", "POST", f"/sessions/online/{sref}/close", token=acc, expect=(204,))
    st = client.call("session status", "GET", f"/sessions/{sref}", token=acc).json().get("status")
    logout(client, acc)
    return {"env": a.env, "login": "ok", "session": sref, "closed": True, "session_status": st,
            "certificate": pair["cert_file"].name}


def cmd_cert(a, config) -> dict:
    cred = credentials(config, a.env)
    password = key_password(cred["note"])
    pairs = load_pairs(cred, password)
    now = utcnow()
    if a.action == "renew":
        return {"env": a.env, **renew(Client(a.env), context_nip(config, a.env, a.home), pairs, password, now)}
    out = {"env": a.env, "local": [describe(p, now) for p in pairs]}
    newest = max(pairs, key=lambda p: p["not_after"])
    out["renewal_due"] = renew_due(newest["not_after"], now)
    if not a.local:
        client = Client(a.env)
        pair = pick_pair(pairs, now)
        acc = login(client, context_nip(config, a.env, a.home), pair["key"], pair["cert"])
        out["ksef"] = remote_list(client, acc)
        logout(client, acc)
    return out


def cmd_pdf(a, config) -> dict:
    xml_path = Path(a.xml)
    xml = xml_path.read_bytes()
    env = a.env
    rec_path = _record_path(xml_path)
    if rec_path.exists():
        rec = json.loads(rec_path.read_text(encoding="utf-8"))
        if rec.get("ksef_number") and rec["ksef_number"] != a.ksef_number:
            raise Refused(f"{rec_path.name} records KSeF number {rec['ksef_number']}, not {a.ksef_number}")
        env = rec.get("env") or env
    out = Path(a.out) if a.out else xml_path.with_suffix(".pdf")
    if out.exists():
        raise Refused(f"{out.name} exists; not overwritten")
    return render_pdf(xml, a.ksef_number, env, out)


def main(argv=None) -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(prog="python -m shramko_ksiegowy.ksef_send",
                                 description="Issue FA(3) invoices in KSeF and keep the KSeF certificate alive.")
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("send", help="send an FA(3) XML, keep the UPOs, compare the download, give KOD I")
    s.add_argument("xml")
    s.add_argument("--skip-vies", action="store_true", help="TEST only: a synthetic EU buyer VIES does not know")
    p = sub.add_parser("ping", help="login, open and close an empty session")
    c = sub.add_parser("cert", help="KSeF certificates: status, renew")
    c.add_argument("action", choices=("status", "renew"))
    c.add_argument("--local", action="store_true", help="status: only the local files, no login")
    f = sub.add_parser("pdf", help="PDF for the buyer with the KOD I QR and the KSeF number")
    f.add_argument("xml")
    f.add_argument("--ksef-number", required=True)
    f.add_argument("--out")
    for x in (s, p, c, f):
        x.add_argument("--env", choices=tuple(ENVS), default="test")
        x.add_argument("--prod", action="store_true", help="required with --env prod")
        x.add_argument("--home", help="ledger home (default: SHRAMKO_LEDGER_HOME or the config)")
    a = ap.parse_args(argv)
    from .ledger import load_config
    try:
        config = load_config()
        guard(a.env, a.prod, config)
        handler = {"send": cmd_send, "ping": cmd_ping, "cert": cmd_cert, "pdf": cmd_pdf}[a.cmd]
        result = handler(a, config)
    except Refused as exc:
        print(f"REFUSED: {exc}", file=sys.stderr)
        return 4
    except (KsefError, fa3.Fa3Error, OSError, ValueError, KeyError) as exc:
        print(f"ERROR: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 2
    print(json.dumps(result, ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
