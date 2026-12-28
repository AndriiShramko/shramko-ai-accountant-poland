"""Privacy gate: block commits, pushes and pull requests that would leak personal data.

In every mode:
  * secrets: API keys, OAuth/GitHub tokens, private keys, KSeF tokens, JWTs;
  * numbers of people and firms: PESEL, NIP and IBAN of any country (by checksum),
    payment cards (Luhn), KSeF numbers (they carry a NIP), phones;
  * e-mail addresses, folders of a user, characters nobody can see;
  * a PRIVATE DENYLIST of words (names, clients, addresses, amounts) that lives
    OUTSIDE the repository: path in env SHRAMKO_PRIVACY_DENYLIST (one term per
    line, '#' comments). The list itself is never committed.
Strict, for what a pull request adds (--added, --text): also any long number, invoice
numbers, amounts with grosze, addresses, firm names with their legal form, names next
to a word like "nabywca", and files a program cannot read. --added also reads the message
of every commit, merge commits, and the numbers in the name and e-mail of the author.
It warns, without blocking, about a story of the owner in a lessons.md of the skills.

Free: values in scripts/privacy_allowlist.txt (public facts, e.g. the author's contact
e-mail), figures of the rulebook, and what is plainly invented (123456789, "Example
Sp. z o.o.", "ul. Testowa 1"). What the scan cannot see: docs/privacy-model.md.

Usage:
  python scripts/privacy_scan.py            # staged changes (pre-commit)
  python scripts/privacy_scan.py --all      # every tracked file (pre-push)
  python scripts/privacy_scan.py --added origin/main [--head COMMIT]
                                            # strict: lines added since that commit, in the
                                            # last version and in every commit on the way
  python scripts/privacy_scan.py --text pr.txt
                                            # strict: a text outside git (title, description,
                                            # commit messages of a pull request)
  ... --no-denylist                         # public CI: a runner never holds the private
                                            # list; it is not opened, and the output says so
`python -I` where a stranger's files lie around: without it Python takes a module of the
same name from the folder of the script before its own.
Exit code 0 = clean, 1 = findings, 2 = the check could not run. A value is never printed:
only its class, the file and the line.
"""
import argparse
import html
import os
import re
import subprocess
import sys
import unicodedata
from bisect import bisect_right
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ALLOW = Path(__file__).resolve().parent / "privacy_allowlist.txt"      # beside the scanner that runs, also when it is a copy
SHARE = "https://skills.flyreelstudio.eu/share"

SECRET_PATTERNS = {
    "github token": r"\b(gh[pousr]_[A-Za-z0-9]{30,}|github_pat_[A-Za-z0-9_]{40,})\b",
    "anthropic/openai key": r"\bsk-(ant-)?[A-Za-z0-9_\-]{20,}\b",
    "aws key": r"\bAKIA[0-9A-Z]{16}\b",
    "google api key": r"\bAIza[0-9A-Za-z_\-]{35}\b",
    "private key": r"-----BEGIN [A-Z ]*PRIVATE KEY-----",
    "jwt": r"\beyJ[A-Za-z0-9_\-]{10,}\.[A-Za-z0-9_\-]{10,}\.[A-Za-z0-9_\-]{10,}\b",
    "telegram bot token": r"\b\d{8,10}:AA[A-Za-z0-9_\-]{30,}\b",
    "assignment of secret": r"(?i)\b(password|passwd|secret|api[_-]?key|token)\s*[:=]\s*['\"][^'\"\s]{8,}['\"]",
}

# What a person does about a finding. Every other class: "replace it with an invented round example".
ADVICE = {
    **dict.fromkeys(SECRET_PATTERNS, "remove it and revoke it at the service that issued it"),
    "e-mail address": "write name@example.com",
    "phone number": "write +48 000 000 000",
    "home folder path": "write C:\\Users\\you or ~",
    "hidden characters": "type the line again as plain text",
    "invoice number": "write an invented one with the word TEST, e.g. FV/TEST/1",
    "amount with grosze": "write a round one, e.g. 1000.00",
    "address": "write an invented one, e.g. ul. Testowa 1, 00-001 Warszawa",
    "firm name": "write an invented one, e.g. Example Sp. z o.o.",
    "name of a person": "write Jan Testowy or leave the name out",
    "file that is not text": "a program cannot check it: leave it out, or a maintainer looks at it by eye",
}

STORY = "a dated story of the owner in a public lesson"
ADVICE[STORY] = "keep the general rule here and move the story to the owner's private notes (.claude/skills/ksiegowy/SKILL.md, Files)"
AUTHOR = "author of commit"
ADVICE_AUTHOR = "take it out of `git config user.name` and `user.email`, then make the commit again"
NUMBERS = {"PESEL", "NIP", "PL account number", "account number (IBAN)", "card number (Luhn)", "KSeF number", "phone number"}


def _digits(s):
    return [int(c) for c in s if c.isdigit()]


def pesel_ok(s):
    d = _digits(s)
    if len(d) != 11:
        return False
    w = [1, 3, 7, 9, 1, 3, 7, 9, 1, 3]
    return (10 - sum(a * b for a, b in zip(w, d)) % 10) % 10 == d[10]


def nip_ok(s):
    d = _digits(s)
    if len(d) != 10:
        return False
    w = [6, 5, 7, 2, 3, 4, 5, 6, 7]
    c = sum(a * b for a, b in zip(w, d)) % 11
    return c != 10 and c == d[9]


def luhn_ok(s):
    d = _digits(s)
    if not 13 <= len(d) <= 19:
        return False
    total = 0
    for i, n in enumerate(reversed(d)):
        if i % 2:
            n *= 2
            if n > 9:
                n -= 9
        total += n
    return total % 10 == 0


def iban_ok(s):
    """The checksum of ISO 13616, for any country."""
    s = re.sub(r"[^0-9A-Za-z]", "", s).upper()
    return int("".join(str(int(c, 36)) for c in s[4:] + s[:4])) % 97 == 1


def iban_pl_ok(s):
    d = "".join(c for c in s if c.isdigit())
    return len(d) == 26 and iban_ok("PL" + d)


# ---------------- patterns ----------------
# Numbers, phones, amounts and invisible characters: the same classes as in the form where people send a finding, by the same author.

UP, LOW = "A-ZĄĆĘŁŃÓŚŹŻ", "a-ząćęłńóśźż"
IBAN_LENGTH = {
    "AD": 24, "AE": 23, "AL": 28, "AT": 20, "AZ": 28, "BA": 20, "BE": 16, "BG": 22, "BH": 22, "BR": 29, "BY": 28, "CH": 21,
    "CR": 22, "CY": 28, "CZ": 24, "DE": 22, "DK": 18, "DO": 28, "EE": 20, "EG": 29, "ES": 24, "FI": 18, "FO": 18, "FR": 27,
    "GB": 22, "GE": 22, "GI": 23, "GL": 18, "GR": 27, "GT": 28, "HR": 21, "HU": 28, "IE": 22, "IL": 23, "IQ": 23, "IS": 26,
    "IT": 27, "JO": 30, "KW": 30, "KZ": 20, "LB": 28, "LC": 32, "LI": 21, "LT": 20, "LU": 20, "LV": 21, "MC": 27, "MD": 24,
    "ME": 22, "MK": 19, "MT": 31, "MU": 30, "NL": 18, "NO": 15, "PK": 24, "PL": 28, "PS": 29, "PT": 25, "QA": 29, "RO": 24,
    "RS": 22, "SA": 24, "SC": 31, "SE": 24, "SI": 19, "SK": 24, "SM": 27, "TN": 24, "TR": 26, "UA": 29, "VA": 22, "VG": 24, "XK": 20}
R_IBAN = re.compile(r"(?i)(?<![A-Z0-9])(?:%s)(?![A-Z0-9])" % "|".join(
    rf"{c}[ -]?\d\d(?:[ -]?[A-Z0-9]){{{n - 4}}}" for c, n in IBAN_LENGTH.items()))
R_NRB = re.compile(r"(?<!\d)\d\d(?:[ -]?\d{4}){6}(?!\d)")
R_KSEF = re.compile(r"(?i)(?<!\d)(\d{10})-20\d{6}-[0-9A-F]{6}-?[0-9A-F]{6}(?:-[0-9A-F]{2})?(?![0-9A-F])")
R_KSEF_TAIL = re.compile(r"(?i)(?<!\d)20\d{6}-[0-9A-F]{6}-?[0-9A-F]{6}-[0-9A-F]{2}(?![0-9A-F])")
SEP = r"(?:[ ./_\u00b7|*-]|,(?! )){1,7}"                          # also cells of a table and **bold** parts; "100, 103, 12" is a list
R_NIP = re.compile(rf"(?<!\d)(?:\d{{10}}|\d{{3}}{SEP}\d{{3}}{SEP}\d\d{SEP}\d\d|\d{{3}}{SEP}\d\d{SEP}\d\d{SEP}\d{{3}})(?!\d)")
R_PESEL = re.compile(rf"(?<!\d)\d{{6}}(?:{SEP})?\d{{5}}(?!\d)")
R_RUN = re.compile(r"(?<!\d)\d[\d -]{8,40}\d(?!\d)")          # any other grouping of the same numbers
R_RUN_WIDE = re.compile(rf"(?<![\d.,])\d{{2,9}}(?:{SEP}\d{{2,9}}){{1,8}}(?![.,]?\d)")
R_CUT = re.compile(r"(?<![\d.,/-])\d{1,10} \d{1,10}(?![.,/-]?\d)")            # a number cut by the end of a line, see _TwoLines
R_CUT_NAMED = re.compile(r"(?i)\b(?:NIP|PESEL)\b\D{0,12}\d{1,9}(?: \d{1,9}){1,2}(?![.,/-]?\d)")   # ... twice, behind its name
R_MARGIN = re.compile(r"^ ?(?:(?:[>#*+|-]|//|--) ?){0,4}")                      # what stands before the text of a line: a quote, a comment, a list

CUR = r"(?:zł(?:ot\w*)?\b|zl\b|pln\b|eur(?:o|os)?\b|€|usd\b|\$|£|gbp\b|czk\b|uah\b|грн\b|₴|злот\w*|зл\b|гривен\w*|гривн\w*|євро\b|евро\b)"
NUM = r"(?:\d{1,3}(?:[ .,']\d{3}){1,4}|\d+)"                      # {1,4}: a long hostile text must not take minutes
R_PHONES = (
    re.compile(r"(?<![\w+])(?:\+ ?|00 ?(?=48))\d(?:[ ().-]{0,2}\d){8,14}(?!\d)"),
    re.compile(r"(?i)\b(?:tel|telefon\w*|phone|mobile|mob|kom|kom[oó]rk\w*|whatsapp|viber|тел|телефон\w*|моб\w*)\b[^\w\n]{0,3}"
               r"(?:(?:nr|no|number|numer|номер)\b[^\w\n]{0,3})?\+?\d(?:[ ().-]{0,2}\d){6,14}"),
    re.compile(rf"(?i)(?<![\d.,-])(?<!\d )\d{{3}}([ .-])\d{{3}}\1\d{{3}}(?![ .,-]?\d| ?{CUR})"),
    re.compile(r"(?<!\d)(?:\(0?\d\d\)|0?\d\d)[ -]\d{3}[ -]\d\d[ -]\d\d(?![ -]?\d)"),
    re.compile(r"(?<!\d)(?<!\d[ -])\d{3}[ -]\d\d[ -]\d\d[ -]\d\d(?![ -]?\d)"),
)
R_EMAIL = re.compile(r"(?<![\w.+-])[\w.+-]+@[\w-]+(?:\.[\w-]+)*\.[^\W\d_]{2,}")
R_EMAIL_FREE = re.compile(r"(?i)^(?:git|no-?reply)@|@(?:[\w-]+\.)*(?:example(?:\.[a-z]+)*|test|invalid|localhost)$|@users\.noreply\.github\.com$")
R_EMAIL_HIDDEN = (                                             # strict only: ways to write around the check above
    re.compile(r"(?i)(?<![\w.+-])[\w.+-]+ ?[\[({<] ?(?:at|@|małpa|malpa) ?[\])}>] ?[\w-]+"),
    re.compile(r"(?i)(?<![\w.+-])[\w.+-]+(?: @ ?| ?@ )[\w-]+(?: ?\. ?[\w-]+)* ?\. ?(?:pl|com|eu|net|org|info|biz|de|uk|ua|io|dev|app)\b"),
)
R_HOME = re.compile(r"(?<![\w.~-])(?:(?i:[a-z]:[\\/]{1,4}users)|(?:/mnt)?(?:/[a-z])?/{1,2}(?:Users|home))[\\/]{1,4}([^\W_][\w.-]*)")
HOME_FREE = {"user", "username", "you", "yourname", "name", "runner", "runneradmin", "public", "default", "example"}
BLANK = "\u115f\u1160\u3164\uffa0\u2800\u17b4\u17b5\u034f\u180b\u180c\u180d\u180f"    # letters and marks that leave no trace

HARMLESS = (                                                   # long digits that are nobody's number
    re.compile(r"(?i)(?<![0-9A-Z])(?=[0-9]*[A-F])[0-9A-F]{32,}(?![0-9A-Z])"),                             # MD5, SHA-1, SHA-256
    re.compile(r"(?i)(?<![0-9A-Z])[0-9A-F]{8}(?:-[0-9A-F]{4}){3}-[0-9A-F]{12}(?![0-9A-Z])"),              # UUID
    re.compile(r"W(?:DU|MP)\d{11}(?!\d)|(?<=/)[DM]20\d{11}(?=\.pdf)|(?<![A-Z0-9])[LC]_?20\d{7}(?!\d)|[?&]t=\d{13}(?!\d)"),   # acts in ISAP, Dziennik Ustaw, EUR-Lex; a stamp of zus.pl
    re.compile(r"\bgithub\.com(?:/(?![\w.-]*\d{8})[\w.-]{1,100}){2}/(?:actions/(?:runs|jobs|artifacts)/\d{6,15}(?:/(?:jobs?|artifacts)/\d{6,15})?"
               r"|runs/\d{6,15}|(?:issues|pull|discussions)/\d{1,6}(?:/\w{1,20})?#(?:issuecomment-|discussioncomment-|discussion_r|pullrequestreview-)\d{6,15})(?!\d)"),   # ids in links to GitHub
)
R_DAY = re.compile(r"(?<!\d)(?:19|20)\d\d-(?:0[1-9]|1[0-2])-(?:0[1-9]|[12]\d|3[01])(?!\d)")
HARMLESS_STRICT = (
    re.compile(r"(?<!\d)20\d\d(?:0[1-9]|1[0-2])(?:0[1-9]|[12]\d|3[01])[T_-]?(?:[01]\d|2[0-3])[0-5]\d(?:[0-5]\d)?(?!\d)"),   # 20261228143000
    re.compile(r"(?<!\d)(?:(?:19|20)\d\d[-./](?:0?[1-9]|1[0-2])(?:[-./](?:0?[1-9]|[12]\d|3[01]))?|(?:0?[1-9]|[12]\d|3[01])[-./](?:0?[1-9]|1[0-2])[-./](?:19|20)\d\d)(?!\d)"),
    re.compile(r"(?<!\d)(?:19|20)\d\d(?!\d)"),                 # a year
    re.compile(r"(?<![\d.])\d{1,3}(?:\.\d{1,3}){2,3}(?![\d.]*\d)"),   # a version, an IP address
    re.compile(r"(?<![\d.,])\d+[.,]\d+(?![.,]?\d)"),           # a decimal that no check of amounts took
    re.compile(r"(?<!\d)\d{1,3}(?:[ .,_]000)+(?!\d)|(?<!\d)[1-9]\d?0{2,}(?!\d)"),    # round sums
)
R_LONG = re.compile(r"(?<!\d)\d{9,}(?!\d)")
R_CLUSTER = re.compile(r"(?<!\d)\d{2,}(?:[ .-]\d{2,})+(?!\d)")
R_INVOICE = (
    re.compile(r"(?i)\b(?:faktur\w*|f-r\w+|fv|rachun\w+|paragon\w*|invoices?|receipt)\b[^\w\n]{0,4}"
               r"(?:(?:nr|no|numer|number|num|vat|korekt\w+|proforma|sprzedaży|kosztowa)\b[^\w\n]{0,4}){0,3}([\w-]*\d[\w/-]*)"),
    re.compile(r"\b((?:FV[ASK]?|FS|FKOR|INV)[/ _-]?\d\w*(?:[/_-]\w+)+)"),
)
R_AMOUNTS = (
    re.compile(rf"(?i)(?<![\d.,])({NUM})[.,](\d\d)(?!\d) ?{CUR}"),
    re.compile(rf"(?i){CUR} ?({NUM})[.,](\d\d)(?![.,]?\d)"),
    re.compile(r"(?<![\d.,])(\d{1,3}(?:[ .]\d{3}){1,4}),(\d\d)(?![.,]?\d)"),
    re.compile(r"(?<![\d.,])(\d{1,3}(?:[ ,]\d{3}){1,4})\.(\d\d)(?![.,]?\d)"),
    re.compile(r"(?<![\d.,])(?!(?:19|20)\d\d[.,](?:0[1-9]|1[0-2])(?!\d))(\d{4,})[.,](\d\d)(?![.,]?\d)"),
    re.compile(rf"(?i)(?<![\d.,])({NUM}) ?(?:zł|zl|pln|зл\w*) ?(?:i |і |и )?(\d\d?) ?(?:gr\b|gros\w*|гр\b|грош\w*)"),
    re.compile(rf"(?i)\b(?:netto|brutto|kwot\w*|razem|suma|zapłaty|net|gross|amount|total)\b[^\w\n]{{1,4}}({NUM})[.,](\d\d)(?![.,]?\d| ?%)"),
)
R_PER_UNIT = re.compile(r"(?i) ?(?:/|za|per|a) ?(?:1 ?)?(?:km|kilometr|kwh|godz|h\b|hour)")
R_POSTAL = re.compile(rf"(?<![\d-])\d\d-\d{{3}}(?![\d-])[ ,]{{1,3}}[{UP}][\w-]+")
R_STREET = re.compile(rf"(?<!\w)(?:(?i:ul|al|os|pl)\.|(?i:ulica|ulicy|aleja|alei|aleje|osiedle|plac)\b) ?(?:[^\W\d_][\w.-]* ){{0,3}}[{UP}0-9][\w.-]* \d{{1,4}}[a-zA-Z]?\b")
R_HOUSE = re.compile(rf"(?<![\w.])[{UP}][{LOW}]{{2,}}(?: [{UP}][{LOW}]+)* \d{{1,4}} ?[a-zA-Z]?(?:/\d{{1,4}})?(?=[\s,;\"'}}])")
R_FORM = re.compile(r"(?<![\w.])(?:(?i:sp(?:\.|ółka) ?z ?o\. ?o\b\.?|sp\. ?[jkp]\.|s\.r\.o\.)|(?:P\. ?)?S\. ?A\.(?!\w)|S\. ?K\. ?A\.|S\.C\.|s\.c\.|GmbH\b|Ltd\b|LLC\b)")
WORD = rf"[\"„”“»«'(]?[{UP}\d][\w&.'-]*[\"”“»«']?"
R_FIRM_BEFORE = re.compile(rf"(?:{WORD}[ ,]{{1,2}}(?:(?:i|and|&|de) )?){{1,5}}$")
R_FIRM_AFTER = (
    re.compile(rf"(?<!\w)(?:F\.?H\.?U\.?|P\.?H\.?U\.?|P\.?P\.?H\.?U\.?)[: ]{{1,2}}({WORD}(?: {WORD}){{0,3}})"),
    re.compile(rf"(?<!\w)(?:JDG|[Ff]irma)[: ]{{1,2}}(\"?[{UP}][{LOW}]+ [{UP}][{LOW}]+(?:-[{UP}][{LOW}]+)?)"),
)
R_PERSON = re.compile(rf"(?<!\w)(?i:nabywc\w+|odbiorc\w+|sprzedawc\w+|wystawc\w+|kontrahen\w+|klient\w*|podatni\w+|pan|pani|pana|panu|imię i nazwisko|"
                      rf"buyer|seller|customer|client|payer|taxpayer|mr|mrs|ms)\b[^\w\n]{{1,4}}([{UP}][{LOW}]+ [{UP}][{LOW}]+(?:-[{UP}][{LOW}]+)?)")
# A name or an address that says itself that it is invented.
INVENTED = re.compile(r"(?i)fikcyjn|zmyślon|wymyślon|przyk[łl]ad|testow|\btest\b|\binvented|fictional|fictitious|made[- ]up|\bexample")
# Capitalised words that are nobody's name when a legal form or "JDG" stands next to them.
COMMON = {w.lower() for w in """A An The Every Each For From In Of Or And No Not If When Is Polish Polska Polski Spółka Spółki Company Firma Owner Client
    JDG VAT PIT CIT ZUS KSeF Accounting Accountant Guide Calendar Rulebook Sp Ltd""".split()}
R_TRAILER = re.compile(r"(?im)^((?:signed-off|co-authored|reviewed|acked|tested|reported|helped)-by: [^<\n]*)<[^<>\s]+>[ \t\r]*$")
R_SIGNED = re.compile(r"(?im)^((?:signed-off|co-authored)-by: )[^<\n]*<[^<>\s]+>[ \t\r]*$")


# ---------------- one text ----------------

def invisible(line):
    """A character nobody sees: zero width, direction marks, tags, control characters."""
    if line.isascii():
        return re.search(r"[\x00-\x08\x0b\x0e-\x1f\x7f]", line) is not None
    for i, c in enumerate(line):
        cat, before, after = unicodedata.category(c), line[i - 1:i], line[i + 1:i + 2]
        if c in "\t\f\r\u00ad":
            continue                                           # a soft hyphen comes along when text is copied from a page
        if c == "\u200d" and _picture(before) and _picture(after):
            continue                                           # one emoji made of several
        if c in "\ufe0e\ufe0f" and before.strip():
            continue                                           # an ordinary sign shown as an emoji
        if cat in ("Cc", "Cf", "Cs", "Co") or c in BLANK or "\ufe00" <= c <= "\ufe0f" or "\U000e0100" <= c <= "\U000e01ef":
            return True
    return False


def _picture(c):
    return c == "\ufe0f" or (c != "" and unicodedata.category(c) in ("So", "Sk", "Cn"))


def flat(line):
    """The line as the checks read it: entities opened, invisible characters gone, one kind of digits, dashes and spaces."""
    line = html.unescape(line) if "&" in line else line
    if not line.isascii():
        line = "".join(c for c in line if c == "\t" or c not in BLANK and unicodedata.category(c) not in ("Cc", "Cf", "Cs")
                       and not "\ufe00" <= c <= "\ufe0f")
        line = unicodedata.normalize("NFKC", line)
        line = "".join(str(unicodedata.digit(c)) if c.isdecimal() else c for c in line)
        line = re.sub("[\u2010-\u2015\u2212\ufe58\ufe63]", "-", line)
    else:
        line = re.sub(r"[\x00-\x08\x0e-\x1f\x7f]", "", line)
    return re.sub(r"\s+", " ", line)


def made_up(digits):
    """Digits nobody takes for real: 000000000, 123456789, 111222333, 600100200, 1000000011."""
    line = "0123456789" * 3
    return (len(set(digits)) == 1 or digits in line or digits in line[::-1]
            or len(digits) <= 10 and (len(set(digits)) == 2 or re.search(r"[1-9]0{5}|1234567", digits) is not None
                                      or re.fullmatch(r"(?:(\d)\1\1(\d)\2\2(\d)\3\3|(?:\d00){3})", digits) is not None))


def _sum(whole, grosze):
    return (re.sub(r"\D", "", whole).lstrip("0") or "0") + "." + grosze.rjust(2, "0")


def official_figures(commit=None):
    """Amounts with grosze in the rulebook: public law, so any other file may repeat them. For a pull request: the rulebook of
    `commit`, its base, because an amount that it writes into rulebook/ itself is not public by that."""
    if commit:
        texts = [git("show", f"{commit}:{rel}").decode("utf-8", "replace") for rel in _names(git("ls-tree", "-r", "-z", "--name-only", commit, "rulebook/"))
                 if rel.endswith(".yaml")]
    else:
        texts = [path.read_text(encoding="utf-8") for path in sorted((ROOT / "rulebook").rglob("*.yaml"))]
    return {_sum(a, b) for text in texts for a, b in re.findall(rf"(?<![\d.,])({NUM})[.,](\d\d)(?!\d)", text)}


class _Text:
    """A text in which every number is taken out once a check has named it or called it harmless."""

    def __init__(self, text, allow):
        self.s, self.hits = text, []
        self.allow = {a.lower() for a in allow}

    def free(self, value):
        digits = re.sub(r"\D", "", value)
        return value.lower() in self.allow or digits != "" and digits in self.allow

    def whole(self, m):
        return True

    def take(self, rx, judge):
        """judge: a class, or a function of the match: a class, "" for harmless, None for "leave it to the next check"."""
        pos = 0
        while m := rx.search(self.s, pos):
            label = None if not self.whole(m) else judge(m) if callable(judge) else judge
            if label is None:
                pos = m.start() + 1
                continue
            if label:
                self.hits.append((label, m.start()))
            self.s = self.s[:m.start()] + re.sub(r"[^\n]", "\u00a4", m[0]) + self.s[m.end():]
            pos = m.end()


class _TwoLines(_Text):
    """The lines of a text one after another, without their margins. Only what begins on one line and ends one or two lines later counts."""

    def __init__(self, t):
        super().__init__("", ())
        self.starts, self.places, parts, here, there = [], [], [], 0, 0
        for line in t.s.split("\n"):
            margin = R_MARGIN.match(line).end()
            part = line[margin:].rstrip(" ") + " "
            self.starts.append(here)
            self.places.append(there + margin)
            parts.append(part)
            here, there = here + len(part), there + len(line) + 1
        self.s = "".join(parts)

    def whole(self, m):
        end = bisect_right(self.starts, m.end() - 1)
        first_digit = m.start() + re.search(r"\d", m[0]).start()               # "NIP:" may stand a line above the number
        return any(end - bisect_right(self.starts, start) in (1, 2) for start in (m.start(), first_digit))

    def place(self, start):
        i = bisect_right(self.starts, start) - 1
        return self.places[i] + start - self.starts[i]


def _born(s):
    """The first six digits of a PESEL are a day of birth; asked only where the shape of the number says little."""
    d = "".join(c for c in s if c.isdigit())
    return 1 <= int(d[2:4]) % 20 <= 12 and 1 <= int(d[4:6]) <= 31


def _always(t):
    def number(label, ok):
        return lambda m: None if not ok(m[0]) else "" if t.free(m[0]) or made_up(re.sub(r"\D", "", m[0])) else label

    def pesel(m):
        return pesel_ok(m[0]) and (re.fullmatch(r"\d{6}[ -]?\d{5}", m[0]) is not None or _born(m[0]))

    def loose(m):
        """Any grouping, with one kind of separator all the way."""
        if len({re.sub(r"[ *]", "", part) for part in re.split(r"\d+", m[0])[1:-1]}) > 1:
            return None
        for label, ok in (("PESEL", lambda s: pesel_ok(s) and _born(s)), ("NIP", nip_ok), ("PL account number", iban_pl_ok)):
            if ok(m[0]):
                return "" if t.free(m[0]) or made_up(re.sub(r"\D", "", m[0])) else label
        return None

    def ksef(m):
        return "" if t.free(m[1]) or t.free(m[0]) or made_up(m[1]) else "KSeF number"

    def run(m):
        for label, ok in (("PESEL", pesel_ok), ("NIP", nip_ok), ("PL account number", iban_pl_ok), ("card number (Luhn)", luhn_ok)):
            if ok(m[0]):
                return "" if t.free(m[0]) or made_up(re.sub(r"\D", "", m[0])) else label
        return None

    def phone(m):
        digits = re.sub(r"\D", "", m[0])
        plain = m[0][0].isdigit() and not m[0].startswith("00")          # no "+48", no "tel."
        is_round = re.fullmatch(r"(\d)\1{8}|(?:\d00){3}", digits[-9:])
        return "" if t.free(m[0]) or is_round or plain and made_up(digits) else "phone number"

    def email(m):
        inside_link = re.search(r"://[^\s/?#]*$", m.string[max(0, m.start() - 200):m.start()])      # https://user:word@host
        return "" if inside_link or t.free(m[0]) or R_EMAIL_FREE.search(m[0]) else "e-mail address"

    t.take(R_KSEF, ksef)
    for rx in HARMLESS:
        t.take(rx, "")
    t.take(R_EMAIL, email)
    t.take(R_HOME, lambda m: "" if m[1].lower().rstrip(".") in HOME_FREE else "home folder path")
    t.take(R_IBAN, lambda m: None if not iban_ok(m[0]) else "" if t.free(m[0])
           else "PL account number" if m[0][:2].upper() == "PL" else "account number (IBAN)")
    t.take(R_NRB, number("PL account number", iban_pl_ok))
    t.take(R_NIP, number("NIP", nip_ok))
    t.take(R_PESEL, lambda m: number("PESEL", lambda _: pesel(m))(m))
    t.take(R_DAY, "")                                          # "2026-12-28 14" has ten digits too
    t.take(R_RUN, run)
    t.take(R_RUN_WIDE, loose)
    for rx in R_PHONES:
        t.take(rx, phone)
    # A number that the end of a line cuts in two: the same checks on the lines written one after another.
    two = _TwoLines(t)
    two.take(R_IBAN, lambda m: None if not iban_ok(m[0]) else "" if t.free(m[0]) else "account number (IBAN)")
    two.take(R_NRB, number("PL account number", iban_pl_ok))
    two.take(R_NIP, number("NIP", nip_ok))
    two.take(R_PESEL, lambda m: number("PESEL", lambda _: pesel(m))(m))
    two.take(R_CUT_NAMED, loose)
    two.take(R_CUT, loose)
    for rx in R_PHONES:
        two.take(rx, phone)
    t.hits += [(label, two.place(start)) for label, start in two.hits]


def _strict(t, known, name):
    def invoice(m):
        n = m[1].strip("-/")
        groups = re.findall(r"\d+", n)
        if re.search(r"(?i)test|example|przyk", n) or t.free(n):
            return ""
        if len(groups) == 1 and (len(groups[0]) < 4 or re.fullmatch(r"(?:19|20)\d\d", n)):
            return None                                        # "invoice 14", "faktura 2026"
        if re.fullmatch(r"\d{1,3}-\d{1,3}(?:-\w+)?|(?:19|20)\d\d-\d\d?(?:-\d\d?)?|\d\d?-\d\d?-(?:19|20)\d\d", n):
            return None                                        # "invoice 14-30 days", a date
        return "invoice number"

    def amount(m):
        line = m.string[m.string.rfind("\n", 0, m.start()) + 1:m.start()]
        if name.startswith("rulebook/") or name.startswith("tests/") and line.lstrip().startswith("assert "):
            return ""                                          # law with its source; a result the engine works out from invented input
        whole, grosze = int(re.sub(r"\D", "", m[1])), int(m[2])
        is_round = grosze == 0 and (whole % 10 == 0 or whole < 1000)
        rate = R_PER_UNIT.match(m.string, m.end())
        return "" if is_round or rate or _sum(m[1], m[2]) in known or t.free(m[0]) else "amount with grosze"

    def address(m):
        around = m.string[max(0, m.start() - 90):m.end() + 60]
        if not R_STREET.search(around) and not R_HOUSE.search(around):
            return None
        return "" if INVENTED.search(around) or t.free(m[0]) else "address"

    def named(label, value, m):
        line_end = (m.string + "\n").index("\n", m.end())
        words = [w for w in re.findall(r"\w+", R_FORM.sub("", value)) if w.lower() not in COMMON]
        fiction = INVENTED.search(value) or INVENTED.search(m.string[m.end():min(line_end, m.end() + 25)])
        return "" if not words or fiction or t.free(value) else label

    def firm(m):
        start = m.string.rfind("\n", 0, m.start()) + 1
        name = R_FIRM_BEFORE.search(m.string[max(start, m.start() - 80):m.start()])
        return named("firm name", (name[0] + m[0]).strip(" \"'„(") if name else "", m)

    for rx in R_INVOICE:
        t.take(rx, invoice)
    for rx in R_EMAIL_HIDDEN:
        t.take(rx, lambda m: "" if re.search(r"(?i)example", m[0]) else "e-mail address")
    t.take(R_KSEF_TAIL, "KSeF number")
    t.take(R_NRB, lambda m: "" if made_up(re.sub(r"\D", "", m[0])) else "PL account number")
    for rx in R_AMOUNTS:
        t.take(rx, amount)
    t.take(R_POSTAL, address)
    t.take(R_STREET, lambda m: "" if INVENTED.search(m[0]) or t.free(m[0]) else "address")
    t.take(R_FORM, firm)
    for rx in R_FIRM_AFTER:
        t.take(rx, lambda m: named("firm name", m[1], m))
    t.take(R_PERSON, lambda m: named("name of a person", m[1], m))
    for rx in HARMLESS_STRICT:
        t.take(rx, "")

    def long_number(m):
        digits = re.sub(r"\D", "", m[0])
        return None if len(digits) < 9 else "" if made_up(digits) or t.free(m[0]) else "long number"
    t.take(R_LONG, long_number)
    t.take(R_CLUSTER, long_number)


def scan_text(name, text, allow, deny, strict=False, known=frozenset(), first=1):
    """[(name, class, line)]. The lines are counted from `first`; the value itself is never returned."""
    text = text.replace("\r\n", "\n")
    if first == 1 and text.startswith("\ufeff"):
        text = text[1:]                                        # the byte order mark of a Windows editor
    lines = text.split("\n")
    hits = []
    for label, pat in SECRET_PATTERNS.items():
        for m in re.finditer(pat, text):
            if m.group(0) not in allow:
                hits.append((label, text.count("\n", 0, m.start())))
    hits += [("hidden characters", i) for i, line in enumerate(lines) if invisible(line)]
    t = _Text("\n".join(flat(line) for line in lines), allow)
    for term in deny:
        for s in (text.lower(), t.s.lower()):
            if term.lower() in s:
                hits.append(("private denylist term", s.count("\n", 0, s.index(term.lower()))))
                break
    clean = t.s
    _always(t)
    if strict:
        _strict(t, known, name)
    hits += [(label, clean.count("\n", 0, pos)) for label, pos in t.hits]
    return [(name, label, first + line) for label, line in sorted(set(hits), key=lambda h: (h[1], h[0]))]


# ---------------- lists and files ----------------

def load_list(path):
    """Plain list (one term per line) or a Markdown file: then only the lines of
    the fenced block opened with ```denylist are read, so the private terms can
    live inside the owner's encrypted/ignored secrets note."""
    if not path or not Path(path).exists():
        return []
    lines = Path(path).read_text(encoding="utf-8").splitlines()
    if str(path).lower().endswith(".md"):
        block, inside = [], False
        for line in lines:
            if line.strip().startswith("```denylist"):
                inside = True
                continue
            if inside and line.strip().startswith("```"):
                break
            if inside:
                block.append(line)
        lines = block
    out = []
    for line in lines:
        line = line.strip()
        if line and not line.startswith("#"):
            out.append(line)
    return out


def git(*args):
    return subprocess.run(["git", "-c", "core.quotepath=off", *args], cwd=ROOT, capture_output=True, check=True).stdout


def _names(out):
    return [p.decode("utf-8", "replace") for p in out.split(b"\0") if p]


def staged_files():
    return _names(git("diff", "--cached", "--name-only", "-z", "--diff-filter=ACMR"))


def tracked_files():
    return _names(git("ls-files", "-z"))


def denylist_path():
    """Env var first; otherwise a one-line pointer file in the user's home
    (~/.shramko_privacy_denylist_path, UTF-8) — survives shells that mangle
    non-ASCII environment values."""
    p = os.environ.get("SHRAMKO_PRIVACY_DENYLIST")
    if p and Path(p).exists():
        return p
    pointer = Path.home() / ".shramko_privacy_denylist_path"
    if pointer.exists():
        return pointer.read_text(encoding="utf-8").strip()
    return None


# Only these file types may live in the repo. Anything else (pdf, xlsx, sqlite,
# docx, archives, statements) is blocked outright — real documents never belong here.
TEXT_SUFFIXES = {".py", ".md", ".yaml", ".yml", ".json", ".txt", ".toml", ".ini", ".cfg", ".xsd",
                 ".cff", ".sh", ".ps1", ".js", ".ts", ".css", ".html", ""}
BINARY_ALLOWED = {".webp", ".png"}                   # documentation images only (author photo, diagrams)
TEXT_NAMES = {"LICENSE", "LICENSE-docs", "NOTICE", ".gitignore", ".gitattributes", "pre-commit", "pre-push"}


def staged_blob(rel):
    """The staged content (what will actually be committed), not the working file."""
    return git("show", f":{rel}")


def kind(rel):
    """"text", "picture" (documentation images) or "other" (may not live in the repository)."""
    path = Path(rel)
    suffix = path.suffix.lower()
    if rel.startswith("docs/") and suffix in BINARY_ALLOWED:
        return "picture"
    return "text" if suffix in TEXT_SUFFIXES or path.name in TEXT_NAMES or suffix == ".svg" and rel.startswith("docs/") else "other"


def scan_name(rel, allow, deny, strict=False):
    """A file name can hold a name or a number too."""
    return [(rel, label, 1) for _, label, _ in scan_text("", rel.replace("_", " ").replace("/", "\n"), allow, deny, strict)]


def scan_bytes(rel, raw, *args, **more):
    try:
        return scan_text(rel, raw.decode("utf-8"), *args, **more)
    except UnicodeDecodeError:
        return [(rel, "not valid UTF-8 text, cannot be scanned", more.get("first", 1))]


# ---------------- what a pull request adds ----------------

# --text: a .gitattributes file of the pull request must not turn a file into "binary" and hide it.
DIFF = ("--text", "--no-color", "--no-ext-diff", "--no-textconv", "--no-renames")
R_HUNK = re.compile(rb"@@ -\d+(?:,(\d+))? \+(\d+)(?:,(\d+))? @@")


def added_blocks(patch):
    """[(path, first line, bytes)]: the added lines of a patch made with -U0."""
    out, path, lines, i = [], "", patch.split(b"\n"), 0
    while i < len(lines):
        line = lines[i]
        i += 1
        if line.startswith(b"+++ "):
            path = line[4:].rstrip(b"\t")
            if path.startswith(b'"'):                          # git quotes a name with a quote mark, a tab or a backslash
                path = path[1:-1].decode("unicode_escape").encode("latin-1")
            path = path[2:].decode("utf-8", "replace")
        elif m := R_HUNK.match(line):
            minus, plus = (1 if n is None else int(n) for n in (m[1], m[3]))
            block = []
            while minus or plus:
                line = lines[i]
                i += 1
                if line.startswith(b"-"):
                    minus -= 1
                elif line.startswith(b"+"):
                    plus -= 1
                    block.append(line[1:])
            if block:
                out.append((path, int(m[2]), b"\n".join(block)))
    return out


def changes(*command):
    """Names of the files a git command shows as changed, and their added lines."""
    return (_names(git(*command, *DIFF, "--name-only", "-z", "--diff-filter=ACMRT")),
            added_blocks(git(*command, *DIFF, "-U0", "--src-prefix=a/", "--dst-prefix=b/")))


def merge_changes(commit, parents):
    """What a merge commit has and none of its parents has: written during the merge, so no other commit shows it."""
    names, lines = None, None
    for parent in parents:
        found, blocks = changes("diff", parent, commit)
        here = {(rel, first + i): line for rel, first, raw in blocks for i, line in enumerate(raw.split(b"\n"))}
        names = found if names is None else [n for n in names if n in found]
        lines = here if lines is None else {at: line for at, line in lines.items() if at in here}
    blocks = []
    for (rel, number), line in sorted(lines.items()):
        if blocks and blocks[-1][0] == rel and blocks[-1][1] + len(blocks[-1][2]) == number:
            blocks[-1][2].append(line)
        else:
            blocks.append((rel, number, [line]))
    return names, [(rel, first, b"\n".join(block)) for rel, first, block in blocks]


def scan_people(name, text, allow):
    """Names and e-mails of commits are public, so only the numbers in them count: a PESEL as a name, a phone before the "@"."""
    return [f for f in scan_text(name, text.replace("@", " "), allow, []) if f[1] in NUMBERS]


def scan_message(name, raw, allow, deny, known):
    """Strict. "Signed-off-by: Name <e-mail>" is asked for by CONTRIBUTING.md and public in every commit: the name may stand
    on the private denylist all the same. Of the other lines of this kind only the e-mail is free."""
    text = raw.decode("utf-8", "surrogateescape")
    signed = "\n".join(line if R_TRAILER.match(line) else "" for line in text.split("\n"))
    return (scan_people(name, signed, allow)
            + scan_bytes(name, R_TRAILER.sub(r"\1", R_SIGNED.sub(r"\1", text)).encode("utf-8", "surrogateescape"), allow, deny, strict=True, known=known))


# Agents add lines to these files every week. The first name is the one of this repository's owner.
R_LESSONS = re.compile(r"\.claude/skills/(?:.+/)?lessons\.md")
R_LESSON_DATE = re.compile(r"\b20\d\d-\d\d\b|\b\d{1,2}\.\d{2}(?:\.\d{2,4})?\b")
R_OWNER = re.compile(r"(?i)\b(?:andri[iyj]|andre[iyj]|андре(?:[йяюе]|ем)|андрі(?:[йяюї]|єм|єві))\b")


def stories(rel, first, raw, deny):
    """Added lines of a lessons.md with a date and, in the same line, the owner's first name or a word of the private denylist."""
    if not R_LESSONS.fullmatch(rel):
        return []
    lines = [flat(line).lower() for line in raw.decode("utf-8", "replace").split("\n")]
    return [(rel, STORY, first + i) for i, line in enumerate(lines)
            if R_LESSON_DATE.search(line) and (R_OWNER.search(line) or any(term.lower() in line for term in deny))]


def scan_added(base, allow, deny, head="HEAD"):
    """Strict check of what was added between `base` and `head`: the last version, then every commit on the way with
    its message and its author, because a line that a later commit removes stays in the history. Returns findings, a note."""
    if git("rev-parse", "--is-shallow-repository").strip() == b"true":
        raise ValueError("the history is cut short here, so commits would be missed: run `git fetch --unshallow` "
                         "(on CI: fetch-depth: 0)")
    start = git("merge-base", base, head).decode().strip()
    known, findings, seen, files = official_figures(start), [], set(), set()
    commits = [line.split() for line in git("rev-list", "--parents", f"{base}..{head}").decode().splitlines()]
    for commit, *parents in [("",), *commits]:
        if not commit:
            names, blocks = changes("diff", start, head)
        elif len(parents) > 1:
            names, blocks = merge_changes(commit, parents)
        else:
            names, blocks = changes("show", "--format=", commit)
        if commit:
            people = git("show", "-s", "--format=%an%n%ae%n%cn%n%ce", commit).decode("utf-8", "replace")
            findings += [(*f, "") for f in {(rel, label, 1) for rel, label, _ in scan_people(f"{AUTHOR} {commit[:7]}", people, allow)}]
            message = git("show", "-s", "--format=%B", commit)
            findings += [(*f, "") for f in scan_message(f"message of commit {commit[:7]}", message, allow, deny, known)]
        found = [(rel, "file that is not text", 1, b"") for rel in names if kind(rel) != "text"]
        found += [(*f, b"") for rel in names for f in scan_name(rel, allow, deny, strict=True)]
        for rel, first, raw in blocks:
            files.add(rel)
            if kind(rel) == "text":
                body = raw.split(b"\n")
                found += [(*f, body[f[2] - first]) for f in scan_bytes(rel, raw, allow, deny, strict=True, known=known, first=first)
                          + stories(rel, first, raw, deny)]
        for rel, label, line, content in found:
            if (rel, label, content) not in seen:
                seen.add((rel, label, content))
                findings.append((rel, label, line, commit[:7]))
    return findings, f"{len(files)} files in {len(commits)} commits"


# ---------------- the command ----------------

def show(word, findings, allow, deny, strict):
    """One line per finding. A file name that is a finding itself is not printed."""
    for rel, label, line, *commit in findings:
        where = rel
        if scan_name(rel, allow, deny, strict):
            where = f"{Path(rel).parent.as_posix()}/(file name hidden, it is a finding itself)"
        gone = f" (commit {commit[0]}: gone from the last version, but the history keeps it)" if commit and commit[0] else ""
        advice = ADVICE_AUTHOR if rel.startswith(AUTHOR) else ADVICE.get(label, "replace it with an invented round example")
        print(f"{word} {where}:{line}: {label}{gone} -> {advice}")


def report(findings, allow, deny, strict):
    show("BLOCK", findings, allow, deny, strict)
    print(f"{len(findings)} finding(s). Change these lines and run the check again. Public on purpose (an office, the author)? "
          "A maintainer adds it to scripts/privacy_allowlist.txt.")
    print("Pushed it already? Close the pull request, delete the fork branch, and write to us through the page "
          f"{SHARE} without repeating the data.")


def main():
    parser = argparse.ArgumentParser(description="Privacy gate: secrets, numbers of people and firms, contacts. Without options: the staged files.")
    parser.add_argument("--all", action="store_true", help="every tracked file")
    parser.add_argument("--added", metavar="BASE", help="strict: the lines added since this commit, e.g. origin/main")
    parser.add_argument("--head", metavar="COMMIT", default="HEAD", help="with --added: the last commit to look at, when it is not HEAD")
    parser.add_argument("--text", metavar="FILE", nargs="+", default=[], help="strict: texts outside git, e.g. the description of a pull request")
    parser.add_argument("--no-denylist", action="store_true", help="public CI: say that the private list is not here and go on")
    parser.add_argument("--root", metavar="FOLDER", help="the work tree to look at, when this file is a copy (scripts/install_hooks.py)")
    args = parser.parse_args()
    if args.root:
        global ROOT
        ROOT = Path(args.root).resolve()
    allow = set(load_list(ALLOW))
    deny = [] if args.no_denylist else load_list(denylist_path())       # not even opened: its place is private too
    strict = bool(args.added or args.text)
    findings, notes = [], []
    if args.all or not strict:
        files = tracked_files() if args.all else staged_files()
        for rel in files:
            findings.extend(scan_name(rel, allow, deny))
            if rel == "scripts/privacy_allowlist.txt" or kind(rel) == "picture":
                continue
            if kind(rel) == "other":
                findings.append((rel, "file type not allowed in the public repo", 1))
                continue
            try:
                raw = (ROOT / rel).read_bytes() if args.all else staged_blob(rel)
            except (OSError, subprocess.CalledProcessError):
                continue                                       # deleted in the working tree / index
            findings.extend(scan_bytes(rel, raw, allow, deny))
        notes.append(f"{len(files)} files")
    if args.added:
        try:
            found, note = scan_added(args.added, allow, deny, args.head)
        except (ValueError, subprocess.CalledProcessError) as problem:
            print(f"BLOCK: --added could not run, nothing was checked. {problem} Is there a commit {args.added}? `git fetch origin main` brings origin/main.")
            return 2
        findings.extend(found)
        notes.append(f"added lines of {note}")
    for path in map(Path, args.text):
        try:
            raw = path.read_bytes()
        except OSError:
            print(f"BLOCK: --text could not read {path.name}, nothing was checked in it.")
            return 2
        findings.extend(scan_message(path.name, raw, allow, deny, official_figures(args.added)))
        notes.append(path.name)
    if args.no_denylist:
        print("NOTE: --no-denylist: private term check skipped on purpose; identifiers, secrets "
              "and file types were checked. The owner's pre-push hook runs the full check.", file=sys.stderr)
    elif not deny:
        print("WARNING: private denylist not found or empty — private term check skipped", file=sys.stderr)
        if args.all or os.environ.get("CI"):
            print("BLOCK: a full scan without the private denylist is not a real check (set SHRAMKO_PRIVACY_DENYLIST)")
            return 1
    show("::warning::" if os.environ.get("GITHUB_ACTIONS") else "WARN", [f for f in findings if f[1] == STORY], allow, deny, strict)
    findings = [f for f in findings if f[1] != STORY]              # a warning: the program cannot tell a story from a rule
    if findings:
        report(findings, allow, deny, strict)
        return 1
    print(f"privacy scan clean ({', '.join(notes)})")
    return 0


if __name__ == "__main__":
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(encoding="utf-8", errors="replace")     # a Windows console with an old code page
    sys.exit(main())
