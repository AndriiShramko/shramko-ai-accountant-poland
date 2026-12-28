"""A KSeF pull for synthetic test periods, so that tests of other gates get past the KSeF gate.
The KSeF gate itself is tested in test_ksef_pull.py."""
import calendar
import json
from datetime import date, timedelta

from shramko_ksiegowy import ksef_pull


def pulled(home, period, invoices=(), subjects=ksef_pull.SUBJECTS):
    y, m = map(int, period.split("-"))
    last = date(y, m, calendar.monthrange(y, m)[1])
    folder = home / f"{y:04d}" / f"{m:02d}"
    folder.mkdir(parents=True, exist_ok=True)
    manifest = {"period": period, "pulled_on": (last + timedelta(days=3)).isoformat(), "own_nip": "1234563218",
                "saved_from": f"{y:04d}-{m:02d}-01", "saved_to": (last + timedelta(days=3)).isoformat(),
                "subjects_checked": list(subjects), "invoices": list(invoices)}
    ksef_pull.manifest_path(folder, period).write_text(json.dumps(manifest), encoding="utf-8")
    return manifest


def synthetic_nip(first9: str) -> str:
    """A NIP with a valid checksum built at run time, so no literal NIP sits in the repository."""
    total = sum(int(c) * w for c, w in zip(first9, (6, 5, 7, 2, 3, 4, 5, 6, 7))) % 11
    if total == 10:
        raise ValueError(f"{first9}: no check digit")
    return first9 + str(total)


def checked(home, period, register):
    """Counterparty evidence for a synthetic period: a valid VIES record dated the first day of the period for each
    VAT-UE line and a `Czynny` white-list record on the issue date for each deducted domestic purchase, so tests of
    other gates get past the counterparty gate. The gate itself is tested in test_counterparty_check.py."""
    from shramko_ksiegowy import counterparty_check as cc
    want = cc.plan(register, {})
    checks = {"checked_on": f"{period}-01",
              "vies": {"results": [{"vat_id": v, "valid": True, "request_date": f"{period}-01",
                                    "request_identifier": "WAPI-TEST"} for v in want["vies"]]},
              "white_list": {"results": [{"nip": n, "date": day, "status_vat": "Czynny", "request_id": "WL-TEST"}
                                         for day, nips in want["white_list"].items() for n in nips]}}
    y, m = period.split("-")
    path = cc.checks_path(home / y / m, period)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(checks), encoding="utf-8")
    return checks
