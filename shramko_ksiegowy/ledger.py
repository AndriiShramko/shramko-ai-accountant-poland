"""The ledger: the single source of truth for the books (SQLite, append-only).

Where it lives: `SHRAMKO_LEDGER_HOME` (env) or `ledger_home` in the private
config `~/.shramko_ksiegowy.yaml`, default `~/ShramkoLedger`; the database is
`<home>/ledger.sqlite`. The ledger refuses to live inside a git worktree, so the
books can never be committed by accident.

Rules enforced by the database itself (triggers), not by good intentions:
  * append-only: no UPDATE and no DELETE on any book table; a change of a
    document is a new revision with a reason, a payment is marked paid by a new
    row that supersedes the old one, an answer to a question supersedes it;
  * period lock: after `archive` nothing more can be written for that period
    (documents, revisions, states, decisions, closes, filings, status);
  * money is TEXT holding a Decimal, never a float.
One writer at a time (a lock file next to the database); readers open the file
read-only. Journal mode WAL.

Canonical export: one JSONL file per period with sorted keys and a SHA-256 chain
(every line carries the hash of the previous one) plus MANIFEST.json; importing
an export into an empty ledger gives back the same rows (`import(export(db)) == db`).

CLI (all private data stays in the ledger home):
  python -m shramko_ksiegowy.ledger import-register register.json --period 2026-09 [--state state.yaml]
  python -m shramko_ksiegowy.ledger close --period 2026-09 [--final]
  python -m shramko_ksiegowy.ledger export-jsonl --period 2026-09 --out DIR
  python -m shramko_ksiegowy.ledger status
  python -m shramko_ksiegowy.ledger revenue --year 2026
"""
import argparse
import contextlib
import hashlib
import json
import os
import re
import sqlite3
import sys
from datetime import date, datetime, timezone
from decimal import Decimal, InvalidOperation
from pathlib import Path

import yaml

from . import thresholds
from .money import ZERO, d, full_zloty
from .rulebook import close_rules, not_verified

DB_NAME = "ledger.sqlite"
SCHEMA_VERSION = "1"
EXPORT_FORMAT = "shramko-ledger-jsonl/1"
GENESIS = "0" * 64
STATUSES = ("collected", "classified", "closed", "filed", "archived")
FINAL_STATUSES = ("closed", "filed")          # the period has a final close; an archived one is locked anyway
PIT_MODES = ("revenue", "cost", "cost_gross", "exclude")
MONEY_FIELDS = ("net", "vat", "gross")
P62_NOTE = re.compile(r"\bP_62=(-?\d+(?:\.\d+)?)")
PERIOD_RE = re.compile(r"^\d{4}-(0[1-9]|1[0-2])$")
# Export order: parents before children, period status events last (so an
# archived period is locked only after its rows are back in place).
TABLES = ("counterparties", "documents", "revisions", "states", "decisions", "closes", "filings", "payments", "periods")
PERIOD_TABLES = ("documents", "states", "decisions", "closes", "filings", "periods")
KEYS = {t: "id" for t in TABLES} | {"documents": "doc_id"}

SCHEMA = """
CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS counterparties (
  id INTEGER PRIMARY KEY, key TEXT NOT NULL, data TEXT NOT NULL, reason TEXT NOT NULL, created_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS documents (
  doc_id TEXT PRIMARY KEY, period TEXT NOT NULL, created_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS revisions (
  id INTEGER PRIMARY KEY, doc_id TEXT NOT NULL REFERENCES documents(doc_id), rev INTEGER NOT NULL,
  data TEXT NOT NULL, sha256 TEXT NOT NULL, void INTEGER NOT NULL DEFAULT 0 CHECK (void IN (0, 1)),
  reason TEXT NOT NULL, created_at TEXT NOT NULL, UNIQUE (doc_id, rev));
CREATE TABLE IF NOT EXISTS states (
  id INTEGER PRIMARY KEY, period TEXT NOT NULL, data TEXT NOT NULL, reason TEXT NOT NULL, created_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS decisions (
  id INTEGER PRIMARY KEY, period TEXT, doc_id TEXT, topic TEXT NOT NULL, question TEXT NOT NULL, answer TEXT,
  status TEXT NOT NULL CHECK (status IN ('open', 'decided', 'dropped')), due_date TEXT,
  supersedes INTEGER REFERENCES decisions(id), created_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS closes (
  id INTEGER PRIMARY KEY, period TEXT NOT NULL, mode TEXT NOT NULL CHECK (mode IN ('draft', 'final')),
  register_sha256 TEXT NOT NULL, state_id INTEGER REFERENCES states(id), result TEXT NOT NULL, created_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS filings (
  id INTEGER PRIMARY KEY, period TEXT NOT NULL, form TEXT NOT NULL, submitted_on TEXT NOT NULL, upo TEXT NOT NULL,
  file_sha256 TEXT, note TEXT, created_at TEXT NOT NULL);
-- payments.amount has no declared type on purpose: without affinity a REAL or an
-- INTEGER is refused by the CHECK instead of being silently converted to text.
CREATE TABLE IF NOT EXISTS payments (
  id INTEGER PRIMARY KEY, period TEXT NOT NULL, kind TEXT NOT NULL, label TEXT NOT NULL,
  amount NOT NULL CHECK (typeof(amount) = 'text' AND amount GLOB '*[0-9]*' AND amount NOT GLOB '*[^0-9.-]*'),
  currency TEXT NOT NULL DEFAULT 'PLN', due_date TEXT, account TEXT, paid_on TEXT, note TEXT,
  supersedes INTEGER REFERENCES payments(id), created_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS periods (
  id INTEGER PRIMARY KEY, period TEXT NOT NULL, status TEXT NOT NULL
  CHECK (status IN ('collected', 'classified', 'closed', 'filed', 'archived')), note TEXT, created_at TEXT NOT NULL);
"""


def _triggers() -> str:
    out = []
    for t in TABLES:
        out.append(f"CREATE TRIGGER IF NOT EXISTS {t}_no_update BEFORE UPDATE ON {t} BEGIN "
                   f"SELECT RAISE(ABORT, 'ledger is append-only: {t} rows cannot be changed, add a new row with a reason'); END;")
        out.append(f"CREATE TRIGGER IF NOT EXISTS {t}_no_delete BEFORE DELETE ON {t} BEGIN "
                   f"SELECT RAISE(ABORT, 'ledger is append-only: {t} rows cannot be deleted'); END;")
    locked = "SELECT period FROM periods WHERE status = 'archived'"
    for t in PERIOD_TABLES:
        out.append(f"CREATE TRIGGER IF NOT EXISTS {t}_period_lock BEFORE INSERT ON {t} WHEN NEW.period IN ({locked}) "
                   f"BEGIN SELECT RAISE(ABORT, 'period is archived and locked'); END;")
    out.append("CREATE TRIGGER IF NOT EXISTS revisions_period_lock BEFORE INSERT ON revisions WHEN "
               f"(SELECT period FROM documents WHERE doc_id = NEW.doc_id) IN ({locked}) "
               "BEGIN SELECT RAISE(ABORT, 'period is archived and locked'); END;")
    return "\n".join(out)


class LedgerError(Exception):
    pass


class LedgerBusy(LedgerError):
    """Another process holds the writer lock."""


# ---------------------------------------------------------------- location

def config_path() -> Path:
    return Path(os.environ.get("SHRAMKO_KSIEGOWY_CONFIG", Path.home() / ".shramko_ksiegowy.yaml"))


def load_config() -> dict:
    p = config_path()
    if not p.exists():
        return {}
    return yaml.safe_load(p.read_text(encoding="utf-8")) or {}


def ledger_home(explicit=None) -> Path:
    home = explicit or os.environ.get("SHRAMKO_LEDGER_HOME") or load_config().get("ledger_home")
    return Path(home).expanduser() if home else Path.home() / "ShramkoLedger"


def git_worktree_of(path: Path):
    """The top of the git worktree that contains `path`, or None."""
    p = Path(path).resolve()
    for q in (p, *p.parents):
        if (q / ".git").exists():
            return q
    return None


def refuse_inside_git(path: Path, what: str = "the ledger"):
    top = git_worktree_of(path)
    if top is not None:
        raise LedgerError(f"refusing to keep {what} inside a git worktree ({top}); "
                          "set SHRAMKO_LEDGER_HOME to a private folder outside any repository")


# ---------------------------------------------------------------- helpers

def now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def canonical(obj) -> str:
    return json.dumps(obj, sort_keys=True, ensure_ascii=False, separators=(",", ":"))


def sha256(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _plain(obj):
    """Decimals (from parse_float=Decimal) become strings; floats are refused."""
    if isinstance(obj, float):
        raise TypeError("money must not be a float; read JSON with parse_float=Decimal")
    if isinstance(obj, Decimal):
        return str(obj)
    if isinstance(obj, dict):
        return {k: _plain(v) for k, v in obj.items()}
    if isinstance(obj, list):
        return [_plain(v) for v in obj]
    if isinstance(obj, (date, datetime)):
        return obj.isoformat()
    return obj


def read_json(path) -> object:
    return json.loads(Path(path).read_text(encoding="utf-8"), parse_float=Decimal)


def check_period(period: str) -> str:
    if not PERIOD_RE.match(period or ""):
        raise LedgerError(f"period must be YYYY-MM, got {period!r}")
    return period


def money_text(value) -> str:
    try:
        return str(d(value))
    except (InvalidOperation, TypeError) as e:
        raise LedgerError(f"not a money amount: {value!r}") from e


def doc_key(entry: dict) -> str:
    key = entry.get("id") or entry.get("number")
    if not key:
        raise LedgerError(f"document without id/number: {entry!r}"[:200])
    return str(key)


def normalize_entry(entry: dict) -> dict:
    e = _plain(entry)
    for f in MONEY_FIELDS:
        if e.get(f) is not None:
            e[f] = money_text(e[f])
    if "pit" in e and e["pit"] not in PIT_MODES:
        raise LedgerError(f"{doc_key(e)}: pit must be one of {PIT_MODES}, got {e['pit']!r}")
    return e


def is_classified(entry: dict) -> bool:
    """`pit` set and `vat_treatment` present (null = explicitly outside the VAT register)."""
    return entry.get("pit") in PIT_MODES and "vat_treatment" in entry


def counterparty_of(entry: dict):
    name = entry.get("counterparty_name") or entry.get("counterparty")
    vat_id = entry.get("counterparty_vat_id") or entry.get("tax_id")
    if not name and not vat_id:
        return None
    key = (vat_id or name).strip().upper().replace(" ", "")
    return key, {"name": name, "vat_id": vat_id, "country": entry.get("counterparty_country") or entry.get("country")}


# ---------------------------------------------------------------- the ledger

class Ledger:
    def __init__(self, home=None, *, write: bool = False):
        self.home = ledger_home(home)
        self.path = self.home / DB_NAME
        self.write = write
        self._lock_fd = None
        refuse_inside_git(self.home)
        if write:
            self.home.mkdir(parents=True, exist_ok=True)
            self._acquire_lock()
            self.conn = sqlite3.connect(self.path, isolation_level=None)
            self.conn.execute("PRAGMA journal_mode=WAL")
            self.conn.execute("PRAGMA busy_timeout=5000")
            self.conn.execute("PRAGMA foreign_keys=ON")
            self.conn.executescript(SCHEMA + _triggers())
            if self.conn.execute("SELECT value FROM meta WHERE key='schema_version'").fetchone() is None:
                self.conn.execute("INSERT INTO meta VALUES ('schema_version', ?)", (SCHEMA_VERSION,))
        else:
            if not self.path.exists():
                raise LedgerError(f"no ledger at {self.path} (run import-register first)")
            self.conn = sqlite3.connect(self.path.resolve().as_uri() + "?mode=ro", uri=True)
        self.conn.row_factory = sqlite3.Row

    # -- lifecycle
    def _acquire_lock(self):
        lock = self.home / (DB_NAME + ".writer.lock")
        fd = os.open(lock, os.O_RDWR | os.O_CREAT)
        try:
            if os.name == "nt":
                import msvcrt
                msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as e:
            os.close(fd)
            raise LedgerBusy(f"another writer holds {lock}; the ledger has one writer at a time") from e
        self._lock_fd = fd

    def close(self):
        self.conn.close()
        if self._lock_fd is not None:
            if os.name == "nt":
                import msvcrt
                os.lseek(self._lock_fd, 0, os.SEEK_SET)
                msvcrt.locking(self._lock_fd, msvcrt.LK_UNLCK, 1)
            os.close(self._lock_fd)
            self._lock_fd = None

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()

    @contextlib.contextmanager
    def tx(self):
        if not self.write:
            raise LedgerError("the ledger is open read-only")
        self.conn.execute("BEGIN IMMEDIATE")
        try:
            yield self.conn
        except BaseException:
            self.conn.execute("ROLLBACK")
            raise
        self.conn.execute("COMMIT")

    def _insert(self, table: str, row: dict):
        cols = ", ".join(row)
        marks = ", ".join("?" for _ in row)
        cur = self.conn.execute(f"INSERT INTO {table} ({cols}) VALUES ({marks})", tuple(row.values()))
        return cur.lastrowid

    # -- reading
    def rows(self, sql, args=()):
        return [dict(r) for r in self.conn.execute(sql, args).fetchall()]

    def periods(self) -> list[str]:
        found = set()
        for t in ("documents", "states", "periods", "payments", "closes", "filings"):
            found |= {r["period"] for r in self.rows(f"SELECT DISTINCT period FROM {t}")}
        return sorted(p for p in found if p)

    def documents(self, period: str, include_void: bool = False) -> list[dict]:
        """Current revision of every document of the period, in the order they entered the ledger."""
        out = []
        for r in self.rows(
                "SELECT d.doc_id, r.rev, r.data, r.void, r.reason, r.created_at FROM documents d "
                "JOIN revisions r ON r.doc_id = d.doc_id "
                "AND r.rev = (SELECT MAX(rev) FROM revisions WHERE doc_id = d.doc_id) "
                "WHERE d.period = ? ORDER BY (SELECT MIN(id) FROM revisions WHERE doc_id = d.doc_id)", (period,)):
            if r["void"] and not include_void:
                continue
            out.append({"doc_id": r["doc_id"], "rev": r["rev"], "void": bool(r["void"]), "reason": r["reason"],
                        "data": json.loads(r["data"])})
        return out

    def register(self, period: str) -> list[dict]:
        return [x["data"] for x in self.documents(period)]

    def register_sha256(self, period: str) -> str:
        return sha256(canonical(self.register(period)))

    def latest_state(self, period: str):
        r = self.rows("SELECT * FROM states WHERE period = ? ORDER BY id DESC LIMIT 1", (period,))
        return (r[0]["id"], json.loads(r[0]["data"])) if r else (None, None)

    def status(self, period: str):
        r = self.rows("SELECT status FROM periods WHERE period = ? ORDER BY id DESC LIMIT 1", (period,))
        return r[0]["status"] if r else None

    def status_history(self, period: str) -> list[dict]:
        return self.rows("SELECT status, note, created_at FROM periods WHERE period = ? ORDER BY id", (period,))

    def latest_close(self, period: str):
        r = self.rows("SELECT * FROM closes WHERE period = ? ORDER BY id DESC LIMIT 1", (period,))
        if not r:
            return None
        r[0]["result"] = json.loads(r[0]["result"])
        return r[0]

    def filings(self, period: str) -> list[dict]:
        return self.rows("SELECT * FROM filings WHERE period = ? ORDER BY id", (period,))

    def open_decisions(self, period=None) -> list[dict]:
        sql = ("SELECT * FROM decisions d WHERE status = 'open' "
               "AND NOT EXISTS (SELECT 1 FROM decisions s WHERE s.supersedes = d.id)")
        args = ()
        if period:
            sql += " AND period = ?"
            args = (period,)
        return self.rows(sql + " ORDER BY COALESCE(due_date, '9999'), id", args)

    def questions(self, period: str) -> list[dict]:
        """Every question of the period once, as it stands now: still open, or with its last answer, also when the first
        row was answered twice."""
        first, latest = {}, {}
        for q in self.rows("SELECT * FROM decisions WHERE period = ? ORDER BY id", (period,)):
            first[q["id"]] = first.get(q["supersedes"], q["id"])
            latest[first[q["id"]]] = q
        return list(latest.values())

    def current_payments(self) -> list[dict]:
        return self.rows("SELECT * FROM payments p WHERE NOT EXISTS "
                         "(SELECT 1 FROM payments s WHERE s.supersedes = p.id) ORDER BY COALESCE(due_date, '9999'), id")

    def counterparty_history(self, text: str, limit: int = 5) -> list[dict]:
        """The latest documents of a counterparty (name or tax id contains `text`, any case),
        newest period first: how it was classified before."""
        text = text.lower()
        found = []
        for period in reversed(self.periods()):
            for e in reversed(self.register(period)):
                keys = (e.get(k) for k in ("counterparty_name", "counterparty", "counterparty_vat_id", "tax_id"))
                if any(text in str(k).lower() for k in keys if k):
                    found.append({"period": period, **{k: e.get(k) for k in (
                        "number", "counterparty_name", "pit", "vat_treatment", "deductible", "gtu", "ksef_marker")}})
        return found[:limit]

    def revenue_ytd(self, year: int) -> dict:
        """Revenue (przychód) of the year from the stored closes. `revenue_ytd_before` in the
        state of a period sets the running total: months booked outside the ledger enter that
        way. Months with neither a close nor such an opening value are listed as missing, so
        a partial total is never mistaken for the year."""
        running, covered, missing, last = ZERO, 0, [], None
        for month in range(1, 13):
            period = f"{year}-{month:02d}"
            close = self.latest_close(period)
            if close is None:
                missing.append(period)
                continue
            state = self.latest_state(period)[1] or {}
            if state.get("revenue_ytd_before") is not None:
                running = d(state["revenue_ytd_before"])
                covered, missing = month - 1, []
            running += d(close["result"]["revenue"])
            covered += 1
            last = period
        out = thresholds.revenue_status(running, year)
        out.update(covered_through=last, months_covered=covered,
                   missing=[p for p in missing if last is not None and p < last])
        return out

    def dump(self) -> dict:
        """Every row of every book table, for equality checks."""
        return {t: self.rows(f"SELECT * FROM {t} ORDER BY {KEYS[t]}") for t in TABLES}

    # -- writing
    def set_status(self, period: str, status: str, note: str = None):
        if status not in STATUSES:
            raise LedgerError(f"unknown status {status!r}")
        with self.tx():
            self._insert("periods", {"period": check_period(period), "status": status, "note": note, "created_at": now()})

    def _advance(self, period: str, status: str, note: str = None):
        """Record a status only when it moves the period forward."""
        cur = self.status(period)
        if cur is None or STATUSES.index(status) > STATUSES.index(cur):
            self._insert("periods", {"period": period, "status": status, "note": note, "created_at": now()})

    def add_state(self, period: str, state: dict, reason: str):
        check_period(period)
        state = _plain(state)
        if state.get("period", period) != period:
            raise LedgerError(f"state is for {state.get('period')}, not {period}")
        state["period"] = period
        _, cur = self.latest_state(period)
        if cur == state:
            return None
        reopen = self.status(period) in FINAL_STATUSES
        with self.tx():
            state_id = self._insert("states", {"period": period, "data": canonical(state), "reason": reason, "created_at": now()})
            if reopen:
                self._reopen(period, f"final close stale: year state changed ({reason})")
            return state_id

    def _reopen(self, period: str, note: str):
        """A final close no longer matches the books: the period steps back, so a new final close is needed."""
        docs = self.register(period)
        status = "classified" if docs and all(is_classified(e) for e in docs) else "collected"
        self._insert("periods", {"period": period, "status": status, "note": note, "created_at": now()})

    def close_staleness(self, period: str, row: dict) -> list[str]:
        """Why a stored close no longer matches the current register and state of the period (empty: current)."""
        out = []
        if row["register_sha256"] != self.register_sha256(period):
            out.append(f"stale close: the register of {period} changed after the close of {row['created_at']}; "
                       "run the final close again")
        if row["state_id"] != self.latest_state(period)[0]:
            out.append(f"stale close: the year state of {period} changed after the close of {row['created_at']}; "
                       "run the final close again")
        return out

    def _counterparty(self, entry: dict, reason: str):
        cp = counterparty_of(entry)
        if not cp:
            return
        key, data = cp
        last = self.rows("SELECT data FROM counterparties WHERE key = ? ORDER BY id DESC LIMIT 1", (key,))
        if not last or json.loads(last[0]["data"]) != data:
            self._insert("counterparties", {"key": key, "data": canonical(data), "reason": reason, "created_at": now()})

    def import_register(self, entries: list, period: str, reason: str = None, state: dict = None,
                        void_missing: bool = False, source: str = None) -> dict:
        """Add a register (close.py format) to the period. New documents get revision 1;
        a changed document gets a new revision, which needs a reason; unchanged ones are skipped."""
        check_period(period)
        entries = [normalize_entry(e) for e in entries]
        keys = [doc_key(e) for e in entries]
        dupes = sorted({k for k in keys if keys.count(k) > 1})
        if dupes:
            raise LedgerError(f"duplicate document ids in the register: {dupes}")
        current = {x["doc_id"]: x for x in self.documents(period, include_void=True)}
        changed = [f"{period}/{k}" for k, e in zip(keys, entries)
                   if f"{period}/{k}" in current and (current[f"{period}/{k}"]["data"] != e or current[f"{period}/{k}"]["void"])]
        missing = sorted(set(current) - {f"{period}/{k}" for k in keys}
                         - {k for k, x in current.items() if x["void"]})
        if (changed or (missing and void_missing)) and not reason:
            raise LedgerError(f"{len(changed) + len(missing) * void_missing} document(s) change; "
                              "a change needs --reason (the ledger keeps every revision)")
        added = [k for k in keys if f"{period}/{k}" not in current]
        reopen = bool(added or changed or (missing and void_missing)) and self.status(period) in FINAL_STATUSES
        if reopen and not reason:
            raise LedgerError(f"{period} is {self.status(period)!r} (it has a final close): a late document needs "
                              "--reason, and the period then needs a new final close")
        summary = {"added": 0, "revised": 0, "unchanged": 0, "voided": 0, "missing": [] if void_missing else missing}
        first_reason = reason or (f"imported from {source}" if source else "imported")
        with self.tx():
            for k, e in zip(keys, entries):
                doc_id = f"{period}/{k}"
                text = canonical(e)
                if doc_id not in current:
                    self._insert("documents", {"doc_id": doc_id, "period": period, "created_at": now()})
                    rev = 1
                    summary["added"] += 1
                elif doc_id in changed:
                    rev = current[doc_id]["rev"] + 1
                    summary["revised"] += 1
                else:
                    summary["unchanged"] += 1
                    continue
                self._insert("revisions", {"doc_id": doc_id, "rev": rev, "data": text, "sha256": sha256(text), "void": 0,
                                           "reason": first_reason, "created_at": now()})
                self._counterparty(e, first_reason)
            if void_missing:
                for doc_id in missing:
                    x = current[doc_id]
                    text = canonical(x["data"])
                    self._insert("revisions", {"doc_id": doc_id, "rev": x["rev"] + 1, "data": text, "sha256": sha256(text),
                                               "void": 1, "reason": reason, "created_at": now()})
                    summary["voided"] += 1
            self._advance(period, "collected", source)
            docs = self.register(period)
            if docs and all(is_classified(e) for e in docs):
                self._advance(period, "classified")
            if reopen:
                self._reopen(period, f"final close stale: documents changed ({reason})")
        if state is not None:
            self.add_state(period, state, reason or first_reason)
        return summary

    def ksef_check(self, period: str, register: list[dict] | None = None):
        """`ksef_pull.compare` of the period against its KSeF pull manifest; None before mandatory receiving."""
        from . import ksef_pull
        if not ksef_pull.required(period):
            return None
        year, month = period.split("-")
        manifest = ksef_pull.load_manifest(ksef_pull.manifest_path(self.home / year / month, period))
        return ksef_pull.compare(manifest, self.register(period) if register is None else register, period)

    def run_close(self, period: str, final: bool = False) -> dict:
        from .close import close_month
        state_id, state = self.latest_state(period)
        if state is None:
            raise LedgerError(f"no year state for {period}; add one with `state` or `import-register --state`")
        register = self.register(period)
        ksef = self.ksef_check(period, register)
        if final and ksef and ksef["problems"]:
            raise LedgerError("final close needs the KSeF pull of the period, every invoice in the register: "
                              + "; ".join(ksef["problems"]))
        if final:
            if not all(is_classified(e) for e in register):
                raise LedgerError("final close needs every document classified")
            year, month = map(int, period.split("-"))
            blocked = not_verified(close_rules(year, month))
            if blocked:
                names = ", ".join(f"{r['rule']} {r['year']} ({r['status']})" for r in blocked)
                raise LedgerError(f"final close needs verified rules; not verified: {names}")
            if self.open_decisions(period):
                raise LedgerError("final close needs the open questions of the period answered")
        if final and state.get("vat_carryover") is not None:
            p62, origin = self.previous_p62(period)
            if p62 is not None and full_zloty(d(state["vat_carryover"])) != p62:
                raise LedgerError(f"vat_carryover {state['vat_carryover']} differs from P_62 {p62} of {origin}")
        from .counterparty_check import checks_path, load as load_checks
        checks = load_checks(checks_path(self.home / period[:4] / period[5:7], period))
        try:
            result = close_month(register, state, final=final, checks=checks)
        except ValueError as e:
            raise LedgerError(str(e)) from e
        if ksef is not None:
            result["ksef_pull"] = ksef
        result["inputs"] = {"register_sha256": self.register_sha256(period), "state_id": state_id,
                            "state_sha256": sha256(canonical(state))}
        with self.tx():
            self._insert("closes", {"period": period, "mode": "final" if final else "draft",
                                    "register_sha256": self.register_sha256(period), "state_id": state_id,
                                    "result": canonical(result), "created_at": now()})
            if final:
                self._advance(period, "closed")
        return result

    def previous_p62(self, period: str):
        """(P_62, where from) of the previous period: the latest filed JPK_V7M that recorded its P_62,
        else the latest final close; (None, None) when the ledger holds neither."""
        year, month = map(int, period.split("-"))
        prev = f"{year - 1}-12" if month == 1 else f"{year}-{month - 1:02d}"
        for f in reversed(self.filings(prev)):
            found = P62_NOTE.search(f.get("note") or "") if f["form"] == "JPK_V7M" else None
            if found:
                return d(found.group(1)), f"the filed JPK_V7M of {prev} (UPO {f['upo']})"
        rows = self.rows("SELECT result FROM closes WHERE period = ? AND mode = 'final' ORDER BY id DESC LIMIT 1", (prev,))
        if rows:
            return d(json.loads(rows[0]["result"])["vat"].get("P_62", "0")), f"the final close of {prev}"
        return None, None

    def required_forms(self, period: str) -> list[str]:
        """Forms the period needs, from its latest close: JPK_V7M; VAT-UE with EU lines; DRA for a month
        whose close computed ZUS (`zus_this_month`)."""
        forms = ["JPK_V7M"]
        c = self.latest_close(period)
        if c and c["result"].get("vat_ue"):
            forms.append("VAT-UE")
        if c and c["result"].get("zus_this_month"):
            forms.append("DRA")
        return forms

    def unpaid(self, period: str) -> list[dict]:
        return [p for p in self.current_payments() if p["period"] == period and not p["paid_on"]]

    def add_filing(self, period: str, form: str, submitted_on: str, upo: str, file=None, note=None, p62=None):
        """`p62` (or, for a JPK_V7M file, its P_62 read back) goes into the note as `P_62=<n>`:
        the next period's carry-over is checked against it."""
        if not upo:
            raise LedgerError("a filing is recorded only with its UPO (urzędowe poświadczenie odbioru)")
        date.fromisoformat(submitted_on)
        file_sha = hashlib.sha256(Path(file).read_bytes()).hexdigest() if file else None
        if form == "JPK_V7M" and file and p62 is None:
            from .presubmit import read_back
            try:
                p62 = read_back(Path(file).read_bytes())["fields"].get("P_62")
            except Exception:                      # not a JPK_V7M XML: nothing to read back
                p62 = None
        if p62 is not None:
            note = f"{note}; P_62={money_text(p62)}" if note else f"P_62={money_text(p62)}"
        with self.tx():
            self._insert("filings", {"period": check_period(period), "form": form, "submitted_on": submitted_on, "upo": upo,
                                     "file_sha256": file_sha, "note": note, "created_at": now()})
            filed = {f["form"] for f in self.filings(period)}
            if all(f in filed for f in self.required_forms(period)):
                self._advance(period, "filed")

    def archive(self, period: str):
        if self.status(period) != "filed":
            raise LedgerError(f"{period} is {self.status(period)!r}; archive only after every declaration has its UPO")
        if self.open_decisions(period):
            raise LedgerError(f"{period} still has open questions")
        unpaid = self.unpaid(period)
        if unpaid:
            raise LedgerError(f"{period} has unpaid payments: " + ", ".join(f"#{p['id']} {p['label']}" for p in unpaid)
                              + "; record them with `paid <id> --on <date>` first")
        self.set_status(period, "archived", "locked")

    def add_decision(self, topic: str, question: str, period=None, doc_id=None, due_date=None) -> int:
        with self.tx():
            return self._insert("decisions", {"period": period and check_period(period), "doc_id": doc_id, "topic": topic,
                                              "question": question, "answer": None, "status": "open",
                                              "due_date": due_date, "supersedes": None, "created_at": now()})

    def answer(self, decision_id: int, answer: str, status: str = "decided") -> int:
        q = self.rows("SELECT * FROM decisions WHERE id = ?", (decision_id,))
        if not q:
            raise LedgerError(f"no question #{decision_id}")
        q = q[0]
        with self.tx():
            return self._insert("decisions", {"period": q["period"], "doc_id": q["doc_id"], "topic": q["topic"],
                                              "question": q["question"], "answer": answer, "status": status,
                                              "due_date": q["due_date"], "supersedes": decision_id, "created_at": now()})

    def add_payment(self, period, kind, label, amount, due_date=None, account=None, note=None,
                    currency="PLN", paid_on=None, supersedes=None) -> int:
        with self.tx():
            return self._insert("payments", {"period": check_period(period), "kind": kind, "label": label,
                                             "amount": money_text(amount), "currency": currency, "due_date": due_date,
                                             "account": account, "paid_on": paid_on, "note": note,
                                             "supersedes": supersedes, "created_at": now()})

    def mark_paid(self, payment_id: int, paid_on: str, note: str = None) -> int:
        p = self.rows("SELECT * FROM payments WHERE id = ?", (payment_id,))
        if not p:
            raise LedgerError(f"no payment #{payment_id}")
        p = p[0]
        date.fromisoformat(paid_on)
        return self.add_payment(p["period"], p["kind"], p["label"], p["amount"], p["due_date"], p["account"],
                                note or p["note"], p["currency"], paid_on, supersedes=payment_id)

    # -- canonical export / import
    def _period_rows(self, period: str) -> list[tuple[str, dict]]:
        q = {
            "counterparties": ("SELECT * FROM counterparties ORDER BY id", ()),
            "documents": ("SELECT * FROM documents WHERE period = ? ORDER BY doc_id", (period,)),
            "revisions": ("SELECT r.* FROM revisions r JOIN documents d ON d.doc_id = r.doc_id "
                          "WHERE d.period = ? ORDER BY r.id", (period,)),
            "decisions": ("SELECT * FROM decisions WHERE period = ? OR period IS NULL ORDER BY id", (period,)),
        }
        out = []
        for t in TABLES:
            sql, args = q.get(t, (f"SELECT * FROM {t} WHERE period = ? ORDER BY id", (period,)))
            out += [(t, r) for r in self.rows(sql, args)]
        return out

    def export_jsonl(self, period: str, out_dir) -> dict:
        out_dir = Path(out_dir)
        out_dir.mkdir(parents=True, exist_ok=True)
        prev, lines = GENESIS, []
        for table, row in self._period_rows(check_period(period)):
            record = {"prev": prev, "row": row, "table": table}
            prev = sha256(canonical(record))
            lines.append(canonical({**record, "sha256": prev}))
        body = "".join(line + "\n" for line in lines)
        name = f"{period}.jsonl"
        (out_dir / name).write_text(body, encoding="utf-8", newline="\n")
        mpath = out_dir / "MANIFEST.json"
        manifest = json.loads(mpath.read_text(encoding="utf-8")) if mpath.exists() else {}
        manifest.update(format=EXPORT_FORMAT, schema_version=SCHEMA_VERSION)
        manifest.setdefault("files", {})[name] = {"period": period, "lines": len(lines), "head": prev, "sha256": sha256(body)}
        mpath.write_text(json.dumps(manifest, sort_keys=True, ensure_ascii=False, indent=1) + "\n", encoding="utf-8", newline="\n")
        return manifest["files"][name]

    def import_jsonl(self, src_dir, period: str) -> int:
        """Verify the chain and the manifest, then restore the rows with their original ids.
        A row that already exists must be identical (shared rows such as counterparties)."""
        src_dir = Path(src_dir)
        name = f"{check_period(period)}.jsonl"
        manifest = json.loads((src_dir / "MANIFEST.json").read_text(encoding="utf-8"))
        if manifest.get("format") != EXPORT_FORMAT:
            raise LedgerError(f"unknown export format {manifest.get('format')!r}")
        meta = manifest["files"].get(name)
        if not meta:
            raise LedgerError(f"{name} is not in MANIFEST.json")
        body = (src_dir / name).read_text(encoding="utf-8")
        if sha256(body) != meta["sha256"]:
            raise LedgerError(f"{name}: file hash differs from MANIFEST.json")
        prev, records = GENESIS, []
        for n, line in enumerate(body.splitlines(), 1):
            rec = json.loads(line)
            given = rec.pop("sha256")
            if rec["prev"] != prev or sha256(canonical(rec)) != given:
                raise LedgerError(f"{name}: SHA-256 chain broken at line {n}")
            prev = given
            records.append(rec)
        if prev != meta["head"] or len(records) != meta["lines"]:
            raise LedgerError(f"{name}: chain head or line count differs from MANIFEST.json")
        added = 0
        with self.tx():
            for rec in records:
                t, row = rec["table"], rec["row"]
                if t not in TABLES:
                    raise LedgerError(f"unknown table {t!r}")
                have = self.rows(f"SELECT * FROM {t} WHERE {KEYS[t]} = ?", (row[KEYS[t]],))
                if have:
                    if have[0] != row:
                        raise LedgerError(f"{t} {row[KEYS[t]]} already exists with different content")
                    continue
                self._insert(t, row)
                added += 1
        return added


# ---------------------------------------------------------------- CLI

def _load_state(path):
    return yaml.safe_load(Path(path).read_text(encoding="utf-8")) if path else None


def _print_status(led: Ledger):
    for p in led.periods():
        docs = led.documents(p, include_void=True)
        active = [x for x in docs if not x["void"]]
        unclassified = sum(not is_classified(x["data"]) for x in active)
        filings = ", ".join(f"{f['form']} UPO {f['upo']}" for f in led.filings(p)) or "-"
        print(f"{p}: {led.status(p) or '-'} | documents {len(active)} (+{len(docs) - len(active)} void), "
              f"unclassified {unclassified} | open questions {len(led.open_decisions(p))} | filings {filings}")
    print(f"global open questions: {len([q for q in led.open_decisions() if not q['period']])}")


def main(argv=None):
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(description="The ledger (SQLite, append-only) of Shramko AI Accountant.")
    ap.add_argument("--home", help="ledger home (default: SHRAMKO_LEDGER_HOME, config ledger_home, ~/ShramkoLedger)")
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("import-register", help="add a classified register (close.py format) to a period")
    s.add_argument("register")
    s.add_argument("--period", required=True)
    s.add_argument("--state", help="year state YAML for the period (close.py format)")
    s.add_argument("--reason", help="why documents change (required when any existing document changes)")
    s.add_argument("--void-missing", action="store_true", help="void documents of the period absent from this register")
    s = sub.add_parser("state", help="record a new year state for a period")
    s.add_argument("state")
    s.add_argument("--period", required=True)
    s.add_argument("--reason", required=True)
    s = sub.add_parser("close", help="run the monthly close on the ledger and store the result")
    s.add_argument("--period", required=True)
    s.add_argument("--final", action="store_true")
    s.add_argument("--out", help="also write the result JSON here (private location)")
    s.add_argument("--jpk-input", help="also write the JPK_V7M month.json here")
    s = sub.add_parser("file", help="record a submitted declaration with its UPO")
    s.add_argument("--period", required=True)
    s.add_argument("--form", required=True, help="JPK_V7M, VAT-UE, DRA, PIT-36 ...")
    s.add_argument("--submitted-on", required=True)
    s.add_argument("--upo", required=True)
    s.add_argument("--file", help="the submitted file (only its SHA-256 is stored)")
    s.add_argument("--note")
    s.add_argument("--p62", help="JPK_V7M without --file: its P_62 (next month's carry-over is checked against it)")
    s = sub.add_parser("archive", help="lock a filed period")
    s.add_argument("--period", required=True)
    s = sub.add_parser("question", help="record an open question")
    s.add_argument("--topic", required=True)
    s.add_argument("--text", required=True)
    s.add_argument("--period")
    s.add_argument("--doc")
    s.add_argument("--due")
    s = sub.add_parser("answer", help="answer (or drop) an open question")
    s.add_argument("id", type=int)
    s.add_argument("--text", required=True)
    s.add_argument("--drop", action="store_true")
    s = sub.add_parser("payment", help="record an obligation (overrides the computed one of the same kind and period)")
    s.add_argument("--period", required=True)
    s.add_argument("--kind", required=True, help="pit, zus, vat, other")
    s.add_argument("--label", required=True)
    s.add_argument("--amount", required=True)
    s.add_argument("--due")
    s.add_argument("--account", help="key of `accounts` in the private config, e.g. tax, zus")
    s.add_argument("--note")
    s.add_argument("--paid-on", help="already paid on this day")
    s = sub.add_parser("paid", help="mark a payment as paid")
    s.add_argument("id", type=int)
    s.add_argument("--on", required=True)
    s.add_argument("--note")
    sub.add_parser("status", help="periods, statuses, open questions")
    s = sub.add_parser("revenue", help="revenue of the year from the closes, against the Mały ZUS Plus limit")
    s.add_argument("--year", type=int, required=True)
    s = sub.add_parser("history", help="how a counterparty was classified before")
    s.add_argument("--counterparty", required=True, help="part of the name or tax id")
    s.add_argument("--limit", type=int, default=5)
    s = sub.add_parser("export-jsonl", help="canonical JSONL with a SHA-256 chain + MANIFEST")
    s.add_argument("--period", action="append", help="repeatable; default: every period")
    s.add_argument("--out", required=True)
    s = sub.add_parser("import-jsonl", help="restore periods from a canonical export (verifies the chain)")
    s.add_argument("src")
    s.add_argument("--period", action="append", help="repeatable; default: every file in MANIFEST.json")
    a = ap.parse_args(argv)

    try:
        write = a.cmd not in ("status", "revenue", "history")
        with Ledger(a.home, write=write) as led:
            if a.cmd == "import-register":
                summary = led.import_register(read_json(a.register), a.period, a.reason, _load_state(a.state),
                                              a.void_missing, source=Path(a.register).name)
                print(json.dumps(summary, ensure_ascii=False))
                print(f"{a.period}: {led.status(a.period)}")
            elif a.cmd == "state":
                print("state recorded" if led.add_state(a.period, _load_state(a.state), a.reason) else "state unchanged")
            elif a.cmd == "close":
                result = led.run_close(a.period, a.final)
                if a.out:
                    Path(a.out).write_text(json.dumps(result, ensure_ascii=False, indent=1), encoding="utf-8")
                if a.jpk_input:
                    Path(a.jpk_input).write_text(json.dumps(result["jpk_input"], ensure_ascii=False, indent=1), encoding="utf-8")
                for k in ("period", "income", "cumulative_income", "pit_advance_without_social_deduction",
                          "pit_advance_with_social_deduction", "health_contribution_next_month", "vat_to_pay",
                          "vat_carry_forward"):
                    print(f"{k}: {result[k]}")
                if "zus_this_month" in result:
                    print("zus_this_month:", result["zus_this_month"])
                if "revenue_counter" in result:
                    print("revenue_counter:", result["revenue_counter"])
                if result["rulebook"]["draft"]:
                    print("DRAFT, rules not verified:", "; ".join(result["rulebook"]["not_verified"]))
                for key in result["defaults_used"]:
                    print("DRAFT, default used:", key)
                for line in (result.get("ksef_pull") or {}).get("problems", []):
                    print("DRAFT,", line)
                for line in (result.get("ksef_pull") or {}).get("warnings", []):
                    print("CHECK,", line)
                for line in (result.get("counterparty_checks") or {}).get("problems", []):
                    print("DRAFT, check missing:", line)
                for line in (result.get("counterparty_checks") or {}).get("warnings", []):
                    print("CHECK,", line)
                print("deadlines:", result["deadlines"], "| mode:", "final" if a.final else "draft")
            elif a.cmd == "file":
                led.add_filing(a.period, a.form, a.submitted_on, a.upo, a.file, a.note, a.p62)
                print(f"{a.period}: {led.status(a.period)}")
            elif a.cmd == "archive":
                led.archive(a.period)
                print(f"{a.period}: archived (locked)")
            elif a.cmd == "question":
                print(f"question #{led.add_decision(a.topic, a.text, a.period, a.doc, a.due)}")
            elif a.cmd == "answer":
                led.answer(a.id, a.text, "dropped" if a.drop else "decided")
                print("answered")
            elif a.cmd == "payment":
                print(f"payment #{led.add_payment(a.period, a.kind, a.label, a.amount, a.due, a.account, a.note, paid_on=a.paid_on)}")
            elif a.cmd == "paid":
                print(f"payment #{led.mark_paid(a.id, a.on, a.note)} (paid {a.on})")
            elif a.cmd == "status":
                _print_status(led)
            elif a.cmd == "revenue":
                print(json.dumps(led.revenue_ytd(a.year), ensure_ascii=False))
            elif a.cmd == "history":
                print(json.dumps(led.counterparty_history(a.counterparty, a.limit), ensure_ascii=False, indent=1))
            elif a.cmd == "export-jsonl":
                refuse_inside_git(Path(a.out), "the export")
                for p in a.period or led.periods():
                    meta = led.export_jsonl(p, a.out)
                    print(f"{p}: {meta['lines']} lines, head {meta['head'][:12]}…")
            elif a.cmd == "import-jsonl":
                manifest = json.loads((Path(a.src) / "MANIFEST.json").read_text(encoding="utf-8"))
                for p in a.period or sorted(m["period"] for m in manifest["files"].values()):
                    print(f"{p}: {led.import_jsonl(a.src, p)} rows restored")
    except (LedgerError, sqlite3.DatabaseError) as e:
        print(f"ERROR: {e}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
