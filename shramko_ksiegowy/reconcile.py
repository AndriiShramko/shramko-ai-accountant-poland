"""Bank-to-document reconciliation: which bank line pays which document.

Reads bank lines and documents (JSON), pairs them in fixed tiers and proves that
every amount is counted exactly once. A model does not pair amounts by hand: it
reads this output, and where the engine reports an ambiguity it records a
decision (with who made it) and runs the command again.

  python -m shramko_ksiegowy.reconcile match --bank bank.json --docs docs.json \\
      [--decisions decisions.json] [--days 10] [--fx-tolerance 0.03] [--fee-max 50.00] \\
      [--out reconciliation.json]

Input
  bank:      [{id, date "YYYY-MM-DD", amount (signed string: + inflow, - outflow),
               currency, counterparty, title}]
  docs:      [{id, number, date, gross (positive string), currency, counterparty,
               direction "sale"|"purchase", ksef_id (optional),
               amount_pln (optional string: the document's value in PLN)}]
  decisions: [{bank_ids: [...], doc_ids: [...], by: "who decided"}]
Amounts are strings with at most two decimals; a JSON number (float or int) is
invalid input. A sale pairs with inflows, a purchase with outflows; amounts are
compared as absolute values.

Order of work, each step only on the items still open:
  0. decisions: applied first and recorded with `by`. A decision whose amounts do
     not balance (one currency: equal totals; PLN bank lines against foreign
     documents: within the FX tolerance of amount_pln) becomes an amount break,
     never a silent match.
  1. reference: the document number or ksef_id appears in the bank title
     (casefolded, spaces and dashes removed, not glued to another digit, at least
     3 characters). Bank lines and documents of one currency linked by references
     form a group; equal totals -> matched (tier "reference"); different totals ->
     `amount_breaks`, never a match.
  2. exact: same currency, equal amount, bank date within --days of the document
     date (either side). One candidate on both sides -> matched (tier "exact");
     more -> `ambiguous` with every candidate. The engine never picks.
  3. fx: a PLN bank line against a document in another currency with amount_pln:
     | |bank| - amount_pln | <= --fx-tolerance x amount_pln and the date window ->
     matched (tier "fx") with the difference; more than one candidate -> ambiguous.
  4. batch: one bank line equal to the sum of 2..4 documents, or 2..4 bank lines
     equal to one document, of the same counterparty (casefolded), currency and
     direction (tier "batch"). Bounded: combinations up to 4 items; a group above
     40 open items is skipped and listed in `batch_skipped`. More than one way to
     cover the same items -> ambiguous.
Leftovers go to `payment_without_document` and `document_without_payment`. For a
leftover pair (same counterparty, currency and direction) and for a one-to-one
amount break the output may carry a cause hypothesis: "transposition" (the
difference in grosze divides by 9 and the two amounts have the same digits in
another order) or "fee" (the bank amount is below the document by at most
--fee-max). Pairs with no such cause get no entry. A hypothesis is a lead to
check, not a conclusion.

`proof` shows, per direction (inflow with sale documents, outflow with purchase
documents) and currency: bank total = matched + open and document total =
matched + open, as Decimal strings; `closes` is true only when every identity
holds exactly and every item is counted once.

Thresholds are policy, not law: the output records the values used.

Exit codes: 0 everything matched; 3 open items remain (payment_without_document,
document_without_payment or amount_breaks); 4 ambiguous items not resolved by
decisions (blocks the close; wins over 3), or a proof that does not close;
2 invalid input.
"""
import argparse
import json
import sys
from collections import Counter
from dataclasses import dataclass
from datetime import date
from decimal import Decimal, InvalidOperation
from pathlib import Path

from .money import ZERO, d, grosze

DEFAULT_DAYS = 10
DEFAULT_FX_TOLERANCE = "0.03"
DEFAULT_FEE_MAX = "50.00"
MIN_REFERENCE_LENGTH = 3
BATCH_MAX_ITEMS = 4
BATCH_MAX_OPEN = 40
MAX_OPTIONS = 20
_DASHES = {ord(c): None for c in "-‐‑‒–—―−"}

EXIT_OK = 0
EXIT_INVALID = 2
EXIT_OPEN = 3
EXIT_AMBIGUOUS = 4

HYPOTHESIS_NOTE = "a hypothesis, not a conclusion: check the bank line and the document"


class InputError(ValueError):
    """The input cannot be reconciled as given (exit code 2)."""


@dataclass(frozen=True)
class BankLine:
    id: str
    date: date
    amount: Decimal          # signed: + inflow, - outflow
    currency: str
    counterparty: str
    title: str

    @property
    def flow(self) -> str:
        return "inflow" if self.amount > 0 else "outflow"

    @property
    def size(self) -> Decimal:
        return abs(self.amount)


@dataclass(frozen=True)
class Doc:
    id: str
    number: str
    date: date
    gross: Decimal
    currency: str
    counterparty: str
    direction: str           # "sale" | "purchase"
    ksef_id: str | None = None
    amount_pln: Decimal | None = None

    @property
    def flow(self) -> str:
        return "inflow" if self.direction == "sale" else "outflow"


# ---------------------------------------------------------------- input checks

def _money(value, where: str) -> Decimal:
    if not isinstance(value, str):
        raise InputError(f'{where}: an amount must be a string such as "123.45", got {type(value).__name__}')
    try:
        x = d(value)
    except (InvalidOperation, ValueError, TypeError):
        raise InputError(f"{where}: not an amount: {value!r}") from None
    if not x.is_finite() or x != grosze(x):
        raise InputError(f"{where}: an amount must be finite with at most two decimals: {value!r}")
    return grosze(x)


def _text(value, where: str) -> str:
    if value is None:
        return ""
    if not isinstance(value, str):
        raise InputError(f"{where}: must be a string, got {type(value).__name__}")
    return value


def _ident(value, where: str) -> str:
    if isinstance(value, bool) or not isinstance(value, (str, int)) or str(value).strip() == "":
        raise InputError(f"{where}: an id must be a non-empty string or an integer")
    return str(value)


def _day(value, where: str) -> date:
    if not isinstance(value, str):
        raise InputError(f'{where}: a date must be a string "YYYY-MM-DD"')
    try:
        return date.fromisoformat(value)
    except ValueError:
        raise InputError(f"{where}: not a date: {value!r}") from None


def _currency(value, where: str) -> str:
    code = _text(value, where).strip().upper()
    if len(code) != 3 or not code.isalpha():
        raise InputError(f"{where}: a currency must be a three-letter code, got {value!r}")
    return code


def _records(data, key: str) -> list[dict]:
    if isinstance(data, dict) and key in data:
        data = data[key]
    if not isinstance(data, list) or not all(isinstance(r, dict) for r in data):
        raise InputError(f"{key}: expected a JSON list of objects")
    return data


def load_bank(data) -> list[BankLine]:
    """Validate bank lines parsed from JSON."""
    out, seen = [], set()
    for i, r in enumerate(_records(data, "bank")):
        where = f"bank[{i}]"
        ident = _ident(r.get("id"), f"{where}.id")
        if ident in seen:
            raise InputError(f"{where}: duplicate bank id {ident!r}")
        seen.add(ident)
        amount = _money(r.get("amount"), f"{where}.amount")
        if amount == ZERO:
            raise InputError(f"{where}.amount: zero has no direction")
        out.append(BankLine(ident, _day(r.get("date"), f"{where}.date"), amount,
                            _currency(r.get("currency"), f"{where}.currency"),
                            _text(r.get("counterparty"), f"{where}.counterparty"),
                            _text(r.get("title"), f"{where}.title")))
    return out


def load_docs(data) -> list[Doc]:
    """Validate documents parsed from JSON."""
    out, seen = [], set()
    for i, r in enumerate(_records(data, "docs")):
        where = f"docs[{i}]"
        ident = _ident(r.get("id"), f"{where}.id")
        if ident in seen:
            raise InputError(f"{where}: duplicate document id {ident!r}")
        seen.add(ident)
        gross = _money(r.get("gross"), f"{where}.gross")
        if gross <= ZERO:
            raise InputError(f"{where}.gross: must be positive")
        direction = r.get("direction")
        if direction not in ("sale", "purchase"):
            raise InputError(f'{where}.direction: must be "sale" or "purchase"')
        pln = r.get("amount_pln")
        if pln is not None:
            pln = _money(pln, f"{where}.amount_pln")
            if pln <= ZERO:
                raise InputError(f"{where}.amount_pln: must be positive")
        ksef = _text(r.get("ksef_id"), f"{where}.ksef_id") or None
        out.append(Doc(ident, _text(r.get("number"), f"{where}.number"), _day(r.get("date"), f"{where}.date"),
                       gross, _currency(r.get("currency"), f"{where}.currency"),
                       _text(r.get("counterparty"), f"{where}.counterparty"), direction, ksef, pln))
    return out


def load_decisions(data) -> list[dict]:
    """Validate decisions parsed from JSON: [{bank_ids, doc_ids, by}]."""
    if data is None:
        return []
    out = []
    for i, r in enumerate(_records(data, "decisions")):
        where = f"decisions[{i}]"
        ids = {}
        for key in ("bank_ids", "doc_ids"):
            raw = r.get(key)
            if not isinstance(raw, list) or not raw:
                raise InputError(f"{where}.{key}: expected a non-empty list of ids")
            ids[key] = [_ident(v, f"{where}.{key}") for v in raw]
            if len(set(ids[key])) != len(ids[key]):
                raise InputError(f"{where}.{key}: an id is listed twice")
        by = r.get("by")
        if not isinstance(by, str) or not by.strip():
            raise InputError(f"{where}.by: say who decided")
        out.append({"bank_ids": ids["bank_ids"], "doc_ids": ids["doc_ids"], "by": by.strip()})
    return out


def read_json(path, what: str):
    """Read a JSON input file; any failure is an InputError (exit 2)."""
    try:
        text = Path(path).read_text(encoding="utf-8-sig")
    except OSError as e:
        raise InputError(f"{what}: cannot read {path}: {e.strerror or e}") from None
    try:
        return json.loads(text)
    except json.JSONDecodeError as e:
        raise InputError(f"{what}: not valid JSON: {e}") from None


# ---------------------------------------------------------------- helpers

def _s(x) -> str | None:
    return None if x is None else str(grosze(x))


def _cents(x: Decimal) -> int:
    return int(x * 100)


def _ref_key(text: str) -> str:
    return "".join(text.casefold().split()).translate(_DASHES)


def _party_key(text: str) -> str:
    return " ".join(text.casefold().split())


def _contains_reference(title: str, ref: str) -> bool:
    """`ref` occurs in `title` and is not glued to another digit ("1/2026" is not in "11/2026")."""
    if len(ref) < MIN_REFERENCE_LENGTH:
        return False
    start = title.find(ref)
    while start != -1:
        end = start + len(ref)
        glued_before = ref[0].isdigit() and start > 0 and title[start - 1].isdigit()
        glued_after = ref[-1].isdigit() and end < len(title) and title[end].isdigit()
        if not glued_before and not glued_after:
            return True
        start = title.find(ref, start + 1)
    return False


def _components(edges):
    """Connected components of an undirected graph given by its edges, in edge order."""
    parent = {}

    def find(n):
        parent.setdefault(n, n)
        while parent[n] != n:
            parent[n] = parent[parent[n]]
            n = parent[n]
        return n

    for a, b in edges:
        ra, rb = find(a), find(b)
        if ra != rb:
            parent[rb] = ra
    comps = {}
    for a, b in edges:
        comps.setdefault(find(a), []).append((a, b))
    return list(comps.values())


def _sums(values, target: int):
    """Combinations of 2..BATCH_MAX_ITEMS positive (id, cents) values summing to `target`.
    Returns (up to MAX_OPTIONS combinations, whether more exist)."""
    ordered = sorted(values, key=lambda v: v[1])
    found = []

    def walk(start, chosen, total):
        if len(found) > MAX_OPTIONS:
            return
        if total == target:
            if len(chosen) >= 2:
                found.append(tuple(chosen))
            return
        if len(chosen) == BATCH_MAX_ITEMS:
            return
        for i in range(start, len(ordered)):
            ident, value = ordered[i]
            if total + value > target:
                break
            walk(i + 1, chosen + [ident], total + value)

    walk(0, [], 0)
    return found[:MAX_OPTIONS], len(found) > MAX_OPTIONS


def _causes(bank_amount: Decimal, doc_amount: Decimal, fee_max: Decimal) -> list[str]:
    a, b = _cents(bank_amount), _cents(doc_amount)
    causes = []
    if a != b and (a - b) % 9 == 0 and sorted(str(a)) == sorted(str(b)):
        causes.append("transposition")
    if ZERO < doc_amount - bank_amount <= fee_max:
        causes.append("fee")
    return causes


# ---------------------------------------------------------------- the run

class _Run:
    def __init__(self, bank, docs, days, fx_tolerance, fee_max):
        self.bank = {line.id: line for line in bank}
        self.docs = {doc.id: doc for doc in docs}
        self.bank_pos = {b: i for i, b in enumerate(self.bank)}
        self.doc_pos = {x: i for i, x in enumerate(self.docs)}
        self.open_bank = dict.fromkeys(self.bank)      # ordered sets
        self.open_docs = dict.fromkeys(self.docs)
        self.days, self.fx_tolerance, self.fee_max = days, fx_tolerance, fee_max
        self.matched, self.ambiguous, self.breaks = [], [], []
        self.decisions_applied, self.batch_skipped = [], []

    def take(self, bank_ids, doc_ids):
        for b in bank_ids:
            del self.open_bank[b]
        for x in doc_ids:
            del self.open_docs[x]

    def ids(self, edges):
        nodes = {n for e in edges for n in e}
        bs = sorted((n[1] for n in nodes if n[0] == "b"), key=self.bank_pos.get)
        ds = sorted((n[1] for n in nodes if n[0] == "d"), key=self.doc_pos.get)
        return bs, ds

    def near(self, line: BankLine, doc: Doc) -> bool:
        return abs((line.date - doc.date).days) <= self.days

    def amounts(self, bank_ids, doc_ids) -> dict:
        lines = [self.bank[b] for b in bank_ids]
        docs = [self.docs[x] for x in doc_ids]
        bank_cur = sorted({line.currency for line in lines})
        doc_cur = sorted({doc.currency for doc in docs})
        out = {"bank_ids": list(bank_ids), "doc_ids": list(doc_ids),
               "bank_amount": _s(sum((line.size for line in lines), ZERO)) if len(bank_cur) == 1 else None,
               "bank_currency": "+".join(bank_cur),
               "doc_amount": _s(sum((doc.gross for doc in docs), ZERO)) if len(doc_cur) == 1 else None,
               "doc_currency": "+".join(doc_cur)}
        if bank_cur == ["PLN"] and "PLN" not in doc_cur and all(doc.amount_pln is not None for doc in docs):
            out["doc_amount_pln"] = _s(sum((doc.amount_pln for doc in docs), ZERO))
        return out

    def balance(self, bank_ids, doc_ids):
        """(difference |bank| - documents, balanced?). One currency: equal totals.
        PLN bank against foreign documents with amount_pln: within the FX tolerance."""
        lines = [self.bank[b] for b in bank_ids]
        docs = [self.docs[x] for x in doc_ids]
        bank_cur = {line.currency for line in lines}
        doc_cur = {doc.currency for doc in docs}
        bank_amount = sum((line.size for line in lines), ZERO)
        if len(bank_cur) == 1 and bank_cur == doc_cur:
            diff = bank_amount - sum((doc.gross for doc in docs), ZERO)
            return diff, diff == ZERO
        if bank_cur == {"PLN"} and "PLN" not in doc_cur and all(doc.amount_pln is not None for doc in docs):
            pln = sum((doc.amount_pln for doc in docs), ZERO)
            diff = bank_amount - pln
            return diff, abs(diff) <= self.fx_tolerance * pln
        return None, False

    def match(self, tier, bank_ids, doc_ids, difference, **extra):
        self.matched.append({"tier": tier, **self.amounts(bank_ids, doc_ids),
                             "difference": _s(difference), **extra})
        self.take(bank_ids, doc_ids)

    def amount_break(self, source, bank_ids, doc_ids, difference, note, **extra):
        self.breaks.append({"source": source, **self.amounts(bank_ids, doc_ids),
                            "difference": _s(difference), "note": note, **extra})
        self.take(bank_ids, doc_ids)

    def ambiguity(self, tier, bank_ids, doc_ids, options, truncated=False):
        entry = {"tier": tier, "bank_ids": bank_ids, "doc_ids": doc_ids,
                 "options": [{"bank_ids": bs, "doc_ids": ds} for bs, ds in options],
                 "note": "more than one candidate: the engine does not pick; record a decision "
                         "{bank_ids, doc_ids, by} and run again"}
        if truncated:
            entry["options_truncated"] = True
        self.ambiguous.append(entry)
        self.take(bank_ids, doc_ids)


def _apply_decisions(run: _Run, decisions: list[dict]):
    used_bank, used_docs = set(), set()
    for i, dec in enumerate(decisions):
        bs, ds = dec["bank_ids"], dec["doc_ids"]
        for b in bs:
            if b not in run.bank:
                raise InputError(f"decisions[{i}]: unknown bank id {b!r}")
            if b in used_bank:
                raise InputError(f"decisions[{i}]: bank id {b!r} is already in another decision")
        for x in ds:
            if x not in run.docs:
                raise InputError(f"decisions[{i}]: unknown document id {x!r}")
            if x in used_docs:
                raise InputError(f"decisions[{i}]: document id {x!r} is already in another decision")
        flows = {run.bank[b].flow for b in bs} | {run.docs[x].flow for x in ds}
        if len(flows) != 1:
            raise InputError(f"decisions[{i}]: a sale pairs with inflows and a purchase with outflows")
        used_bank.update(bs)
        used_docs.update(ds)
        bs = sorted(bs, key=run.bank_pos.get)
        ds = sorted(ds, key=run.doc_pos.get)
        diff, balanced = run.balance(bs, ds)
        if balanced:
            run.match("decision", bs, ds, diff, by=dec["by"])
            result = "matched"
        else:
            run.amount_break("decision", bs, ds, diff,
                             "the decided items do not balance: recorded as a break, not a match", by=dec["by"])
            result = "amount_break"
        run.decisions_applied.append({"bank_ids": bs, "doc_ids": ds, "by": dec["by"],
                                      "result": result, "difference": _s(diff)})


def _reference_tier(run: _Run):
    titles = {b: _ref_key(run.bank[b].title) for b in run.open_bank}
    refs = {x: {_ref_key(run.docs[x].number), _ref_key(run.docs[x].ksef_id or "")} for x in run.open_docs}
    edges = []
    for b in run.open_bank:
        line = run.bank[b]
        for x in run.open_docs:
            doc = run.docs[x]
            if (doc.flow == line.flow and doc.currency == line.currency
                    and any(_contains_reference(titles[b], r) for r in refs[x])):
                edges.append((("b", b), ("d", x)))
    for comp in _components(edges):
        bs, ds = run.ids(comp)
        diff, balanced = run.balance(bs, ds)
        if balanced:
            run.match("reference", bs, ds, diff)
        else:
            run.amount_break("reference", bs, ds, diff,
                             "reference found but the amounts differ: not matched; check the payment and the document")


def _pair_tier(run: _Run, tier: str, linked):
    edges = [(("b", b), ("d", x)) for b in run.open_bank for x in run.open_docs
             if linked(run.bank[b], run.docs[x])]
    for comp in _components(edges):
        bs, ds = run.ids(comp)
        if len(bs) == 1 and len(ds) == 1:
            run.match(tier, bs, ds, run.balance(bs, ds)[0])
        else:
            run.ambiguity(tier, bs, ds, [([a[1]], [b[1]]) for a, b in comp])


def _batch_tier(run: _Run):
    groups = {}
    for b in run.open_bank:
        line = run.bank[b]
        key = (_party_key(line.counterparty), line.currency, line.flow)
        if key[0]:
            groups.setdefault(key, ([], []))[0].append(b)
    for x in run.open_docs:
        doc = run.docs[x]
        key = (_party_key(doc.counterparty), doc.currency, doc.flow)
        if key[0]:
            groups.setdefault(key, ([], []))[1].append(x)
    candidates = []                      # (bank_ids, doc_ids, truncated)
    for (party, currency, flow), (bs, ds) in groups.items():
        if not bs or not ds or len(bs) + len(ds) < 3:
            continue
        if len(bs) + len(ds) > BATCH_MAX_OPEN:
            run.batch_skipped.append({"counterparty": party, "currency": currency, "flow": flow,
                                      "open_items": len(bs) + len(ds),
                                      "note": f"more than {BATCH_MAX_OPEN} open items: batch search skipped"})
            continue
        doc_values = [(x, _cents(run.docs[x].gross)) for x in ds]
        bank_values = [(b, _cents(run.bank[b].size)) for b in bs]
        for b in bs:
            combos, cut = _sums(doc_values, _cents(run.bank[b].size))
            candidates += [((b,), combo, cut) for combo in combos]
        for x in ds:
            combos, cut = _sums(bank_values, _cents(run.docs[x].gross))
            candidates += [(combo, (x,), cut) for combo in combos]
    edges = []
    for i, (cbs, cds, _) in enumerate(candidates):
        edges += [(("c", i), ("b", b)) for b in cbs] + [(("c", i), ("d", x)) for x in cds]
    for comp in _components(edges):
        found = sorted({n[1] for e in comp for n in e if n[0] == "c"})
        bs, ds = run.ids(comp)
        truncated = any(candidates[i][2] for i in found)
        if len(found) == 1 and not truncated:
            run.match("batch", bs, ds, run.balance(bs, ds)[0])
        else:
            options = [(sorted(candidates[i][0], key=run.bank_pos.get), sorted(candidates[i][1], key=run.doc_pos.get))
                       for i in found]
            run.ambiguity("batch", bs, ds, options, truncated)


def _hypothesis(source, line: BankLine, doc: Doc, fee_max) -> dict | None:
    causes = _causes(line.size, doc.gross, fee_max)
    if not causes:
        return None
    return {"bank_id": line.id, "doc_id": doc.id, "source": source, "counterparty": doc.counterparty,
            "currency": doc.currency, "bank_amount": _s(line.size), "doc_amount": _s(doc.gross),
            "difference": _s(line.size - doc.gross), "causes": causes, "status": "hypothesis",
            "note": HYPOTHESIS_NOTE}


def _hypotheses(run: _Run) -> list[dict]:
    out = []
    for brk in run.breaks:
        if len(brk["bank_ids"]) == 1 and len(brk["doc_ids"]) == 1:
            line, doc = run.bank[brk["bank_ids"][0]], run.docs[brk["doc_ids"][0]]
            if line.currency == doc.currency:
                out.append(_hypothesis("amount_break", line, doc, run.fee_max))
    for b in run.open_bank:
        line = run.bank[b]
        party = _party_key(line.counterparty)
        if not party:
            continue
        for x in run.open_docs:
            doc = run.docs[x]
            if _party_key(doc.counterparty) == party and doc.currency == line.currency and doc.flow == line.flow:
                out.append(_hypothesis("leftover", line, doc, run.fee_max))
    return [h for h in out if h]


def _bank_out(line: BankLine) -> dict:
    return {"id": line.id, "date": line.date.isoformat(), "amount": _s(line.amount), "currency": line.currency,
            "counterparty": line.counterparty, "title": line.title}


def _doc_out(doc: Doc) -> dict:
    out = {"id": doc.id, "number": doc.number, "date": doc.date.isoformat(), "gross": _s(doc.gross),
           "currency": doc.currency, "counterparty": doc.counterparty, "direction": doc.direction}
    if doc.ksef_id:
        out["ksef_id"] = doc.ksef_id
    if doc.amount_pln is not None:
        out["amount_pln"] = _s(doc.amount_pln)
    return out


def _proof(run: _Run, result: dict) -> dict:
    """Totals from the input against matched + open from the output lists."""
    rows = {"inflow": {}, "outflow": {}}

    def cell(flow, currency, side):
        row = rows[flow].setdefault(currency, {"bank": dict.fromkeys(("total", "matched", "open"), ZERO),
                                               "docs": dict.fromkeys(("total", "matched", "open"), ZERO)})
        return row[side]

    for line in run.bank.values():
        cell(line.flow, line.currency, "bank")["total"] += line.size
    for doc in run.docs.values():
        cell(doc.flow, doc.currency, "docs")["total"] += doc.gross
    seen_bank, seen_docs = Counter(), Counter()

    def count(bank_ids, doc_ids, part):
        for b in bank_ids:
            seen_bank[b] += 1
            line = run.bank[b]
            cell(line.flow, line.currency, "bank")[part] += line.size
        for x in doc_ids:
            seen_docs[x] += 1
            doc = run.docs[x]
            cell(doc.flow, doc.currency, "docs")[part] += doc.gross

    for m in result["matched"]:
        count(m["bank_ids"], m["doc_ids"], "matched")
    for item in result["amount_breaks"] + result["ambiguous"]:
        count(item["bank_ids"], item["doc_ids"], "open")
    count([p["id"] for p in result["payment_without_document"]], [], "open")
    count([], [q["id"] for q in result["document_without_payment"]], "open")
    once = (set(seen_bank) == set(run.bank) and all(n == 1 for n in seen_bank.values())
            and set(seen_docs) == set(run.docs) and all(n == 1 for n in seen_docs.values()))
    closes = once
    out = {}
    for flow, currencies in rows.items():
        out[flow] = {}
        for currency, sides in sorted(currencies.items()):
            out[flow][currency] = {}
            for side, v in sides.items():
                ok = v["total"] == v["matched"] + v["open"]
                closes = closes and ok
                out[flow][currency][side] = {"total": _s(v["total"]), "matched": _s(v["matched"]),
                                             "open": _s(v["open"]), "closes": ok}
    out["every_item_once"] = once
    out["closes"] = closes
    out["note"] = ("inflow pairs with sale documents, outflow with purchase documents; "
                   "absolute amounts per currency; total = matched + open")
    return out


def exit_code(result: dict) -> int:
    """4 ambiguous (or the proof does not close), 3 open items, 0 everything matched."""
    if result["ambiguous"] or not result["proof"]["closes"]:
        return EXIT_AMBIGUOUS
    if result["amount_breaks"] or result["payment_without_document"] or result["document_without_payment"]:
        return EXIT_OPEN
    return EXIT_OK


def reconcile(bank, docs, decisions=None, *, days=DEFAULT_DAYS, fx_tolerance=DEFAULT_FX_TOLERANCE,
              fee_max=DEFAULT_FEE_MAX) -> dict:
    """Reconcile bank lines with documents. `bank`, `docs` and `decisions` are parsed JSON
    (lists of objects). Raises InputError on invalid input."""
    if isinstance(days, bool) or not isinstance(days, int) or days < 0:
        raise InputError("days: must be a whole number, 0 or more")
    if isinstance(fx_tolerance, Decimal):
        fx_tolerance = str(fx_tolerance)
    if not isinstance(fx_tolerance, str):
        raise InputError("fx_tolerance: must be a string such as \"0.03\"")
    try:
        tolerance = d(fx_tolerance)
    except (InvalidOperation, ValueError):
        raise InputError(f"fx_tolerance: not a number: {fx_tolerance!r}") from None
    if not tolerance.is_finite() or not ZERO <= tolerance < 1:
        raise InputError("fx_tolerance: must be at least 0 and below 1 (0.03 = 3 %)")
    fee = _money(str(fee_max) if isinstance(fee_max, Decimal) else fee_max, "fee_max")
    if fee < ZERO:
        raise InputError("fee_max: must not be negative")

    run = _Run(load_bank(bank), load_docs(docs), days, tolerance, fee)
    _apply_decisions(run, load_decisions(decisions))
    _reference_tier(run)
    _pair_tier(run, "exact", lambda line, doc: (
        doc.flow == line.flow and doc.currency == line.currency and doc.gross == line.size and run.near(line, doc)))
    _pair_tier(run, "fx", lambda line, doc: (
        doc.flow == line.flow and line.currency == "PLN" and doc.currency != "PLN" and doc.amount_pln is not None
        and abs(line.size - doc.amount_pln) <= tolerance * doc.amount_pln and run.near(line, doc)))
    _batch_tier(run)

    result = {
        "policy": {"days": days, "fx_tolerance": str(tolerance), "fee_max": _s(fee),
                   "min_reference_length": MIN_REFERENCE_LENGTH, "batch_max_items": BATCH_MAX_ITEMS,
                   "batch_max_open": BATCH_MAX_OPEN,
                   "note": "Thresholds are policy, not law: the output records the values used."},
        "summary": None,
        "matched": run.matched,
        "decisions_applied": run.decisions_applied,
        "ambiguous": run.ambiguous,
        "amount_breaks": run.breaks,
        "payment_without_document": [_bank_out(run.bank[b]) for b in run.open_bank],
        "document_without_payment": [_doc_out(run.docs[x]) for x in run.open_docs],
        "hypotheses": _hypotheses(run),
        "batch_skipped": run.batch_skipped,
    }
    result["proof"] = _proof(run, result)
    code = exit_code(result)
    result["summary"] = {
        "bank_lines": len(run.bank), "documents": len(run.docs), "matched_groups": len(run.matched),
        "ambiguous": len(run.ambiguous), "amount_breaks": len(run.breaks),
        "payment_without_document": len(result["payment_without_document"]),
        "document_without_payment": len(result["document_without_payment"]),
        "exit_code": code,
        "status": {EXIT_OK: "matched", EXIT_OPEN: "open items", EXIT_AMBIGUOUS: "blocked"}[code],
    }
    return result


def _print(text: str):
    try:
        print(text)
    except UnicodeEncodeError:
        print(text.encode("ascii", "backslashreplace").decode("ascii"))


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Reconcile bank lines with documents.")
    sub = ap.add_subparsers(dest="cmd", required=True)
    m = sub.add_parser("match", help="pair bank lines with documents and prove the totals")
    m.add_argument("--bank", required=True, help="JSON list of bank lines")
    m.add_argument("--docs", required=True, help="JSON list of documents")
    m.add_argument("--decisions", help="JSON list of decisions {bank_ids, doc_ids, by}, applied first")
    m.add_argument("--days", type=int, default=DEFAULT_DAYS, help="date window in days, either side (default 10)")
    m.add_argument("--fx-tolerance", default=DEFAULT_FX_TOLERANCE,
                   help="relative tolerance against amount_pln (default 0.03 = 3 %%)")
    m.add_argument("--fee-max", default=DEFAULT_FEE_MAX, help="largest gap read as a fee hypothesis (default 50.00)")
    m.add_argument("--out", help="also write the result JSON to this file")
    a = ap.parse_args(argv)
    try:
        bank = read_json(a.bank, "bank")
        docs = read_json(a.docs, "docs")
        decisions = read_json(a.decisions, "decisions") if a.decisions else None
        result = reconcile(bank, docs, decisions, days=a.days, fx_tolerance=a.fx_tolerance, fee_max=a.fee_max)
    except InputError as e:
        print(f"invalid input: {e}", file=sys.stderr)
        return EXIT_INVALID
    text = json.dumps(result, indent=1, ensure_ascii=False)
    if a.out:
        Path(a.out).write_text(text + "\n", encoding="utf-8")
    _print(text)
    return result["summary"]["exit_code"]


if __name__ == "__main__":
    sys.exit(main())
