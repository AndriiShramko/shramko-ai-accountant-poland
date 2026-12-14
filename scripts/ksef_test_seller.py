"""A synthetic seller for the KSeF TEST environment, so `ksef_send` can be run end to end without the owner.

  python scripts/ksef_test_seller.py --dir <folder outside every git worktree> --xsd-dir <FA(3) XSD folder>
         [--days 20]

Writes into --dir:
  test-seller.crt / test-seller.key   a self-signed certificate (serialNumber TINPL-<random NIP>, which TEST
                                      accepts) valid for --days days, and its key under a generated password
  secrets-test.md                     the "KSeF key password" row, the same shape as the owner's secrets note
  config.yaml                         ksef.test_* keys, ksef.xsd_dir and a private ledger_home inside --dir
  invoice-eu.yaml, invoice-non-eu.yaml, invoice-pl.yaml   invoice specs with invented parties
Then, with SHRAMKO_KSIEGOWY_CONFIG=<dir>/config.yaml:
  python -m shramko_ksiegowy.fa3 build <dir>/invoice-non-eu.yaml --out <dir>/out/inv.xml
  python -m shramko_ksiegowy.ksef_send send <dir>/out/inv.xml
  python -m shramko_ksiegowy.ksef_send cert renew          (due: the certificate ends within 30 days)
Nothing here is real: the NIP is random with a valid checksum, every name and address is invented.
"""
import argparse
import datetime as dt
import random
import secrets
import sys
from pathlib import Path

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.x509.oid import NameOID


def random_nip() -> str:
    weights = (6, 5, 7, 2, 3, 4, 5, 6, 7)
    while True:
        d = [random.randint(1, 9)] + [random.randint(0, 9) for _ in range(8)]
        if d[1] == 0 and d[2] == 0:            # KSeF context NIP: ^[1-9]((\d[1-9])|([1-9]\d))\d{7}$
            continue
        c = sum(a * b for a, b in zip(d, weights)) % 11
        if c != 10:
            return "".join(map(str, d + [c]))


def self_signed(nip: str, days: int):
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    name = x509.Name([x509.NameAttribute(NameOID.GIVEN_NAME, "Jan"), x509.NameAttribute(NameOID.SURNAME, "Testowy"),
                      x509.NameAttribute(NameOID.SERIAL_NUMBER, f"TINPL-{nip}"),
                      x509.NameAttribute(NameOID.COMMON_NAME, "Jan Testowy (synthetic)"),
                      x509.NameAttribute(NameOID.COUNTRY_NAME, "PL")])
    now = dt.datetime.now(dt.timezone.utc)
    cert = (x509.CertificateBuilder().subject_name(name).issuer_name(name).public_key(key.public_key())
            .serial_number(x509.random_serial_number()).not_valid_before(now - dt.timedelta(hours=1))
            .not_valid_after(now + dt.timedelta(days=days))
            .add_extension(x509.KeyUsage(True, False, False, False, False, False, False, False, False), critical=True)
            .sign(key, hashes.SHA256()))
    return key, cert


def spec(nip: str, buyer: str, lines: str, currency: str) -> str:
    today = dt.date.today().isoformat()
    return (f"number: TEST/{secrets.randbelow(10**6):06d}\nissue_date: {today}\nsale_date: {today}\n"
            f"currency: {currency}\nseller:\n  nip: '{nip}'\n  name: Jan Testowy Usługi Wideo (dane fikcyjne)\n"
            "  address: {line1: ul. Przykładowa 1, line2: 00-001 Warszawa, country: PL}\n"
            f"buyer:\n{buyer}lines:\n{lines}")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--dir", type=Path, required=True)
    ap.add_argument("--xsd-dir", type=Path, required=True)
    ap.add_argument("--days", type=int, default=20)
    a = ap.parse_args(argv)
    out = a.dir.resolve()
    for p in (out, *out.parents):
        if (p / ".git").exists():
            sys.exit(f"refusing: {out} is inside a git worktree ({p})")
    out.mkdir(parents=True, exist_ok=True)
    if (out / "test-seller.key").exists():
        sys.exit(f"refusing: {out / 'test-seller.key'} exists; use a new folder")
    nip = random_nip()
    key, cert = self_signed(nip, a.days)
    pw = secrets.token_urlsafe(18) + "Aa1!"
    (out / "test-seller.key").write_bytes(key.private_bytes(
        serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
        serialization.BestAvailableEncryption(pw.encode())))
    (out / "test-seller.crt").write_bytes(cert.public_bytes(serialization.Encoding.PEM))
    (out / "secrets-test.md").write_text(f"| KSeF key password | `{pw}` | synthetic TEST seller |\n", encoding="utf-8")
    home = out / "ledger"
    home.mkdir(exist_ok=True)
    (out / "config.yaml").write_text(
        f"ledger_home: '{home.as_posix()}'\nksef:\n  xsd_dir: '{a.xsd_dir.resolve().as_posix()}'\n"
        f"  test_cert: '{(out / 'test-seller.crt').as_posix()}'\n  test_key: '{(out / 'test-seller.key').as_posix()}'\n"
        f"  test_nip: '{nip}'\n  test_secrets_note: '{(out / 'secrets-test.md').as_posix()}'\n", encoding="utf-8")
    line = "  - {description: Montaż wideo 360 (test), unit: szt., quantity: 2, unit_price: 16.14%s}\n"
    (out / "invoice-eu.yaml").write_text(spec(nip, "  kind: eu\n  vat_id: FR12345678901\n  name: Exemple Studio SAS "
                                              "(fictif)\n  address: {line1: 10 Rue Exemple, line2: 75001 Paris, "
                                              "country: FR}\n", line % "", "USD"), encoding="utf-8")
    (out / "invoice-non-eu.yaml").write_text(spec(nip, "  kind: non_eu\n  country: US\n  reverse_charge: false\n"
                                                  "  name: Example Media LLC (fictitious)\n  address: {line1: 1 Example "
                                                  "Ave, line2: Springfield, country: US}\n", line % "", "USD"),
                                             encoding="utf-8")
    (out / "invoice-pl.yaml").write_text(spec(nip, f"  kind: pl\n  nip: '{random_nip()}'\n  name: Kupiec Testowy "
                                              "Sp. z o.o. (fikcyjna)\n  address: {line1: ul. Testowa 2, line2: 30-001 "
                                              "Kraków}\n", line % ", rate: 23", "PLN"), encoding="utf-8")
    print(f"synthetic TEST seller NIP {nip}, certificate valid until {cert.not_valid_after_utc:%Y-%m-%d}")
    print(f"config: {out / 'config.yaml'} (set SHRAMKO_KSIEGOWY_CONFIG to it)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
