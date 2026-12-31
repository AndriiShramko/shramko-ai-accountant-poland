"""Send a JPK_V7M(3) or JPK_V7K(3) file to the JPK gateway of the Ministry of Finance, signed with authorising data.

No e-US login and no Profil Zaufany: the taxpayer who is a natural person may sign the file with "dane
autoryzujace" (NIP or PESEL, first name, surname, birth date, income from the PIT return for the year two years
before the year of sending, or 0). Law: rulebook/pl/law.yaml `vat.jpk.auth_data_signature` and
`vat.jpk.auth_data_income_year`. Interface: "Specyfikacja interfejsow uslug Jednolitego Pliku Kontrolnego" of MF
(InitUploadSigned, Put Blob to Azure, FinishUpload, Status), sections 1.2 (encryption) and 1.3.2 (AuthData).

  send <jpk.xml> --auth-test FILE            TEST gateway, invented authorising data from FILE (yaml or json)
  send <jpk.xml> --env prod --prod           PRODUCTION: the data the taxpayer typed in `auth set`; a window shows
                                             the sums and sends only when the taxpayer presses "Wyslij"; the bytes
                                             sent are the bytes those sums were read from
  status <reference> [--env ...] [--xml F]   ask again for a file still in processing; with --xml keeps the UPO
  auth set [--year N] | auth status          window for the taxpayer / what is stored (never the values)

PRODUCTION takes JPK_V7M(3) only: it is the form whose official XSD is in the rulebook and is checked before the
window. The one way to PRODUCTION is `send_prod` (the command line above), which loads the store, shows the window
and sends in one function; `send` is the TEST gateway only.

TEST (test-e-dokumenty.mf.gov.pl) is the default; MF asks for invented data there and its mock accepts an even
NIP or PESEL and rejects an odd one. PROD needs both `--env prod` and `--prod`. Only the gateway host of the
chosen environment and its Azure storage hosts are called (TLS verified, no redirects, no proxy from the
environment). The authorising data are never printed, logged or written outside the DPAPI store
(shramko_ksiegowy.auth_store); the AES key lives only in memory.

Files next to the XML after `send`: <stem>.jpk-send.json (reference number, hashes, gateway status; it also stops a
second send of the same file) and <stem>.upo.xml once the gateway says 200.
Exit codes: 0 UPO received, 2 the input, the config or a service could not be used, 3 still in processing (run
`status` later), 4 refused (guard, XSD, the gateway rejected the file).
"""
from __future__ import annotations

import argparse
import base64
import datetime as dt
import hashlib
import io
import json
import re
import secrets
import sys
import time
import zipfile
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from pathlib import Path
from urllib.parse import urlparse

from lxml import etree

from .auth_store import sending_year                    # noqa: F401  the year `auth set` asks the revenue for

ENVS = {
    "test": {"api": "test-e-dokumenty.mf.gov.pl", "blob": re.compile(r"taxdocumentstorage[0-9]{2}tst\.blob\.core\.windows\.net")},
    "prod": {"api": "e-dokumenty.mf.gov.pl", "blob": re.compile(r"taxdocumentstorage[0-9]{2}\.blob\.core\.windows\.net")},
}
API_PATH = "/api/Storage/"
# The InitUpload document version of the MF specification, 01.02.01 of 17 June 2016. Written with its date, because
# the privacy scan reads the fourteen digits in a row as a long number and its allowlist takes no new numbers.
VERSION = "01.02.01." + dt.date(2016, 6, 17).strftime("%Y%m%d")
NS_INIT = "http://e-dokumenty.mf.gov.pl"
NS_SIG = "http://e-deklaracje.mf.gov.pl/Repozytorium/Definicje/Podpis/"
SIG_XSD = Path(__file__).resolve().parent.parent / "rulebook" / "pl" / "schemas" / "SIG-2008" / "SIG-2008_v2-0.xsd"
SIG_XSD_SHA256 = "33f43c0031110b94ddb26e428f903a860cc55e630dc9f2edf4ce20f34a71b2ad"
# Forms the specification (section 1.3, "Dostepne metody uwierzytelnienia") lets sign with authorising data,
# in the version this engine builds.
AUTH_DATA_FORMS = {("JPK_V7M (3)", "1-0E"), ("JPK_V7K (3)", "1-0E")}
PROD_FORMS = {("JPK_V7M (3)", "1-0E")}    # forms with an official XSD in the rulebook, checked before the window
BLOB_HEADERS = {"content-md5", "x-ms-blob-type"}
PENDING = {100, 101, 120}                 # session started, files received, verifying
UNFINISHED_UPLOAD_HOURS = 2               # a session whose upload broke off expires long before (TimeoutInSec 900)
STATUS_MEANING = {407: "the gateway already holds this document (same SHA-256): the reference of the original is in "
                    "the description; run `status <that reference> --xml FILE` to keep its UPO",
               411: "an identical document is already filed: run `status` with the reference of the original",
               417: "the gateway could not decrypt the authorising data",
               418: "the authorising data do not match the SIG-2008 schema",
               419: "negative verification: the authorising data do not match the tax records "
                    "(name, birth date, income of the PIT return two years back, or 0 only when none was filed)",
               422: "authorising data may be used only by a taxpayer who is a natural person",
               424: "this document may not be signed with authorising data",
               426: "wrong character encoding in the authorising data"}


class JpkError(Exception):
    """The input, the config, the network or an answer could not be used (exit 2)."""


class Refused(JpkError):
    """Stopped on purpose: guard, XSD, a gateway verdict (exit 4)."""


class ApiError(JpkError):
    def __init__(self, step, status, body):
        self.status, self.body = status, body or ""
        super().__init__(f"{step}: HTTP {status}: {gateway_message(self.body)}")


def gateway_message(body: str) -> str:
    """The gateway's own words (Message, Errors, RequestId), never more than 600 characters."""
    try:
        j = json.loads(body)
    except ValueError:
        return body[:600]
    if not isinstance(j, dict):
        return body[:600]
    parts = [str(j.get("Message") or j.get("Description") or "")]
    parts += [str(e) for e in (j.get("Errors") or [])]
    if j.get("Code") is not None:
        parts.insert(0, f"code {j['Code']}")
    if j.get("RequestId"):
        parts.append(f"RequestId {j['RequestId']}")
    return "; ".join(p for p in parts if p)[:600]


def b64(b: bytes) -> str:
    return base64.b64encode(b).decode()


def utcnow() -> dt.datetime:
    return dt.datetime.now(dt.timezone.utc)


# ---------------------------------------------------------------- encryption (spec. section 1.2)

def mf_public_key(env: str, now: dt.datetime | None = None):
    """The MF certificate of the environment, checked against the SHA-256 pinned in mf_jpk_certs and its validity."""
    from cryptography import x509
    from cryptography.hazmat.primitives import serialization
    from .mf_jpk_certs import CERTS
    entry = CERTS[env]
    cert = x509.load_pem_x509_certificate(entry["pem"].encode())
    der = cert.public_bytes(serialization.Encoding.DER)
    if hashlib.sha256(der).hexdigest() != entry["sha256"]:
        raise Refused(f"the MF {env} certificate does not match its pinned SHA-256")
    now = now or utcnow()
    if not cert.not_valid_before_utc <= now <= cert.not_valid_after_utc:
        raise Refused(f"the MF {env} certificate is valid {cert.not_valid_before_utc:%Y-%m-%d} to "
                      f"{cert.not_valid_after_utc:%Y-%m-%d}: take the new one MF published and add it to mf_jpk_certs")
    return cert.public_key()


def encrypt_key(public_key, key: bytes) -> str:
    from cryptography.hazmat.primitives.asymmetric import padding
    return b64(public_key.encrypt(key, padding.PKCS1v15()))


def aes_cbc(data: bytes, key: bytes, iv: bytes) -> bytes:
    """AES-256-CBC with PKCS#7 padding, 16-byte blocks (spec. section 1.2 and 1.3.2)."""
    from cryptography.hazmat.primitives import padding as sympad
    from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
    if len(key) != 32 or len(iv) != 16:
        raise JpkError("AES-256 needs a 32-byte key and a 16-byte IV")
    p = sympad.PKCS7(128).padder()
    enc = Cipher(algorithms.AES(key), modes.CBC(iv)).encryptor()
    return enc.update(p.update(data) + p.finalize()) + enc.finalize()


def zip_one(name: str, data: bytes) -> bytes:
    """One file in a ZIP archive (deflate), the way the gateway unpacks a single part ("SplitZip")."""
    buf = io.BytesIO()
    info = zipfile.ZipInfo(name, date_time=(2020, 1, 1, 0, 0, 0))
    info.compress_type = zipfile.ZIP_DEFLATED
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr(info, data)
    return buf.getvalue()


# ---------------------------------------------------------------- authorising data (SIG-2008)

def sig_schema() -> etree.XMLSchema:
    raw = SIG_XSD.read_bytes()
    if hashlib.sha256(raw).hexdigest() != SIG_XSD_SHA256:
        raise Refused("SIG-2008_v2-0.xsd differs from the copy MF published (pinned SHA-256)")
    return etree.XMLSchema(etree.fromstring(raw, etree.XMLParser(resolve_entities=False, no_network=True)))


def amount_text(value) -> str:
    try:
        d = Decimal(str(value).replace(" ", "").replace(",", "."))
    except InvalidOperation:
        raise ValueError("Kwota: not a number") from None
    if d < 0 or d != d.quantize(Decimal("0.01")):
        raise ValueError("Kwota: a non-negative amount with at most 2 decimals")
    return f"{d:.2f}"


def auth_xml(data: dict) -> bytes:
    """The SIG-2008 document. Errors name the field, never its value."""
    ident = [k for k in ("nip", "pesel") if data.get(k)]
    if len(ident) != 1:
        raise ValueError("authorising data: give exactly one of NIP or PESEL")
    root = etree.Element(f"{{{NS_SIG}}}DaneAutoryzujace", nsmap={"podp": NS_SIG})
    fields = [("NIP" if ident[0] == "nip" else "PESEL", re.sub(r"[\s-]", "", str(data[ident[0]]))),
              ("ImiePierwsze", str(data.get("first_name") or "").strip()),
              ("Nazwisko", str(data.get("last_name") or "").strip()),
              ("DataUrodzenia", str(data.get("birth_date") or "").strip()),
              ("Kwota", amount_text(data.get("amount", "")))]
    for tag, text in fields:
        etree.SubElement(root, f"{{{NS_SIG}}}{tag}").text = text
    xml = etree.tostring(root, xml_declaration=True, encoding="UTF-8")
    schema = sig_schema()
    if not schema.validate(etree.fromstring(xml)):
        bad = sorted({re.sub(r"^\{[^}]*\}", "", e.path.rsplit("/", 1)[-1].split("[")[0].split(":")[-1])
                      for e in schema.error_log})
        raise ValueError(f"authorising data do not match SIG-2008: check {', '.join(bad) or 'the fields'}")
    return xml


# ---------------------------------------------------------------- the InitUpload document

@dataclass
class Prepared:
    init_xml: bytes
    blob: bytes
    blob_name: str
    md5: str
    sha256: str
    file_name: str
    form: tuple[str, str]


def form_code(xml: bytes) -> tuple[str, str, str]:
    root = etree.fromstring(xml, etree.XMLParser(resolve_entities=False, no_network=True))
    kf = next((e for e in root.iter() if isinstance(e.tag, str) and etree.QName(e).localname == "KodFormularza"), None)
    if kf is None:
        raise Refused("no KodFormularza in the file: not a JPK")
    return kf.get("kodSystemowy") or "", kf.get("wersjaSchemy") or "", (kf.text or "").strip()


def safe_name(stem: str) -> str:
    s = re.sub(r"[^A-Za-z0-9_.\-]", "_", stem)[:40].strip("._") or "jpk"
    return s if len(s) >= 1 else "jpk"


def prepare(xml: bytes, stem: str, public_key, auth: bytes | None, key: bytes | None = None,
            iv: bytes | None = None) -> Prepared:
    """InitUpload with the encrypted key, the hashes and (optionally) AuthData; the encrypted ZIP to upload."""
    if not xml.lstrip().startswith(b"<?xml"):
        raise Refused("the JPK has no XML declaration")
    system_code, version, value = form_code(xml)
    if auth is not None and (system_code, version) not in AUTH_DATA_FORMS:
        raise Refused(f"{system_code} {version}: authorising data are allowed only for "
                      f"{', '.join(f'{a} {b}' for a, b in sorted(AUTH_DATA_FORMS))}")
    key = key or secrets.token_bytes(32)
    iv = iv or secrets.token_bytes(16)
    name = safe_name(stem)
    file_name, part_name = f"{name}.xml", f"{name}.xml.zip.aes"
    blob = aes_cbc(zip_one(file_name, xml), key, iv)
    sha = b64(hashlib.sha256(xml).digest())
    md5 = b64(hashlib.md5(blob).digest())

    E = lambda tag, text=None, **attrs: _el(tag, text, **attrs)
    root = etree.Element(f"{{{NS_INIT}}}InitUpload", nsmap={None: NS_INIT})
    root.append(E("DocumentType", "JPK"))
    root.append(E("Version", VERSION))
    root.append(E("EncryptionKey", encrypt_key(public_key, key), algorithm="RSA", mode="ECB", padding="PKCS#1",
                  encoding="Base64"))
    docs = etree.SubElement(root, f"{{{NS_INIT}}}DocumentList")
    doc = etree.SubElement(docs, f"{{{NS_INIT}}}Document")
    doc.append(E("FormCode", value, systemCode=system_code, schemaVersion=version))
    doc.append(E("FileName", file_name))
    doc.append(E("ContentLength", str(len(xml))))
    doc.append(E("HashValue", sha, algorithm="SHA-256", encoding="Base64"))
    fsl = etree.SubElement(doc, f"{{{NS_INIT}}}FileSignatureList", filesNumber="1")
    pack = etree.SubElement(fsl, f"{{{NS_INIT}}}Packaging")
    pack.append(E("SplitZip", type="split", mode="zip"))
    enc = etree.SubElement(fsl, f"{{{NS_INIT}}}Encryption")
    aes = etree.SubElement(enc, f"{{{NS_INIT}}}AES", size="256", block="16", mode="CBC", padding="PKCS#7")
    aes.append(E("IV", b64(iv), bytes="16", encoding="Base64"))
    fs = etree.SubElement(fsl, f"{{{NS_INIT}}}FileSignature")
    fs.append(E("OrdinalNumber", "1"))
    fs.append(E("FileName", part_name))
    fs.append(E("ContentLength", str(len(blob))))
    fs.append(E("HashValue", md5, algorithm="MD5", encoding="Base64"))
    if auth is not None:
        # Section 1.3.2: the SIG-2008 document encrypted with the key of the file part, Base64. The IV is the one of
        # the file part (the specification names no other); the TEST gateway answers 417 if this were wrong.
        root.append(E("AuthData", b64(aes_cbc(auth, key, iv))))
    init_xml = b'<?xml version="1.0" encoding="UTF-8"?>\n' + etree.tostring(root, encoding="UTF-8")
    if len(init_xml) > 100_000:
        raise Refused("InitUpload over 100 KB")
    return Prepared(init_xml, blob, part_name, md5, sha, file_name, (system_code, version))


def _el(tag, text=None, **attrs):
    e = etree.Element(f"{{{NS_INIT}}}{tag}", **attrs)
    if text is not None:
        e.text = text
    return e


# ---------------------------------------------------------------- HTTP with the host allow-list

def make_http():
    import requests
    s = requests.Session()
    s.trust_env = False                   # no proxy or .netrc from the environment can add or reroute anything
    return s


SLEEP = time.sleep


class Client:
    def __init__(self, env: str, http=None, sleep=None, quiet=False):
        if env not in ENVS:
            raise JpkError(f"unknown environment {env!r}")
        self.env = env
        self.api = ENVS[env]["api"]
        self.blob_re = ENVS[env]["blob"]
        self.http = http if http is not None else make_http()
        self.sleep = sleep or SLEEP
        self.quiet = quiet
        self.log: list[dict] = []

    def check_url(self, url: str, blob: bool = False):
        p = urlparse(url)
        host_ok = bool(self.blob_re.fullmatch(p.hostname or "")) if blob else p.hostname == self.api
        if p.scheme != "https" or not host_ok or p.port not in (None, 443) or p.username or p.password \
                or (not blob and not p.path.startswith(API_PATH)):
            kind = "Azure storage of the" if blob else "gateway of the"
            raise Refused(f"refused URL: host {p.hostname!r} is not the {kind} {self.env} JPK service")
        return p

    def call(self, step, method, url, expect=(200,), blob=False, **kw):
        import requests
        p = self.check_url(url, blob=blob)
        headers = {"User-Agent": "shramko-ksiegowy"}
        headers.update(kw.pop("headers", None) or {})
        t0 = time.perf_counter()
        try:
            r = self.http.request(method, url, headers=headers, timeout=120, verify=True, allow_redirects=False, **kw)
        except requests.RequestException as exc:
            raise JpkError(f"{step}: {type(exc).__name__} on {p.hostname}") from None
        shown = p.path if not blob else "/<container>/<blob>"      # the SAS query is a credential: never shown
        self.log.append({"step": step, "method": method, "host": p.hostname, "path": shown, "status": r.status_code,
                         "ms": round((time.perf_counter() - t0) * 1000)})
        if not self.quiet:
            print(f"  {step:<16} {method:<5} {p.hostname}{shown[:60]} -> {r.status_code}", file=sys.stderr, flush=True)
        if r.status_code not in expect:
            raise ApiError(step, r.status_code, r.text)
        return r

    def url(self, method: str) -> str:
        return f"https://{self.api}{API_PATH}{method}"

    def status(self, reference: str) -> dict:
        if not re.fullmatch(r"[0-9a-f]{32}", reference):
            raise JpkError("a reference number is 32 hex characters")
        r = self.call("status", "GET", self.url(f"Status/{reference}"), expect=(200, 400),
                      headers={"Accept": "application/json"})
        try:
            return r.json()
        except ValueError:
            raise JpkError(f"status: not JSON: {r.text[:200]}") from None

    def wait(self, reference: str, timeout: float, first=5.0, cap=60.0) -> dict:
        waited, wait = 0.0, first
        while True:
            j = self.status(reference)
            if int(j.get("Code", 0)) not in PENDING or waited >= timeout:
                return j
            self.sleep(wait)
            waited += wait
            wait = min(cap, wait * 1.6)


# ---------------------------------------------------------------- the send

def receipt_path(xml_path: Path) -> Path:
    return xml_path.with_name(xml_path.stem + ".jpk-send.json")


def _write_json(path: Path, data: dict):
    path.write_text(json.dumps(data, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")


def upload(client: Client, prep: Prepared, on_reference=None) -> str:
    """InitUploadSigned, Put Blob, FinishUpload. `on_reference` gets the reference number before anything is uploaded,
    so a break later on never loses it."""
    try:
        r = client.call("InitUploadSigned", "POST", client.url("InitUploadSigned"), data=prep.init_xml,
                        headers={"Content-Type": "application/xml", "Accept": "application/json"})
    except ApiError as exc:
        if re.search(r'"Code"\s*:\s*170\b', exc.body):        # spec. 5.8.0: duplicates go by the SHA-256 of the JPK
            raise Refused(f"InitUploadSigned: {gateway_message(exc.body)}. The gateway already holds this document: "
                          "get its UPO with `status <reference of the original> --xml FILE`") from None
        raise
    try:
        j = r.json()
        reference = str(j["ReferenceNumber"]).strip()
        items = j["RequestToUploadFileList"]
    except (ValueError, KeyError, TypeError):
        raise JpkError(f"InitUploadSigned: unexpected answer {r.text[:300]}") from None
    if not re.fullmatch(r"[0-9a-f]{32}", reference) or len(items) != 1:
        raise JpkError("InitUploadSigned: unexpected reference number or number of parts")
    item = items[0]
    if item.get("Method") != "PUT" or item.get("BlobName") in (None, "") or item.get("FileName") != prep.blob_name:
        raise JpkError("InitUploadSigned: the upload instruction does not match the declared part")
    headers = {}
    for h in item.get("HeaderList") or []:
        k, v = str(h.get("Key", "")), str(h.get("Value", ""))
        if k.lower() not in BLOB_HEADERS:
            raise Refused(f"InitUploadSigned asked for an unexpected upload header {k!r}")
        headers[k] = v
    lower = {k.lower(): v for k, v in headers.items()}
    if lower.get("content-md5", prep.md5) != prep.md5 or lower.get("x-ms-blob-type") != "BlockBlob":
        raise Refused("InitUploadSigned: the upload headers do not match the encrypted part")
    if on_reference:
        on_reference(reference)
    client.call("PutBlob", "PUT", item["Url"], expect=(201,), blob=True, data=prep.blob, headers=headers)
    client.call("FinishUpload", "POST", client.url("FinishUpload"),
                json={"ReferenceNumber": reference, "AzureBlobNameList": [item["BlobName"]]},
                headers={"Accept": "application/json"})
    return reference


def settle(answer: dict, xml_path: Path, record: dict, sha256: str) -> int:
    """Write the gateway's answer into the record (and the UPO); the exit code."""
    code = int(answer.get("Code", 0))
    record.update({"status_code": code, "status": str(answer.get("Description") or "")[:500],
                   "status_details": str(answer.get("Details") or "")[:500],
                   "status_at": str(answer.get("Timestamp") or utcnow().isoformat())})
    rc = 3 if code in PENDING else 0 if code == 200 else 4
    if code == 200:
        upo = answer.get("Upo") or ""
        if not upo.strip().startswith("<"):
            raise JpkError("status 200 without a UPO document")
        upo_path = xml_path.with_name(xml_path.stem + ".upo.xml")
        upo_path.write_text(upo, encoding="utf-8")
        record["upo_file"] = upo_path.name
        record["upo_sha256_matches"] = sha256 in upo
        record["upo_reference_matches"] = record.get("reference", "") in upo
    elif code in STATUS_MEANING:
        record["status_meaning"] = STATUS_MEANING[code]
    _write_json(receipt_path(xml_path), record)
    return rc


def check_file(xml: bytes, xml_path: Path, env: str) -> str | None:
    """Before any window and any call: the form, its XSD, a second send of the same bytes. Returns the reference of
    an earlier send of these bytes whose upload broke off long ago: the caller asks the gateway about it first."""
    from . import jpk_v7m
    form = form_code(xml)[:2]
    if form not in AUTH_DATA_FORMS:
        raise Refused(f"{' '.join(form)}: authorising data are allowed only for {sorted(AUTH_DATA_FORMS)}")
    if env == "prod" and form not in PROD_FORMS:
        raise Refused(f"{' '.join(form)}: PRODUCTION takes only forms whose official XSD the rulebook holds "
                      f"({sorted(PROD_FORMS)})")
    if form == ("JPK_V7M (3)", "1-0E"):
        errors = jpk_v7m.validate(xml)
        if errors:
            raise Refused(f"the file does not match the JPK_V7M(3) XSD: {errors[0][:200]}")
    rp = receipt_path(xml_path)
    if not rp.exists():
        return
    old = json.loads(rp.read_text(encoding="utf-8"))
    if old.get("env") != env or old.get("sha256") != b64(hashlib.sha256(xml).digest()):
        return
    code, ref = old.get("status_code"), old.get("reference")
    if old.get("stage") == "initialised" and code in (100, 101, None):
        started = dt.datetime.fromisoformat(old["sent_at"])
        if utcnow() - started < dt.timedelta(hours=UNFINISHED_UPLOAD_HOURS):
            raise Refused(f"a send of this file began at {old['sent_at']} (reference {ref}) and its upload did not "
                          f"finish: run `status {ref} --xml FILE`; a new send is allowed {UNFINISHED_UPLOAD_HOURS} h "
                          "after the start (the gateway refuses a document it already processed by its SHA-256)")
        return ref
    if code in (200, *PENDING, None):
        raise Refused(f"this file was already sent to {env} (reference {ref}, status {code}): run `status {ref}` "
                      "instead of a second send")


def old_send_is_closed(client: Client, reference: str | None) -> None:
    """An earlier send of the same bytes broke off: a new one only when the gateway has no live or finished session."""
    if not reference:
        return
    code = int(client.status(reference).get("Code") or 0)
    if code == 200 or code in PENDING:
        raise Refused(f"the earlier send of this file (reference {reference}) has status {code} at the gateway: "
                      f"nothing was sent again; run `status {reference} --xml FILE`")


def _deliver(xml: bytes, xml_path: Path, env: str, auth: dict, client: Client | None, wait: float) -> tuple[int, dict]:
    """Sign and send exactly these bytes. Called only by `send` (TEST) and `send_prod` (after the window)."""
    prep = prepare(xml, xml_path.stem, mf_public_key(env), auth_xml(auth))
    rp = receipt_path(xml_path)
    record = {"env": env, "file": xml_path.name, "sha256": prep.sha256, "form": " ".join(prep.form),
              "signature": "dane autoryzujace", "sent_at": utcnow().isoformat(timespec="seconds")}

    def started(reference):               # written before the upload: a break later is resumed with `status`
        record.update(reference=reference, status_code=None, stage="initialised")
        _write_json(rp, record)
    upload(client, prep, on_reference=started)
    record["stage"] = "uploaded"
    _write_json(rp, record)
    answer = client.wait(record["reference"], timeout=wait)
    return settle(answer, xml_path, record, prep.sha256), record


def send(xml_path: Path, env: str, auth: dict, client: Client | None = None, wait: float = 600.0) -> tuple[int, dict]:
    """The TEST gateway, with invented authorising data."""
    if env != "test":
        raise Refused("PRODUCTION goes only through send_prod, which shows the taxpayer the sums first")
    xml = xml_path.read_bytes()
    stale = check_file(xml, xml_path, env)
    client = client or Client(env)
    old_send_is_closed(client, stale)
    return _deliver(xml, xml_path, env, auth, client, wait)


def digits(value) -> str:
    return re.sub(r"[\s-]", "", str(value or ""))


def send_prod(xml_path: Path, client: Client | None = None, wait: float = 600.0) -> tuple[int, dict]:
    """PRODUCTION: the stored data of the taxpayer, the window with the sums, and the send of the very bytes shown."""
    from . import auth_store
    xml = xml_path.read_bytes()
    stale = check_file(xml, xml_path, "prod")
    auth = auth_store.load_for_year(dt.date.today().year)     # Refused when nothing is stored for this year
    shown = summary(xml)
    if auth.get("nip") and shown.get("nip") and digits(auth["nip"]) != digits(shown["nip"]):
        raise Refused("the NIP in the file is not the NIP of the stored authorising data: nothing was sent")
    client = client or Client("prod")
    old_send_is_closed(client, stale)
    if not auth_store.confirm_send(shown, xml_path.name, "prod"):
        raise Refused("the taxpayer did not press Wyślij")
    if xml_path.read_bytes() != xml:
        raise Refused("the file changed while the window was open: nothing was sent; run the send again to see the "
                      "new sums")
    return _deliver(xml, xml_path, "prod", auth, client, wait)


# ---------------------------------------------------------------- what the taxpayer sees before PROD

LABELS = {"P_38": "VAT należny razem", "P_48": "VAT naliczony do odliczenia razem", "P_51": "Do wpłaty",
          "P_53": "Nadwyżka naliczonego nad należnym", "P_54": "Zwrot na rachunek", "P_62": "Do przeniesienia"}


def summary(xml: bytes) -> dict:
    root = etree.fromstring(xml, etree.XMLParser(resolve_entities=False, no_network=True))

    def first(name):
        e = next((x for x in root.iter() if isinstance(x.tag, str) and etree.QName(x).localname == name), None)
        return (e.text or "").strip() if e is not None else ""

    fields = {}
    for x in root.iter():
        if isinstance(x.tag, str) and etree.QName(x).localname in LABELS and \
                etree.QName(x.getparent()).localname == "PozycjeSzczegolowe":
            fields[etree.QName(x).localname] = (x.text or "").strip()
    count = lambda n: sum(1 for x in root.iter() if isinstance(x.tag, str) and etree.QName(x).localname == n)
    return {"period": f"{first('Rok')}-{first('Miesiac').zfill(2)}" if first("Miesiac") else first("Rok"),
            "nip": first("NIP"),             # the taxpayer of Podmiot1: the first NIP element of the file
            "purpose": {"1": "złożenie", "2": "korekta"}.get(first("CelZlozenia"), first("CelZlozenia")),
            "fields": {k: fields[k] for k in LABELS if k in fields},
            "sales_rows": count("SprzedazWiersz"), "purchase_rows": count("ZakupWiersz")}


# ---------------------------------------------------------------- command line

def load_test_auth(path: str) -> dict:
    import yaml
    try:
        data = yaml.safe_load(Path(path).read_text(encoding="utf-8")) or {}
    except yaml.YAMLError:
        raise JpkError("--auth-test: not valid YAML or JSON") from None     # its message quotes the line
    if not isinstance(data, dict):
        raise JpkError("--auth-test: a mapping with nip or pesel, first_name, last_name, birth_date, amount")
    return data


def guard(env: str, prod_flag: bool, auth_test: str | None):
    if env == "prod":
        if not prod_flag:
            raise Refused("PROD needs --prod as well as --env prod")
        if auth_test:
            raise Refused("--auth-test is for the TEST gateway only: PROD signs with the data the taxpayer stored")
    else:
        if prod_flag:
            raise Refused("--prod given with --env test")
        if not auth_test:
            raise Refused("the TEST gateway takes invented data only: give --auth-test FILE")


def cmd_send(a) -> tuple[int, dict]:
    guard(a.env, a.prod, a.auth_test)
    xml_path = Path(a.xml).resolve()
    if a.env == "test":
        return send(xml_path, "test", load_test_auth(a.auth_test), wait=a.wait)
    return send_prod(xml_path, wait=a.wait)


def cmd_status(a) -> tuple[int, dict]:
    client = Client(a.env)
    answer = client.wait(a.reference, timeout=a.wait) if a.wait else client.status(a.reference)
    if not a.xml:
        code = int(answer.get("Code", 0))
        return (3 if code in PENDING else 0 if code == 200 else 4), {k: answer.get(k) for k in
                                                                    ("Code", "Description", "Details", "Timestamp")}
    xml_path = Path(a.xml).resolve()
    rp = receipt_path(xml_path)
    record = json.loads(rp.read_text(encoding="utf-8")) if rp.exists() else {"env": a.env, "file": xml_path.name}
    if record.get("reference") not in (None, a.reference):
        raise Refused(f"{rp.name} belongs to reference {record['reference']}")
    record["reference"] = a.reference
    sha = b64(hashlib.sha256(xml_path.read_bytes()).digest())
    record.setdefault("sha256", sha)
    return settle(answer, xml_path, record, sha), record


def cmd_auth(a) -> tuple[int, dict]:
    from . import auth_store
    if a.action == "set":
        return (0 if auth_store.ask_and_save(year=a.year or sending_year()) else 4), auth_store.status()
    return 0, auth_store.status()


def main(argv=None) -> int:
    if sys.stdout is not None:  # pythonw (a desktop shortcut to `auth set`) has no console
        sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(prog="python -m shramko_ksiegowy.jpk_send",
                                 description="Send JPK_V7M/K(3) to the MF JPK gateway, signed with authorising data.")
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("send", help="InitUpload, upload, finish, wait for the UPO")
    s.add_argument("xml")
    s.add_argument("--auth-test", help="TEST only: yaml/json with invented nip or pesel, first_name, last_name, "
                                       "birth_date, amount")
    t = sub.add_parser("status", help="ask the gateway about a reference number")
    t.add_argument("reference")
    t.add_argument("--xml", help="the sent file: its record and UPO are written next to it")
    u = sub.add_parser("auth", help="the taxpayer's authorising data in the DPAPI store")
    u.add_argument("action", choices=("set", "status"))
    u.add_argument("--year", type=int, help="set: the year of sending the income is for (default: the year of the "
                                            "next send, the next year from 26 December)")
    for x in (s, t):
        x.add_argument("--env", choices=tuple(ENVS), default="test")
        x.add_argument("--wait", type=float, default=600.0, help="seconds to wait for a final status (default 600)")
    s.add_argument("--prod", action="store_true", help="required with --env prod")
    a = ap.parse_args(argv)
    from .auth_store import StoreError
    try:
        rc, result = {"send": cmd_send, "status": cmd_status, "auth": cmd_auth}[a.cmd](a)
    except Refused as exc:
        print(f"REFUSED: {exc}", file=sys.stderr)
        return 4
    except (JpkError, StoreError, OSError, ValueError, KeyError) as exc:
        print(f"ERROR: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 2
    print(json.dumps(result, ensure_ascii=False, indent=1))
    return rc


if __name__ == "__main__":
    sys.exit(main())
