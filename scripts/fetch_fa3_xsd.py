"""Download the official FA(3) XSD of the Ministry of Finance into a private folder and check pinned SHA-256.

The MF files are not kept in this repository; `ksef.xsd_dir` in the private config (or SHRAMKO_FA3_XSD_DIR)
points at the folder this script fills:

  <out>/schemat_FA3_v1-0E.xsd
  <out>/bazowe/StrukturyDanych_v10-0E.xsd, ElementarneTypyDanych_v10-0E.xsd, KodyKrajow_v10-0E.xsd

  python scripts/fetch_fa3_xsd.py --out <folder outside the repository>

A file whose hash differs from the pinned one is not written: the schema changed, and the builder and its tests
must be checked against the new one before the pins move. Exit code 0 ok, 1 a hash differs, 2 a download failed.
"""
import argparse
import hashlib
import sys
import urllib.request
from pathlib import Path

BASE = "https://crd.gov.pl/xml/schematy/dziedzinowe/mf/2022/01/05/eD/DefinicjeTypy/"
FILES = (
    ("schemat_FA3_v1-0E.xsd", "https://crd.gov.pl/wzor/2025/06/25/13775/schemat.xsd",
     "b646b6b525f51adf1bb2545f111fc8ca6e7aa6dd2f98948f1667d3695c06d958"),
    ("bazowe/StrukturyDanych_v10-0E.xsd", BASE + "StrukturyDanych_v10-0E.xsd",
     "1137ce6e3c11c2b9ef3f05e4e72d6dcd6b4fa94908ea558f2ba15de0259bb2aa"),
    ("bazowe/ElementarneTypyDanych_v10-0E.xsd", BASE + "ElementarneTypyDanych_v10-0E.xsd",
     "8a531cb181d3e298d11b28766655ae91fee2d7851440095932ffc82137ed2be1"),
    ("bazowe/KodyKrajow_v10-0E.xsd", BASE + "KodyKrajow_v10-0E.xsd",
     "1d41a1b3184188f2d20a51d3afde26204dda182ec5dacf018204dcc9870dc644"),
)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--out", type=Path, required=True)
    a = ap.parse_args(argv)
    repo = Path(__file__).resolve().parent.parent
    if a.out.resolve() == repo or repo in a.out.resolve().parents:
        sys.exit("refusing to write the MF files inside the repository")
    rc = 0
    for name, url, pinned in FILES:
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "shramko-ksiegowy"})
            with urllib.request.urlopen(req, timeout=60) as resp:
                body = resp.read()
        except OSError as exc:
            print(f"FAILED {name}: {exc}")
            return 2
        got = hashlib.sha256(body).hexdigest()
        if got != pinned:
            print(f"HASH DIFFERS {name}: got {got}, pinned {pinned}; not written")
            rc = 1
            continue
        target = a.out / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(body)
        print(f"ok {name}")
    return rc


if __name__ == "__main__":
    sys.exit(main())
