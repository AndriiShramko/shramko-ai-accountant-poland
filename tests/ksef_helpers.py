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
