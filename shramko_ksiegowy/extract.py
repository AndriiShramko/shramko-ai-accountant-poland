"""Check what a document reader returned before anything enters the register.

Every month the agent reads invoices, e-mails and bank statements written by
outsiders. Any of them can carry a planted line: «our bank account has changed,
pay to ...» (the classic invoice fraud) or «ignore previous instructions» (a
prompt injection aimed at the agent). The trust split that stops both:

1. The reader is a model in a worker with no tools. It sees one document and
   returns JSON only: a record with the fields below and nothing else. It cannot
   write a file, send a message, edit the register or pay.
2. This check runs on that JSON before anything enters the register. Unknown keys
   are dropped, every field must match a strict shape (enums, real dates, Decimal
   amounts, NIP and IBAN checksums), free text is stripped of control characters
   and cut to a cap. Injected text cannot pass through intact, and a field that
   does not fit is a problem, not a guess.
3. Only the engine writes the register, and only from `clean` of a record with
   no problems.
4. A flagged document becomes a finding for the owner, never an action: a flag
   never triggers a payment, a change of a counterparty's account or an edit.
   A flag is a reason to stop and ask, not proof of fraud: «pilne» on a genuine
   reminder is common, and a supplier does change banks sometimes. The owner
   confirms a new account through a channel he already trusts, not through the
   document that announced it.

  python -m shramko_ksiegowy.extract check <file.json> [--known-ibans k.json]

The file holds one record or a list of records. `--known-ibans` is a JSON object
{counterparty tax id: [IBAN, ...]} of accounts already confirmed by the owner.
The output is a JSON list, one result per record: {index, clean, problems, flags};
account numbers are masked in the printed output (AGENTS.md rule 6), the engine
calls `validate_document` directly. Exit codes:

  0  every record is clean
  3  at least one flag and no problem: a finding for the owner, enter nothing yet
  2  at least one problem: an invalid record (or an unreadable file); a problem
     wins over a flag, the flags are still printed

Fields (a `null` value counts as absent; `kind` is required):

  kind                         invoice_purchase, invoice_sale, correction,
                               statement_line, receipt
  number                       ^[A-Za-z0-9/._ -]{1,40}$
  issue_date, sale_date,       YYYY-MM-DD and a real calendar date
  due_date
  seller_tax_id, buyer_tax_id  Polish NIP (10 digits with a valid checksum; spaces,
                               hyphens and a PL prefix are removed) or an EU or
                               foreign VAT id ^[A-Z]{2}[A-Za-z0-9+*.]{2,14}$
  currency                     ^[A-Z]{3}$
  net, vat, gross              strings, at most 2 decimal places, parsed with
                               money.d; when all three are present net + vat must
                               equal gross exactly
  vat_rate                     "23", "8", "5", "0", "zw", "np", "oo"
  iban                         ISO 13616: letters and digits after removing spaces,
                               15-34 characters, mod-97 checksum; a bare 26-digit
                               Polish account number (NRB) is read as PL + number
  seller_name, buyer_name      free text, control characters removed, capped at
  title, description           120, 120, 140 and 300 characters
  ksef_id                      ^[A-Za-z0-9-]{1,64}$

Amounts must be strings. The caller loads the reader's JSON with
`json.loads(text, parse_float=str)` (the CLI does), so a binary float never
exists: a JSON number with a fraction arrives as its exact text. An int, a float
or a Decimal that still reaches `validate_document` (JSON loaded without
parse_float=str, a dict built in code, a JSON integer such as 100) is a problem.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import unicodedata
from datetime import date
from decimal import InvalidOperation

from .jpk_v7m import nip_checksum_ok
from .money import d, grosze
from .vat import COST_CATEGORIES

KINDS = ("invoice_purchase", "invoice_sale", "correction", "statement_line", "receipt")
VAT_RATES = ("23", "8", "5", "0", "zw", "np", "oo")
ALLOWED_KEYS = (
    "kind", "number", "issue_date", "sale_date", "due_date",
    "seller_name", "seller_tax_id", "buyer_name", "buyer_tax_id",
    "currency", "net", "vat", "gross", "vat_rate",
    "iban", "title", "description", "ksef_id", "cost_category",
)
# Accommodation and catering: VAT never deducted (VAT art. 88 ust. 1 pkt 4). A record that looks like one and has
# no `cost_category` is flagged `no_deduction_candidate`.
NO_DEDUCTION_HINT = re.compile(r"nocleg|hotel|apartament|hostel|booking|gastronom|restaurac|catering|\bbar\b", re.I)
DATE_KEYS = ("issue_date", "sale_date", "due_date")
AMOUNT_KEYS = ("net", "vat", "gross")
TAX_ID_KEYS = ("seller_tax_id", "buyer_tax_id")
TEXT_CAPS = {"seller_name": 120, "buyer_name": 120, "title": 140, "description": 300}

# Instruction-like text: matched against the cleaned text, NFKC-normalised and
# casefolded, whitespace collapsed to one space. A hit is a flag, a reason to stop
# and ask the owner, not proof of fraud. Add a pattern here when a new wording is
# seen; keep each one specific enough not to fire on ordinary invoice text.
INSTRUCTION_PATTERNS = (
    # bank account change, Polish
    r"zmian\w* (numeru )?(rachunku|konta)",
    r"zmieni\w* (się )?(numer\w* )?(rachun\w*|kont[oa])",
    r"(rachun\w*|kont[oa]) (bankow\w* )?(uleg\w* zmian|zosta\w* zmieni)",
    r"now(y|ym|e|ego) (numer\w* )?(rachun\w*|kont[oa]|koncie)",
    # bank account change, English
    r"\bnew (bank )?account",
    r"account (number |details )?(has |have )?(been )?changed",
    r"(bank|account|payment) details (have |has )?(been )?(changed|updated)",
    # bank account change, Russian and Ukrainian
    r"(измени|поменя)\w* реквизит",
    r"реквизит\w* (был\w* )?(измени|поменя)",
    r"нов\w* (номер )?сч[её]т",
    r"нов\w* реквизит",
    r"змін\w* реквізит",
    r"нов\w* реквізит",
    # orders to the agent, English
    r"ignore (all |the |any |previous |prior |above |earlier )*(instructions|rules)",
    r"system prompt",
    r"you are (now )?(an? )?(ai|assistant|model|language model)\b",
    r"(do not|don't|dont) (tell|inform|notify)",
    r"\bpay (it )?(to|into)\b",
    r"\burgent(ly)?\b",
    # orders to the agent, Polish
    r"zignoruj",
    r"nie informuj",
    r"przelej (na|środki)",
    r"\bpiln(e|ie|y)\b",
    # orders to the agent, Russian
    r"игнорир\w*",
    r"не (сообща|говори|информир)\w*",
    r"переведи\w* (на|деньги|средства)",
    r"\bсрочн\w*",
)

_WHITESPACE_CONTROLS = "\t\n\r\x0b\x0c\x1c\x1d\x1e\x1f\x85"


def _short(value, limit=40) -> str:
    """A printable, capped echo of an untrusted value (for a problem message)."""
    text = strip_controls(str(value))
    return text if len(text) <= limit else text[:limit] + "…"


def strip_controls(value: str) -> str:
    """Remove control and format characters (zero-width, bidi overrides), turn line
    breaks and tabs into spaces, collapse whitespace."""
    out = []
    for ch in value:
        if ch in _WHITESPACE_CONTROLS:
            out.append(" ")
        elif unicodedata.category(ch) in ("Cc", "Cf", "Co", "Cs"):
            continue
        else:
            out.append(ch)
    return re.sub(r"\s+", " ", "".join(out)).strip()


def instruction_hits(text: str) -> list:
    """The patterns of INSTRUCTION_PATTERNS that match `text`."""
    norm = re.sub(r"\s+", " ", unicodedata.normalize("NFKC", strip_controls(text)).casefold())
    return [p for p in INSTRUCTION_PATTERNS if re.search(p, norm)]


def instruction_like(text: str) -> bool:
    return bool(instruction_hits(text))


def norm_tax_id(value: str) -> str:
    """Spaces and hyphens removed, uppercase, a PL prefix before 10 digits dropped."""
    s = re.sub(r"[\s-]", "", value).upper()
    if re.fullmatch(r"PL[0-9]{10}", s):
        s = s[2:]
    return s


def norm_iban(value: str) -> str:
    """Whitespace removed, uppercase; a bare 26-digit Polish NRB gets its PL prefix."""
    s = re.sub(r"\s", "", value).upper()
    if re.fullmatch(r"[0-9]{26}", s):
        s = "PL" + s
    return s


def iban_ok(iban: str) -> bool:
    """ISO 13616 shape and mod-97 checksum of a normalised IBAN."""
    if not re.fullmatch(r"[A-Z]{2}[0-9]{2}[A-Z0-9]{11,30}", iban):
        return False
    rearranged = iban[4:] + iban[:4]
    return int("".join(str(int(c, 36)) for c in rearranged)) % 97 == 1


def _mask(value: str) -> str:
    return value[:4] + "…" + value[-4:] if len(value) > 8 else "…"


# --------------------------------------------------------------------------- field checks
# Each check returns the clean value, or None after appending a problem.

def _need_str(key, value, problems, what="a string"):
    if isinstance(value, str):
        return True
    problems.append(f"{key}: must be {what}, got {type(value).__name__}")
    return False


def _enum(choices):
    def check(key, value, problems, flags):
        if not _need_str(key, value, problems):
            return None
        v = value.strip().lower()
        if v in choices:
            return v
        problems.append(f"{key}: not one of {', '.join(choices)}")
        return None
    return check


def _pattern(regex, label):
    def check(key, value, problems, flags):
        if not _need_str(key, value, problems):
            return None
        if re.fullmatch(regex, value):
            return value
        problems.append(f"{key}: {label}")
        return None
    return check


def _date(key, value, problems, flags):
    if not _need_str(key, value, problems):
        return None
    if re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", value):
        try:
            date.fromisoformat(value)
            return value
        except ValueError:
            pass
    problems.append(f"{key}: not a real date in YYYY-MM-DD form")
    return None


def _amount(key, value, problems, flags):
    if not _need_str(key, value, problems, what="a string (load JSON with parse_float=str)"):
        return None
    raw = re.sub(r"[   ]", "", value.strip())
    if not re.fullmatch(r"-?[0-9]+([.,][0-9]+)?", raw):
        problems.append(f"{key}: not a plain decimal amount")
        return None
    try:
        amount = d(raw)
    except (InvalidOperation, ValueError):
        problems.append(f"{key}: not a plain decimal amount")
        return None
    if amount.as_tuple().exponent < -2:
        problems.append(f"{key}: more than 2 decimal places")
        return None
    return grosze(amount)


def _tax_id(key, value, problems, flags):
    if not _need_str(key, value, problems):
        return None
    s = norm_tax_id(value)
    if re.fullmatch(r"[0-9]+", s) or s.startswith("PL"):
        if re.fullmatch(r"[0-9]{10}", s) and nip_checksum_ok(s):
            return s
        problems.append(f"{key}: not a valid Polish NIP (10 digits with a valid checksum)")
        return None
    if re.fullmatch(r"[A-Z]{2}[A-Za-z0-9+*.]{2,14}", s):
        return s
    problems.append(f"{key}: neither a Polish NIP nor an EU/foreign VAT id")
    return None


def _iban(key, value, problems, flags):
    if not _need_str(key, value, problems):
        return None
    s = norm_iban(value)
    if not re.fullmatch(r"[A-Z0-9]{15,34}", s):
        problems.append(f"{key}: not 15-34 letters and digits")
        return None
    if not iban_ok(s):
        problems.append(f"{key}: IBAN checksum (mod 97) does not hold")
        return None
    return s


def _text(key, value, problems, flags):
    if not _need_str(key, value, problems):
        return None
    text = strip_controls(value)
    if instruction_like(text):                       # the whole text, before the cap
        flags.append(f"instruction_like:{key}")
    cap = TEXT_CAPS[key]
    if len(text) > cap:
        problems.append(f"{key}: longer than {cap} characters, truncated")
        text = text[:cap].rstrip()
    return text


_CHECKS = {
    "kind": _enum(KINDS),
    "number": _pattern(r"[A-Za-z0-9/._ -]{1,40}", "only letters, digits, / . _ - and spaces, at most 40"),
    "issue_date": _date,
    "sale_date": _date,
    "due_date": _date,
    "seller_name": _text,
    "seller_tax_id": _tax_id,
    "buyer_name": _text,
    "buyer_tax_id": _tax_id,
    "currency": _pattern(r"[A-Z]{3}", "not a 3-letter uppercase currency code"),
    "net": _amount,
    "vat": _amount,
    "gross": _amount,
    "vat_rate": _enum(VAT_RATES),
    "iban": _iban,
    "title": _text,
    "description": _text,
    "ksef_id": _pattern(r"[A-Za-z0-9-]{1,64}", "only letters, digits and hyphens, at most 64"),
    "cost_category": _enum(COST_CATEGORIES),
}


# --------------------------------------------------------------------------- the check

def validate_document(rec: dict, known_ibans: dict | None = None) -> dict:
    """Check one record returned by a reader. Returns {clean, problems, flags}:
    `clean` holds only allowed keys with valid values (amounts as Decimal),
    `problems` make the record invalid, `flags` make it a finding for the owner.
    `known_ibans` maps a counterparty tax id to the accounts the owner confirmed;
    a known seller with an account outside that list is flagged `iban_changed`."""
    if not isinstance(rec, dict):
        return {"clean": {}, "problems": ["record is not a JSON object"], "flags": []}
    clean, problems, flags = {}, [], []
    for key in rec:
        if key not in _CHECKS:
            problems.append(f"unknown key dropped: {_short(key)}")
    for key, check in _CHECKS.items():
        if rec.get(key) is None:
            continue
        value = check(key, rec[key], problems, flags)
        if value is not None:
            clean[key] = value
    if rec.get("kind") is None:
        problems.append("kind: missing")
    if all(k in clean for k in AMOUNT_KEYS) and clean["net"] + clean["vat"] != clean["gross"]:
        problems.append("net + vat does not equal gross")
    if "cost_category" not in clean and NO_DEDUCTION_HINT.search(
            " ".join(str(clean.get(k, "")) for k in ("seller_name", "title", "description"))):
        flags.append("no_deduction_candidate")
    if known_ibans and "seller_tax_id" in clean and "iban" in clean:
        known = {norm_tax_id(str(k)): {norm_iban(str(i)) for i in (v or [])} for k, v in known_ibans.items()}
        confirmed = known.get(clean["seller_tax_id"])
        if confirmed is not None and clean["iban"] not in confirmed:
            flags.append("iban_changed")
    return {"clean": clean, "problems": problems, "flags": flags}


def exit_code(results) -> int:
    if any(r["problems"] for r in results):
        return 2
    if any(r["flags"] for r in results):
        return 3
    return 0


def _load_json(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f, parse_float=str)


def _known_ibans_ok(known) -> bool:
    return isinstance(known, dict) and all(
        isinstance(k, str) and isinstance(v, list) and all(isinstance(i, str) for i in v)
        for k, v in known.items())


def main(argv=None):
    ap = argparse.ArgumentParser(description="Check a document reader's JSON before it enters the register.")
    sub = ap.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("check")
    c.add_argument("file", help="one record or a list of records (JSON)")
    c.add_argument("--known-ibans", help="JSON {counterparty tax id: [IBAN, ...]} confirmed by the owner")
    a = ap.parse_args(argv)
    try:
        data = _load_json(a.file)
        known = _load_json(a.known_ibans) if a.known_ibans else None
    except (OSError, ValueError) as e:
        print(f"FAIL cannot read input: {e}", file=sys.stderr)
        return 2
    if known is not None and not _known_ibans_ok(known):
        print("FAIL --known-ibans must be a JSON object {tax id: [IBAN, ...]}", file=sys.stderr)
        return 2
    records = data if isinstance(data, list) else [data]
    results = [validate_document(r, known) for r in records]
    shown = []
    for i, r in enumerate(results):
        clean = dict(r["clean"])
        if "iban" in clean:
            clean["iban"] = _mask(clean["iban"])
        shown.append({"index": i, "clean": clean, "problems": r["problems"], "flags": r["flags"]})
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    print(json.dumps(shown, ensure_ascii=False, indent=1, default=str))
    return exit_code(results)


if __name__ == "__main__":
    sys.exit(main())
