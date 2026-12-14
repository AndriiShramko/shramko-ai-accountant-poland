"""Counterparty status at the time of the transaction, with the evidence kept in the books.

A format check (vat.check_eu_vat_id) says an ID is well formed, not that it is live. This module asks
the registers and keeps their answers:

  * VIES (European Commission REST API) for the EU VAT ID of every line that feeds VAT-UE: valid, name,
    address and the consultation number (`requestIdentifier`), the evidence of law rule
    vat.customer_status.vies (282/2011 art. 18 ust. 1 lit. a). VIES issues a consultation number only
    when the request names the requester: the taxpayer's own VAT ID (`--requester`, else `own_vat_id` in
    the private config, else `own_nip` of the KSeF pull manifest the engine already reads).
  * The white list (wykaz podatników VAT, MF) for the seller of every Polish purchase whose input VAT is
    deducted (vat.deductible): statusVat on the invoice's issue date must be `Czynny` (policy rule
    vat.supplier_status.white_list).
  * The bank-account check of the same API for a payment over the pit.art22p.cash_limit to a Polish
    counterparty, on the payment date, for invoices within pit.art22p.white_list_until_2026.

  python -m shramko_ksiegowy.counterparty_check vies IE9692928F [--requester PL..] [--home H]
  python -m shramko_ksiegowy.counterparty_check whitelist <NIP> --date YYYY-MM-DD [--account NRB] [--test-host]
  python -m shramko_ksiegowy.counterparty_check period YYYY-MM [--home H | --register FILE] [--dry-run]

`period` asks only what the register needs and the evidence file does not answer yet, and merges the
answers into <period dir>/checks/counterparty-checks-<period>.json. The file keeps the shape of the first
hand-made one (14.12.2026) and adds fields:

  checked_on, checked_by                   the last run
  vies.results[]           vat_id, valid, name, address, request_date, request_identifier, checked_on
  white_list.results[]     nip, date (the day the status is asked for), status_vat (Czynny | Zwolniony |
                           null: no subject), name, request_id, checked_on
  bank_accounts.results[]  nip, account, date, account_assigned (true | false), request_id, checked_on
  notes[]
Records are appended, never replaced: a later check does not erase the evidence of an earlier one.
A VIES record without request_date or checked_on dates from the file's checked_on.

Register fields read: number, vat_treatment, counterparty_vat_id (or tax_id), counterparty_country,
issue_date, sale_date, currency, net, vat, gross, pit; for the account check payment_date and
payment_account (NRB); vat_status_override: {reason: ...} (or the reason as text) accepts a deducted
purchase without a `Czynny` white-list record.

`evaluate` is the gate: `presubmit check` blocks (exit 4) on its problems and a final close refuses them.
Exit codes of `period`: 0 the evidence is complete; 3 warnings only; 4 something missing or invalid;
2 a service or the books could not be read.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import urllib.error
import urllib.request
from datetime import date
from decimal import Decimal
from pathlib import Path

from . import rules, vat
from .jpk_v7m import nip_checksum_ok
from .money import d

VIES_URL = "https://ec.europa.eu/taxation_customs/vies/rest-api/check-vat-number"
WL_HOST = "https://wykazpodatnikowvat.mf.gov.pl/api"          # wl-api.mf.gov.pl stopped resolving after 01.12.2026
WL_TEST_HOST = "https://wykazpodatnikowvat-test.mf.gov.pl/api"
WL_BATCH = 30                                                  # subjects per search query (100 queries a day)
PAYMENT_RULE = "pit.art22p.white_list_until_2026"
PAYMENT_LIMIT = Decimal(str(rules.rule("pit.art22p.cash_limit")["value"]))
PREFIX = "counterparty: "


class CheckError(Exception):
    """A service gave no answer. Nothing is recorded: an outage is not an invalid number."""


def http_json(method: str, url: str, body: dict | None = None, timeout: int = 30) -> dict:
    """The only network call of this module (tests replace it)."""
    data = None if body is None else json.dumps(body).encode("utf-8")
    headers = {"Accept": "application/json", "User-Agent": "shramko-ksiegowy"}
    if data is not None:
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=data, method=method, headers=headers)
    where = url.split("?")[0]
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        raise CheckError(f"{where}: HTTP {e.code} {e.read().decode('utf-8', 'replace')[:300]}") from e
    except (urllib.error.URLError, TimeoutError, ValueError) as e:
        raise CheckError(f"{where}: {e}") from e


# ---------------------------------------------------------------- identifiers

def eu_vat_id(raw) -> str:
    vid = re.sub(r"[\s.\-]", "", str(raw or "")).upper()
    return "EL" + vid[2:] if vid.startswith("GR") else vid


def nip_of(raw) -> str | None:
    s = re.sub(r"[\s.\-]", "", str(raw or "")).upper()
    s = s[2:] if s.startswith("PL") else s
    return s if re.fullmatch(r"\d{10}", s) and nip_checksum_ok(s) else None


def nrb_of(raw) -> str | None:
    s = re.sub(r"[\s\-]", "", str(raw or "")).upper()
    s = s[2:] if s.startswith("PL") else s
    return s if re.fullmatch(r"\d{26}", s) else None


def _today(today=None) -> str:
    return (today or date.today()).isoformat()


# ---------------------------------------------------------------- the three queries

def vies(vat_id, requester=None, today=None) -> dict:
    """One VIES consultation. Raises CheckError when the Member State gives no answer."""
    vid = eu_vat_id(vat_id)
    if not vat.EU_VAT_ID.match(vid):
        raise ValueError(f"not an EU VAT ID: {vat_id!r}")
    body = {"countryCode": vid[:2], "vatNumber": vid[2:]}
    if requester:
        own = eu_vat_id(requester)
        own = "PL" + own if re.fullmatch(r"\d{10}", own) else own
        body.update(requesterMemberStateCode=own[:2], requesterNumber=own[2:])
    r = http_json("POST", VIES_URL, body)
    errors = [w.get("error") for w in r.get("errorWrappers") or [] if isinstance(w, dict)]
    user_error = r.get("userError")
    if errors or (user_error and user_error not in ("VALID", "INVALID")) or "valid" not in r:
        why = ", ".join(str(x) for x in errors + [user_error] if x) or "no `valid` in the answer"
        raise CheckError(f"VIES {vid}: no answer ({why}); nothing recorded")
    return {"vat_id": vid, "valid": r["valid"] is True, "name": r.get("name"), "address": r.get("address"),
            "request_date": str(r.get("requestDate") or "")[:10] or None,
            "request_identifier": r.get("requestIdentifier") or None, "checked_on": _today(today)}


def _wl_result(r) -> dict:
    if not isinstance(r, dict) or not isinstance(r.get("result"), dict):
        r = r if isinstance(r, dict) else {}
        raise CheckError(f"white list: no result ({r.get('code')} {r.get('message')})")
    return r["result"]


def whitelist(nips, on: str, host: str = WL_HOST, today=None) -> list[dict]:
    """White-list status of NIPs on one day: one `search/nips` query per 30 NIPs, `search/nip` for one."""
    nips = list(dict.fromkeys(nips))
    out = []
    for i in range(0, len(nips), WL_BATCH):
        chunk = nips[i:i + WL_BATCH]
        if len(chunk) == 1:
            res = _wl_result(http_json("GET", f"{host}/search/nip/{chunk[0]}?date={on}"))
            subjects = {chunk[0]: res.get("subject")}
        else:
            res = _wl_result(http_json("GET", f"{host}/search/nips/{','.join(chunk)}?date={on}"))
            subjects = {}
            for entry in res.get("entries") or []:               # EntryListResponse: one entry per NIP asked
                found = [s for s in entry.get("subjects") or [] if s]
                subjects[entry.get("identifier")] = found[0] if found else None
            for s in res.get("subjects") or []:                   # EntityListResponse
                if s:
                    subjects.setdefault(s.get("nip"), s)
        for n in chunk:
            s = subjects.get(n) or {}
            out.append({"nip": n, "date": on, "status_vat": s.get("statusVat"), "name": s.get("name"),
                        "request_id": res.get("requestId"), "checked_on": _today(today)})
    return out


def account_check(nip: str, account: str, on: str, host: str = WL_HOST, today=None) -> dict:
    """Is this account assigned to the NIP on the white list on that day?"""
    res = _wl_result(http_json("GET", f"{host}/check/nip/{nip}/bank-account/{account}?date={on}"))
    assigned = res.get("accountAssigned")
    if assigned not in ("TAK", "NIE"):
        raise CheckError(f"white list: account check of {nip} gave {assigned!r}")
    return {"nip": nip, "account": account, "date": on, "account_assigned": assigned == "TAK",
            "request_id": res.get("requestId"), "checked_on": _today(today)}


# ---------------------------------------------------------------- the gate

def _records(checks: dict, part: str) -> list[dict]:
    return [r for r in ((checks or {}).get(part) or {}).get("results") or [] if isinstance(r, dict)]


def _vies_day(rec: dict, checks: dict) -> str:
    return str(rec.get("request_date") or rec.get("checked_on") or (checks or {}).get("checked_on") or "")[:10]


def tx_date(e: dict) -> str:
    return str(e.get("sale_date") or e.get("issue_date") or "")[:10]


def override_reason(e: dict):
    """None: no override; "": an override without a reason; else the reason."""
    o = e.get("vat_status_override")
    if o is None or o is False:
        return None
    if isinstance(o, dict):
        return str(o.get("reason") or "").strip()
    return o.strip() if isinstance(o, str) else ""


def needs_white_list(e: dict) -> bool:
    """A domestic purchase treatment whose input VAT is deducted (reverse-charge purchases have foreign sellers)."""
    return e.get("vat_treatment") in vat.FIELDS["purchases"] and vat.deductible(e)


def _polish(e: dict) -> bool:
    country = str(e.get("counterparty_country") or "").upper()
    return country == "PL" or (not country and nip_of(e.get("counterparty_vat_id") or e.get("tax_id")) is not None)


def _gross_pln(e: dict):
    if str(e.get("currency") or "PLN").upper() != "PLN":
        return None
    return d(e["gross"]) if e.get("gross") not in (None, "") else d(e.get("net") or "0") + d(e.get("vat") or "0")


def payment_due(e: dict):
    """The gross PLN amount when the line is a cost over the cash limit to a Polish counterparty on an invoice
    the white-list condition still covers (pit.art22p.white_list_until_2026), else None."""
    if e.get("pit") not in ("cost", "cost_gross") or not _polish(e):
        return None
    last = rules.rule(PAYMENT_RULE)["effective_to"]
    if str(e.get("issue_date") or "")[:10] > str(last):
        return None
    amount = _gross_pln(e)
    return amount if amount is not None and amount > PAYMENT_LIMIT else None


def _vies_verdict(num, vid, on, recs, checks, problems, warnings):
    dated = sorted(((_vies_day(r, checks), r) for r in recs), key=lambda x: x[0])
    if not dated:
        problems.append(f"{PREFIX}{num}: no VIES record for {vid or 'a missing VAT ID'} (VAT-UE line); "
                        "run `counterparty_check period`")
        return
    before = [x for x in dated if x[0] and x[0] <= on]
    if before:
        day, rec = before[-1]
        if rec.get("valid") is not True:
            problems.append(f"{PREFIX}{num}: {vid} was not valid in VIES on {day} "
                            f"({rec.get('request_identifier') or 'no consultation number'}), sale of {on}")
        elif not rec.get("request_identifier"):
            warnings.append(f"{PREFIX}{num}: VIES record of {vid} ({day}) has no consultation number; "
                            "check again with the requester's VAT ID")
        return
    valid = [x for x in dated if x[1].get("valid") is True]
    if not valid:
        day, rec = dated[-1]
        problems.append(f"{PREFIX}{num}: {vid} is not valid in VIES ({day}, "
                        f"{rec.get('request_identifier') or 'no consultation number'})")
        return
    day, rec = valid[0]
    warnings.append(f"{PREFIX}{num}: {vid} confirmed in VIES only on {day} "
                    f"({rec.get('request_identifier') or 'no consultation number'}), after the transaction of {on}: "
                    "check at the time of the sale next time")


def evaluate(register: list[dict], checks: dict) -> dict:
    """{problems, warnings, notes} of the register against the evidence file. Problems: a VAT-UE line without a
    VIES record valid at the time of the sale; a deducted Polish purchase without a white-list record on its
    issue date showing `Czynny` (unless `vat_status_override` names a reason)."""
    problems, warnings, notes = [], [], []
    vies_recs, wl, accounts = (_records(checks, p) for p in ("vies", "white_list", "bank_accounts"))
    for e in register:
        num = e.get("number")
        if e.get("vat_treatment") in vat.VAT_UE_TREATMENTS:
            vid = eu_vat_id(e.get("counterparty_vat_id"))
            _vies_verdict(num, vid, tx_date(e), [r for r in vies_recs if eu_vat_id(r.get("vat_id")) == vid],
                          checks, problems, warnings)
        if needs_white_list(e):
            reason, nip = override_reason(e), nip_of(e.get("counterparty_vat_id") or e.get("tax_id"))
            on = str(e.get("issue_date") or "")[:10]
            if reason:
                notes.append(f"{PREFIX}{num}: white-list check waived, vat_status_override: {reason}")
            elif reason is not None:
                problems.append(f"{PREFIX}{num}: vat_status_override needs a reason")
            elif not nip:
                problems.append(f"{PREFIX}{num}: input VAT is deducted, but the line has no valid Polish NIP of the "
                                "seller (counterparty_vat_id) for the white-list check")
            else:
                found = [r for r in wl if nip_of(r.get("nip")) == nip and str(r.get("date") or "")[:10] == on]
                if not found:
                    problems.append(f"{PREFIX}{num}: no white-list record of seller {nip} on the issue date {on}; "
                                    "run `counterparty_check period`")
                elif found[-1].get("status_vat") != "Czynny":
                    problems.append(f"{PREFIX}{num}: seller {nip} was {found[-1].get('status_vat') or 'not on the list'} "
                                    f"on {on}, not Czynny ({found[-1].get('request_id')}); the deduction is at risk; "
                                    "fix the line or set vat_status_override with a reason")
        amount = payment_due(e)
        if amount is not None:
            nip, account, paid = (nip_of(e.get("counterparty_vat_id") or e.get("tax_id")),
                                  nrb_of(e.get("payment_account")), str(e.get("payment_date") or "")[:10])
            if not (nip and account and paid):
                notes.append(f"{PREFIX}{num}: {amount} zł to a Polish counterparty and the register carries no "
                             f"payment_date, payment_account and seller NIP: check the account on the white list "
                             f"on the payment date ({PAYMENT_RULE})")
                continue
            found = [r for r in accounts if nip_of(r.get("nip")) == nip and nrb_of(r.get("account")) == account
                     and str(r.get("date") or "")[:10] == paid]
            if not found:
                warnings.append(f"{PREFIX}{num}: payment of {amount} zł on {paid}: no account check on record "
                                f"({PAYMENT_RULE})")
            elif found[-1].get("account_assigned") is not True:
                warnings.append(f"{PREFIX}{num}: payment of {amount} zł on {paid} went to an account not on the "
                                f"white list of {nip} ({found[-1].get('request_id')}): PIT cost at risk ({PAYMENT_RULE})")
    return {"problems": problems, "warnings": warnings, "notes": notes}


# ---------------------------------------------------------------- the period run

def checks_path(folder: Path, period: str) -> Path:
    return Path(folder) / "checks" / f"counterparty-checks-{period}.json"


def load(path) -> dict:
    p = Path(path)
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else {}


def plan(register: list[dict], checks: dict, today=None) -> dict:
    """What `period` still has to ask: {vies: [vat_id], white_list: {date: [nip]}, accounts: [(nip, account, date)]}."""
    today = _today(today)
    vies_recs, wl, accounts = (_records(checks, p) for p in ("vies", "white_list", "bank_accounts"))
    want = {"vies": [], "white_list": {}, "accounts": []}
    for e in register:
        if e.get("vat_treatment") in vat.VAT_UE_TREATMENTS:
            vid, on = eu_vat_id(e.get("counterparty_vat_id")), tx_date(e)
            mine = [r for r in vies_recs if eu_vat_id(r.get("vat_id")) == vid]
            settled = any(r.get("valid") is True and _vies_day(r, checks) <= on for r in mine)
            asked_today = any(_vies_day(r, checks) == today for r in mine)
            if vat.EU_VAT_ID.match(vid) and not settled and not asked_today and vid not in want["vies"]:
                want["vies"].append(vid)
        if needs_white_list(e) and override_reason(e) is None:
            nip, on = nip_of(e.get("counterparty_vat_id") or e.get("tax_id")), str(e.get("issue_date") or "")[:10]
            if nip and on and not any(nip_of(r.get("nip")) == nip and str(r.get("date"))[:10] == on for r in wl):
                day = want["white_list"].setdefault(on, [])
                if nip not in day:
                    day.append(nip)
        if payment_due(e) is not None:
            nip, account = nip_of(e.get("counterparty_vat_id") or e.get("tax_id")), nrb_of(e.get("payment_account"))
            paid = str(e.get("payment_date") or "")[:10]
            key = (nip, account, paid)
            if all(key) and key not in want["accounts"] and not any(
                    (nip_of(r.get("nip")), nrb_of(r.get("account")), str(r.get("date"))[:10]) == key for r in accounts):
                want["accounts"].append(key)
    return want


def _merge(checks: dict, part: str, service: str, records: list[dict]):
    section = checks.setdefault(part, {})
    section.setdefault("service", service)
    section.setdefault("results", []).extend(records)


def run_period(register: list[dict], checks: dict, requester=None, host: str = WL_HOST, today=None) -> tuple[dict, list[str]]:
    """Ask what `plan` lists and merge the answers into a copy of `checks`; returns (checks, errors)."""
    out = json.loads(json.dumps(checks or {}))
    want, errors = plan(register, out, today), []
    if want["vies"]:
        got = []
        for vid in want["vies"]:
            try:
                got.append(vies(vid, requester, today))
            except CheckError as exc:
                errors.append(str(exc))
        _merge(out, "vies", VIES_URL, got)
        out["vies"].setdefault("requester", f"{requester[:2].upper()} (own VAT ID)" if requester else None)
    for on, nips in sorted(want["white_list"].items()):
        try:
            _merge(out, "white_list", f"{host}/search/nip/{{nip}}?date=", whitelist(nips, on, host, today))
        except CheckError as exc:
            errors.append(str(exc))
    for nip, account, paid in want["accounts"]:
        try:
            _merge(out, "bank_accounts", f"{host}/check/nip/{{nip}}/bank-account/{{account}}?date=",
                   [account_check(nip, account, paid, host, today)])
        except CheckError as exc:
            errors.append(str(exc))
    if any(want[k] for k in want):
        out.update(checked_on=_today(today), checked_by="counterparty_check period")
    return out, errors


def own_vat_id(home: Path | None, period: str | None = None) -> str | None:
    """The requester for VIES: `own_vat_id` of the private config, else `own_nip` of a KSeF pull manifest."""
    from . import ksef_pull
    from .ledger import load_config
    configured = load_config().get("own_vat_id")
    if configured:
        return str(configured)
    if home is None:
        return None
    candidates = []
    if period:
        candidates.append(ksef_pull.manifest_path(Path(home) / period[:4] / period[5:7], period))
    candidates += sorted(Path(home).glob("*/*/ksef-pull-*.json"), reverse=True)
    for p in candidates:
        if p.exists():
            nip = nip_of(json.loads(p.read_text(encoding="utf-8")).get("own_nip"))
            if nip:
                return "PL" + nip
    return None


def _code(result: dict) -> int:
    return 4 if result["problems"] else 3 if result["warnings"] else 0


def main(argv=None) -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(prog="python -m shramko_ksiegowy.counterparty_check",
                                 description="VIES and white-list checks of counterparties, kept as evidence.")
    sub = ap.add_subparsers(dest="cmd", required=True)
    v = sub.add_parser("vies", help="one VIES consultation")
    v.add_argument("vat_id")
    w = sub.add_parser("whitelist", help="white-list status of a NIP on a day")
    w.add_argument("nip")
    w.add_argument("--date", required=True)
    w.add_argument("--account", help="NRB: is this account on the white list of the NIP on that day?")
    p = sub.add_parser("period", help="check what the register of YYYY-MM needs and merge it into the evidence file")
    p.add_argument("period")
    p.add_argument("--register", type=Path, help="register JSON instead of the ledger (the file goes next to it)")
    p.add_argument("--dry-run", action="store_true", help="list the queries, ask nothing, write nothing")
    for s in (v, w, p):
        s.add_argument("--home", help="ledger home (default: SHRAMKO_LEDGER_HOME or the config)")
        s.add_argument("--test-host", action="store_true", help="white list: the MF test API")
    for s in (v, p):
        s.add_argument("--requester", help="own VAT ID for VIES (default: config own_vat_id, else the KSeF pull own_nip)")
    a = ap.parse_args(argv)
    host = WL_TEST_HOST if a.test_host else WL_HOST
    try:
        from .ledger import Ledger, LedgerError, ledger_home, normalize_entry, read_json
        home = ledger_home(a.home)
        if a.cmd == "vies":
            print(json.dumps(vies(a.vat_id, a.requester or own_vat_id(home)), ensure_ascii=False, indent=1))
            return 0
        if a.cmd == "whitelist":
            nip = nip_of(a.nip)
            if not nip:
                ap.error(f"not a Polish NIP: {a.nip}")
            out = {"status": whitelist([nip], a.date, host)[0]}
            if a.account:
                account = nrb_of(a.account)
                if not account:
                    ap.error("--account: 26 digits (NRB) expected")
                out["account"] = account_check(nip, account, a.date, host)
            print(json.dumps(out, ensure_ascii=False, indent=1))
            return 0
        if a.register:
            register = [normalize_entry(e) for e in read_json(a.register)]
            folder = a.register.parent
        else:
            with Ledger(home) as led:
                register = led.register(a.period)
            folder = home / a.period[:4] / a.period[5:7]
        path = checks_path(folder, a.period)
        checks = load(path)
        if a.dry_run:
            print(json.dumps({"file": str(path), "ask": plan(register, checks)}, ensure_ascii=False, indent=1))
            return 0
        requester = a.requester or own_vat_id(home, a.period)
        checks, errors = run_period(register, checks, requester, host)
        if checks:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(json.dumps(checks, ensure_ascii=False, indent=1), encoding="utf-8")
    except CheckError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2
    except (OSError, ValueError, KeyError, LedgerError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2
    result = evaluate(register, checks)
    if not requester:
        result["warnings"].append(f"{PREFIX}no requester VAT ID: VIES gives no consultation number (--requester)")
    for line in errors:
        print("ERROR,", line)
    for key, label in (("problems", "MISSING"), ("warnings", "CHECK"), ("notes", "NOTE")):
        for line in result[key]:
            print(f"{label}, {line}")
    print(f"file: {path}")
    return 2 if errors else _code(result)


if __name__ == "__main__":
    sys.exit(main())
