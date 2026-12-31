"""Gate on findings before the owner sees them.

A finding is one claim of a review or a recompute: «a cost stands in the wrong month»,
«the rate on an invoice is wrong». The owner is not
an accountant and cannot catch a wrong verdict, so the agent catches it here: a finding
reaches a report only when this check passes.

  python -m shramko_ksiegowy.findings check <findings.yaml> [--no-rerun]

What a finding must carry (YAML or JSON, a list under `findings`):

  id, claim (one sentence), verdict, severity (S1 money, S2 filing, S3 form)
  law           articles or rule ids the verdict rests on (not for verdict `match`)
  evidence      documents read for it: invoice, statement, declaration, letter
  alternatives  other readings checked, each with why it does not hold
  context       where the owner's own history was searched and what was found;
                for a verdict of error: the knowledge base and the mail, and the mail
                with the counterparty when `counterparty` is set. «Nothing found» is
                an answer; a missing search is not.
  money         who paid and who bears the amount, for a verdict of error with amounts
  action        for a verdict of error: `required` (yes, no or choice), `if_nothing`
                (what happens when the owner does nothing: arrears, interest, a penalty,
                or nothing) and `law`. A fix that is only an option is written as one.
  amounts       each value with its source: `cmd` (an engine command, re-run here,
                the value must appear in its output) or `file` + `path` (a JSON file
                written by the engine, the value must be equal)
  refuted       for S1: an independent check that tried to break the verdict, with
                its result `stands`, `changed` or `fell`; `fell` blocks the finding
  absence       for a claim that something is not there: not filed, not paid, not received,
                not in a register, no document. An empty place proves nothing alone.

    absence:
      what: not_filed        # or not_paid, not_received, not_in_register, no_document
      checks:
        - {source: tax_portal, where: "e-Urząd Skarbowy, returns sent, 2026", found: nothing, result: absent}
        - {source: mail, where: "mail of the previous accountant, 2026, words UPO, JPK", found: nothing, result: absent}

`source` comes from a closed list, and one check is needed from each side of `what`:
  not_filed, not_in_register   the office: tax_portal, zus_portal, ksef, official_balance,
                               register, office_letter; whoever would have done it (the previous
                               accountant, the owner): mail, papers, program
  no_document                  the same, and `counterparty` (who issued it) beside the office
  not_paid                     official_balance, tax_portal, zus_portal or counterparty; bank_statement
  not_received                 bank_statement; counterparty
`ledger` may be listed and counts for neither side. `where` names the place, the period and,
for mail, the words. `result` is absent, present (the claim falls) or not_reached (no check
at all: the finding may only be `open`). A verdict other than `match` and `open` also needs
`refuted` with `stands`, at every severity.

A claim that sounds like absence and has no `absence` is stopped. About the content of a
document one holds («brak VAT na fakturze», "a missing stamp") or a computed result («the
correction creates arrears») write `absence: no` and the reason in `absence_reason`; the
report then shows that reason. The list of words knows
Russian, Ukrainian, Polish and English: a negation with a verb of filing, paying, sending,
registering, finding or seeing at most three words later, and words such as missing, unpaid,
arrears, brak, отсутствует, немає. It does not catch an absence that is only implied («the
return is still ahead of us», «file it today»), another language, a misspelt word, or «not
booked», «not applied», «ujęto», «учтено», which speak of papers one holds. Such a claim
names itself; the reader of the report is the last check.

Verdicts: error_ours, error_accountant, error_document, error_both, interpretation,
consequence (a computed effect, such as contributions after a threshold), match,
open. An `open` finding passes without context, but the report shows it as open; an open
absence is shown as not proved: nobody acts on it and nobody passes it on.
"""
import argparse
import json
import os
import re
import subprocess
import sys
import unicodedata
from decimal import Decimal, InvalidOperation
from pathlib import Path

VERDICTS = {"error_ours", "error_accountant", "error_document", "error_both", "interpretation", "consequence",
            "match", "open"}
SEVERITIES = {"S1", "S2", "S3"}
ACTION_REQUIRED = {"yes", "no", "choice"}
ENGINE_MODULES = {"calendar_pl", "close", "interest", "jpk_v7m", "ledger", "nbp", "pit", "rules",
                  "thresholds", "vat", "zus"}
REPO = Path(__file__).resolve().parents[1]

# A claim of absence: for each kind the two sides that are asked, who would have received the thing and who would have done it.
OFFICE = {"tax_portal", "zus_portal", "ksef", "official_balance", "register", "office_letter"}
DOER = {"mail", "papers", "program"}
ABSENCE = {
    "not_filed": (OFFICE, DOER),
    "not_in_register": (OFFICE, DOER),
    "no_document": (OFFICE | {"counterparty"}, DOER),
    "not_paid": ({"official_balance", "tax_portal", "zus_portal", "counterparty"}, {"bank_statement"}),
    "not_received": ({"bank_statement"}, {"counterparty"}),
}
SOURCES = {"ledger"}.union(*(side for sides in ABSENCE.values() for side in sides))
RESULTS = {"absent", "present", "not_reached"}
ABOUT = {"filed": {"not_filed", "not_in_register"}, "paid": {"not_paid", "not_received"}}    # which kinds a verb of the claim allows

# The words below are compared with a text in small letters without Polish accents and without «ё», see _plain.
_PLAIN = str.maketrans("ąćęłńóśźżё\u2019\u02bc", "acelnoszzе''")
_NOT = r"(?:(?:\b(?:not|never|cannot|nie|не)\b|n't\b)(?:\W+\w+){0,3}?\W+|\b(?:un|non-?|nie|не))"
_FILED = (r"fil(?:e|ed|ings?)\b|submi|lodg|declar|report(?:ed)?\b|zloz|sklada|(?:za)?deklar|zglo[sc]|zglasz"
          r"|пода(?:[нвлчеєю]|т[ьи])|сда(?:[нвлче]|ть)|зда(?:[нвлч]|ти)|(?:за)?деклар|отчита")
_PAID = (r"paid\b|pay(?:s|ing|ments?)?\b|(?:za|o|w|s)?plac|[ow]plat|uregul|uisz?c|odprowadz"
         r"|(?:о|у|за|с)?пла(?:т(?!ельщ|ник)|ч)|перечисл|перерах|пога[шс]")
_OTHER = (r"settled|sen[td]\b|regist|f(?:ound|ind)\b|locate|trace|see[ns]?\b|show|appear|exist|receiv|deliver|arriv|issued?\b|listed|visible|there\b"
          r"|ha(?:ve|s|d)\b|c[oa]me\b|(?:\w+\W+)?payer\b|(?:i|o)n\W+(?:\w+\W+){0,2}(?:register|list|portal|system|mailbox|ksef|vies|ceidg)\b"
          r"|wys(?:l|yl)|przes(?:l|yl)|przekaz|(?:za)?rejestr|figur|widni|widoczn|widac|widz|istni|(?:od)?znalez|odnalez|znajd|otrzym|dosta(?:l|rcz)|dotar"
          r"|wplyn|wystaw|rozlicz|ma(?:m|my|ja)?\b|jest (?:w|na) (?:\w+ )?(?:rejestr|wykaz|lis|bazie|ceidg|vies|ksef)|bylo\b(?!\W+\w+[nt]e\b)|pokaz|dorecz"
          r"|nadan|wniesion|podatnik|platnik|odnotow|potwierdz|dopeln|wykon|zrob|przesz(?:edl|l)|zawiera"
          r"|contain|confirm|ma[dk]e\b|do(?:ne)?\b"
          r"|содерж|подтвер|сдела|исполн|выполн|оформ|прош(?:ел|л)|містит|підтвер|зроб|викон|пройш(?:ов|л)"
          r"|отправ|направл|посла|посыл|присл|приш(?:ел|л)|приход|поступ|получ|(?:за)?регистр|состоит|стоит на|найд|наход|наше?л|обнаруж|числит|значитс|виж"
          r"|вид(?:н|ел|ит)|показыва|отображ|появ|представл|предостав|выстав|существ|име(?:ет|ем|ют)|было\b(?!\W+\w+[нт]о\b)|хват|внес|урегул|дош(?:ел|л)|плательщ"
          r"|відправ|над[іи]сл|надсил|(?:за)?реєстр|знай[дш]|виявл|отрим|одерж|надійш|бач|відображ|показу|з'яв|вистав|існу|ма(?:є|ю|ла|в)\b|перебува"
          r"|було\b(?!\W+\w+[нт]о\b)|платник")
DEED = re.compile(rf"{_NOT}(?:(?P<filed>{_FILED})|(?P<paid>{_PAID})|(?P<other>{_OTHER}))\w*")
_THING = (r"(?:upo|returns?|payments?|records?|traces?|confirmations?|documents?|invoices?|filings?|declarations?|entry|entries|transfers?|proof|evidence|sign"
          r"|submissions?|registration|jpk|vat-ue|pit|dra|answer|reply|letters?)\b")
_BEZ = (r"(?:upo|potwierdz|deklar|zaplat|wplat|oplac|zloz|dokument|faktur|dowod|подтвержд|деклар|оплат|уплат|квитанц|документ|фактур|счет"
        r"|підтвердж|сплат|рахунк)")
GONE = re.compile(
    rf"\b(?:missing|absen(?:t|ce)|lack(?:s|ing)?|nothing|nowhere|none|empty|omit(?:s|ted)|overlooked|skipped|forg[eo]t\w*|(?:fail\w*|neglect\w*|yet|still|remains?) to"
    rf"|arrears?|overdue|outstanding|debts?|owe[sd]?|(?:no|without)\s+(?:\w+\s+){{0,2}}?{_THING}|(?:filed|paid|submitted|registered|received|sent)\W+no\b"
    r"|(?:0|zero|ноль|нуль)\s+(?:upo|return|payment|deklar|wplat|деклар|плат)\w*"
    r"|brak\w*|nic|zadn\w+|pust[yaeo]|zaleg[la]\w*|zadluz\w*|dlug(?:u|ow|iem)?|zapomn\w+|pomini\w+|przeocz\w+|pozosta\w+ do|niedopeln\w+|nieobecn\w+"
    r"|нету?|отсутств\w*|ничего|ни одн\w+|пуст(?:о|ой|ая|ые|ую)?|недоста(?:ет|ющ)\w*|пропу(?:щ|ст)\w+|пропал\w*|забы[лт]\w*|задолж\w+|недоим\w+|долг(?:а|у|и|ов|ом)?"
    rf"|нема|немає|відсутн\w*|нічого|жодн\w+|порожн\w+|браку\w+|забу[лт]\w*|заборг\w+|борг(?:и|у|ів)?|(?:bez|без)\s+(?:\w+\s+)?{_BEZ}\w*)\b")
# Said of a duty or of a debt, not of a deed: «no arrears», «nie ma obowiązku», «не нужно подавать».
HARMLESS = re.compile(
    r"\b(?:not only|nie tylko|не только|не лише|не тільки)\b"
    r"|\b(?:no|without|brak|bez|nie ma|нет|без|немає|не имеет|не має)\s+(?:\w+\s+)?(?:arrears|debt|dut|obligat|ground|basis|right|differen|doubt|reason|zaleglosc"
    r"|zadluzen|obowiaz|podstaw[ya]?\b|prawa\b|roznic|watpliw|powod|задолж|недоим|долг|обязанн|основан|права\b|разниц|расхожд|сомнен|смысл|заборгов|борг|обов'яз"
    r"|підстав|різниц|сумнів)\w*"
    r"|(?:(?:\bnot|n't) (?:subject|due|required|obliged|needed|have to|need to)|\bneed not|\bnie (?:podlega|trzeba|musi|wymaga|oplaca sie)"
    r"|\bне (?:подлеж|нужн|надо|обязан|требу|потрібн|треба|зобов|вимага|підляга))\w*")

# What the two texts of a check give away.
UNREACHED = re.compile(
    r"\b(?:no access|access denied|unavailable|unreachable|not (?:reached|opened|searched|checked|asked|read)|(?:password|session) expired|timed? ?out"
    r"|(?:could not|couldn't|cannot|can't|unable to|did not|didn't|failed to) (?:open|log|reach|enter|access|get|search|check|load|read|ask)|will (?:be )?(?:search|check|ask)"
    r"|(?:brak|bez) dostepu|niedostepn|nie (?:udalo(?! sie \w*nalez)|mozna(?! (?:bylo )?\w*nalez)|mogl(?!\w+ \w*nalez)|sprawdz|otw[ao]r|otwier|szuka|zapyta|pyta|zalogow)"
    r"|(?:нет|без) доступа|недоступ|не (?:откры|удалось(?! найти)|смог(?!\w* найти)|искал|провер|спрашив|спрос|зашел|зашл|вошел|вошл|дали|загруз)"
    r"|немає доступу|не (?:вдалос(?!\w* знайти)|зміг(?! знайти)|змогл(?!\w* знайти)|відкри|шука|перевір|пита|спита))")
NOTHING = re.compile(r"n't\b|\b(?:no|none|not|nothing|never|empty|zero|0|missing|absent|nic|nie|ani|brak\w*|zadn\w+|pust\w+|нет|не|ни|ничего|пуст\w*|отсутств\w*"
                     r"|нема|немає|нічого|жодн\w+|порожн\w*|відсутн\w*)\b")
WORDS = re.compile(r"\b(?:words?|query|slow[ao]?|fraz[ay]?|слов[оа]?|запрос|запит|слів)\b|[«\"„“]")
MAILBOX = r"mail|poczt|skrzynk|outlook|inbox|imap|почт|пошт|ящик|скриньк"
OWN_PLACE = re.compile(rf"{MAILBOX}|paper|folder|binder|segregator|teczk|program|bank|wyciag|archiv|папк|бумаг|папер|програм|банк|выписк|виписк|архив|архів")
OFFICE_PLACE = re.compile(r"e-?urzad|\be-?us\b|podatki\.gov|biznes\.gov|\be-?zus\b|\bzus\b|\bpue\b|\bksef\b|\bvies\b|\bceidg\b|tax office|urzad skarbowy")


def _is_error(verdict) -> bool:
    return str(verdict).startswith("error_")


def _said(value) -> str:
    """The text of a field, "" when nobody filled it in: null, a dash, a question mark, "tbd". A YAML `no` is an answer."""
    if isinstance(value, bool):
        return "yes" if value else "no"
    if isinstance(value, list):
        return ", ".join(filter(None, map(_said, value)))
    text = "" if value is None else " ".join(re.sub("[\u00ad\u200b-\u200f\u2060\ufeff]", "", unicodedata.normalize("NFC", str(value))).split())
    return text if re.search(r"\w", text) and text.lower() not in ("n/a", "tbd", "todo") else ""


def _plain(text: str) -> str:
    return text.lower().translate(_PLAIN)


def _declined(absence) -> bool:
    return absence is False or str(absence).strip().lower() in ("no", "false")


def sounds_absent(claim) -> tuple[str, set]:
    """The first words of the claim that say something is absent ("" when none do), and which deeds are denied: filed, paid."""
    text = _said(claim)
    plain = HARMLESS.sub(lambda m: "·" * len(m[0]), _plain(text))
    deeds = list(DEED.finditer(plain))
    first = min([*deeds, *GONE.finditer(plain)], key=lambda m: m.start(), default=None)
    return text[first.start():first.end()] if first else "", {m.lastgroup for m in deeds} & set(ABOUT)


def _place(check: dict) -> str:
    """`where` without the words that were searched: «mail of the accountant, 2026, words UPO, KSeF» is a mailbox."""
    return WORDS.split(_plain(_said(check.get("where"))))[0]


def _one_place(a: dict, b: dict) -> bool:
    """Two checks of one place: the same `where`, or two times a mailbox."""
    return _plain(_said(a.get("where"))) == _plain(_said(b.get("where"))) or all(re.search(MAILBOX, _place(c)) for c in (a, b))


def _check_place(check: dict) -> str:
    """What is wrong with one check that says `absent`, or not_reached; "" when it counts."""
    source, where, found = str(check.get("source")), _said(check.get("where")), _said(check.get("found"))
    if source not in SOURCES:
        return f"source must be one of {', '.join(sorted(SOURCES))}"
    if check["result"] == "not_reached" or UNREACHED.search(_plain(f"{where}. {found}")):
        return "nobody searched there, so it is not a check: get in and search, or keep the verdict open"
    if not re.search(r"[^\W\d_]{2}", where) or not re.search(r"\d", where):
        return "where: name the place (whose mailbox, which account or folder) and the period searched"
    if source == "mail" and not WORDS.search(_plain(where)):
        return "where: name the words searched in the mail (words UPO, JPK, …)"
    if not found:
        return "no «found» (write «nothing» when nothing was found)"
    place, own = _place(check), source not in OFFICE
    if source != "office_letter" and (OFFICE_PLACE if own else OWN_PLACE).search(place) and not (OWN_PLACE if own else OFFICE_PLACE).search(place):
        return f"where names another place than {source}: name the source by the place that was opened"
    return ""


def check_absence(f: dict) -> list[str]:
    """Problems of a finding that says something is absent; [] when it says no such thing, or proves it."""
    absence, is_open = f.get("absence"), f.get("verdict") == "open"
    word, about = sounds_absent(f.get("claim"))
    if absence is None:
        return [] if is_open or not word else [
            f"absence: the claim says «{word}», and one empty place proves nothing; add absence with what and two checks (see the head of findings.py), "
            "or absence: no with absence_reason when nothing had to be found (the content of a document you hold, a computed result)"]
    if _declined(absence):
        return [] if _said(f.get("absence_reason")) else ["absence: no needs absence_reason: why nothing had to be found (which document you hold, which result is computed)"]
    checks = (absence.get("checks") or []) if isinstance(absence, dict) else None
    if not isinstance(checks, list) or not all(isinstance(c, dict) for c in checks):
        return ["absence: write what and checks, a list of {source, where, found, result}; or no with absence_reason"]
    problems = []
    for c in checks:
        found, name = _said(c.get("found")), f"absence, {c.get('source', '?')}"
        if str(c.get("result")) not in RESULTS:
            problems.append(f"{name}: result must be absent, present or not_reached")
        elif c["result"] == "present":
            problems.append(f"{name}: it is there («{found}»), the claim falls; drop the finding or write what is really wrong")
        elif c["result"] == "absent" and found and not NOTHING.search(_plain(found)):
            problems.append(f"{name}: found says «{found}» and result says absent; write what was not there, or result present")
    if problems or is_open:
        return problems
    what = str(absence.get("what"))
    if what not in ABSENCE:
        return [f"absence: what must be one of {', '.join(sorted(ABSENCE))}; two of them are two findings"]
    if len(about) > 1:
        problems.append("absence: «not filed» and «not paid» are two findings, each is searched in its own places")
    elif about and what not in ABOUT[min(about)]:
        problems.append(f"absence: the claim says not {min(about)}, what says {what}")
    problems += [f"absence, {c.get('source', '?')}: {p}" for c in checks if (p := _check_place(c))]
    sides = [[c for c in checks if str(c.get("source")) in side] for side in ABSENCE[what]]
    searched = ", ".join(sorted({str(c.get("source")) for c in checks})) or "no search"
    for side, asked in zip(ABSENCE[what], sides):
        if not asked:
            problems.append(f"absence: {searched} alone proves nothing; search next: {' or '.join(sorted(side))}")
    if all(sides) and all(_one_place(a, b) for a in sides[0] for b in sides[1]):
        problems.append("absence: the checks are of one place, so they are one check; search a second place")
    return problems


def _expand(path: str) -> Path:
    if "{ledger_home}" in path:
        from .ledger import ledger_home
        path = path.replace("{ledger_home}", str(ledger_home()))
    return Path(os.path.expanduser(path))


def _walk(data, dotted: str):
    for key in dotted.split("."):
        if isinstance(data, list):
            data = data[int(key)]
        else:
            data = data[key]
    return data


def _same(a, b) -> bool:
    try:
        return Decimal(str(a).replace(" ", "").replace(",", ".")) == Decimal(str(b).replace(" ", "").replace(",", "."))
    except InvalidOperation:
        return str(a) == str(b)


def check_amount(amount: dict, rerun: bool = True) -> list[str]:
    problems = []
    label = amount.get("label", "?")
    if "value" not in amount:
        return [f"amount «{label}»: no value"]
    source = amount.get("source") or {}
    if "cmd" in source:
        cmd = source["cmd"]
        if not isinstance(cmd, list) or not cmd or cmd[0] not in ENGINE_MODULES:
            return [f"amount «{label}»: cmd must be a list that starts with an engine module ({', '.join(sorted(ENGINE_MODULES))})"]
        if rerun:
            run = subprocess.run([sys.executable, "-X", "utf8", "-m", f"shramko_ksiegowy.{cmd[0]}", *map(str, cmd[1:])],
                                 cwd=REPO, capture_output=True, text=True, encoding="utf-8", timeout=120)
            if run.returncode != 0:
                problems.append(f"amount «{label}»: the command failed: {run.stderr.strip()[-200:]}")
            elif not re.search(r"(?<![\d.,])" + re.escape(str(amount["value"])) + r"(?![\d])", run.stdout):
                problems.append(f"amount «{label}»: {amount['value']} is not in the output of {' '.join(map(str, cmd))}")
    elif "file" in source and "path" in source:
        if rerun:
            try:
                data = json.loads(_expand(source["file"]).read_text(encoding="utf-8"))
                found = _walk(data, source["path"])
            except (OSError, KeyError, IndexError, ValueError) as e:
                return [f"amount «{label}»: cannot read {source['file']} at {source['path']}: {e}"]
            if not _same(found, amount["value"]):
                problems.append(f"amount «{label}»: the file says {found}, the finding says {amount['value']}")
    else:
        problems.append(f"amount «{label}»: no source (cmd, or file + path); a number typed by hand does not pass")
    return problems


def check_finding(f: dict, rerun: bool = True) -> list[str]:
    fid = f.get("id", "?")
    problems = []
    for key in ("id", "claim", "verdict", "severity"):
        if not f.get(key):
            problems.append(f"no {key}")
    verdict = f.get("verdict")
    if verdict and verdict not in VERDICTS:
        problems.append(f"verdict {verdict} is not one of {', '.join(sorted(VERDICTS))}")
    if f.get("severity") and f["severity"] not in SEVERITIES:
        problems.append(f"severity {f['severity']} is not S1, S2 or S3")
    if verdict != "open":
        if verdict != "match" and not f.get("law"):
            problems.append("no law: the articles or rule ids the verdict rests on")
        if not f.get("evidence"):
            problems.append("no evidence: the documents read for it")
    if (_is_error(verdict) or verdict in ("interpretation", "consequence")) and not f.get("alternatives"):
        problems.append("no alternatives: other readings checked and why they do not hold")
    if verdict == "consequence" and not f.get("amounts"):
        problems.append("a consequence names its amounts, each from the engine")
    if _is_error(verdict) or verdict == "interpretation":
        context = f.get("context") or []
        places = " ".join(str(c.get("where", "")) for c in context).lower()
        for need in ("knowledge", "mail"):
            if need not in places:
                problems.append(f"context: no search of the {'knowledge base (the owner notes)' if need == 'knowledge' else 'mail'}")
        if f.get("counterparty") and "counterparty" not in places:
            problems.append(f"context: no search of the mail with the counterparty {f['counterparty']}")
        for c in context:
            if not _said(c.get("found")):
                problems.append(f"context {c.get('where', '?')}: no «found» (write «nothing» when nothing was found)")
    if _is_error(verdict) and f.get("amounts"):
        money = f.get("money") or {}
        if not money.get("who_paid") or not money.get("who_bears"):
            problems.append("money: who paid and who bears the amount")
    if _is_error(verdict):
        action = f.get("action") or {}
        if action.get("required") not in ACTION_REQUIRED:
            problems.append("action: required must be yes, no or choice (is a fix an obligation or an option)")
        if not _said(action.get("if_nothing")):
            problems.append("action: if_nothing, what happens when the owner does nothing")
        if not action.get("law"):
            problems.append("action: law, the articles that make the fix an obligation or an option")
    if f.get("severity") == "S1" and verdict not in ("match", "open"):
        refuted = f.get("refuted") or {}
        if refuted.get("result") not in ("stands", "changed", "fell"):
            problems.append("refuted: an S1 verdict needs an independent check with result stands, changed or fell")
        elif refuted["result"] == "fell":
            problems.append("refuted: the independent check broke this verdict; rewrite it before the owner sees it")
    problems += check_absence(f)
    if f.get("absence") is not None and not _declined(f["absence"]) and verdict not in ("match", "open") \
            and (f.get("refuted") or {}).get("result") != "stands":
        problems.append("refuted: an absence needs an independent check with result stands at every severity; let a fresh agent look for the thing itself")
    for a in f.get("amounts") or []:
        problems += check_amount(a, rerun)
    return [f"{fid}: {p}" for p in problems]


def load_findings(path) -> list[dict]:
    text = Path(path).read_text(encoding="utf-8")
    if str(path).endswith((".yaml", ".yml")):
        import yaml
        data = yaml.safe_load(text)
    else:
        data = json.loads(text)
    return data["findings"] if isinstance(data, dict) else data


def check_file(path, rerun: bool = True) -> tuple[list[str], int, int]:
    findings = load_findings(path)
    problems = []
    for f in findings:
        problems += check_finding(f, rerun)
    open_ = sum(1 for f in findings if f.get("verdict") == "open")
    return problems, len(findings), open_


def notes(findings: list[dict]) -> list[str]:
    """What the report must say of findings that pass: an absence nobody proved, and a word of absence let through by its reason."""
    out = []
    for f in findings:
        fid, absence, word = f.get("id", "?"), f.get("absence"), sounds_absent(f.get("claim"))[0]
        if _declined(absence):
            if word:
                out.append(f"NOTE {fid}: «{word}» is not taken for an absence, the reason given: {_said(f.get('absence_reason')) or 'none'}")
        elif f.get("verdict") == "open" and (word or absence is not None):
            out.append(f"OPEN {fid}: not proved, do not act, do not pass on; say «I do not see it in <place>, still looking in <place>»")
    return out


def main(argv=None):
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")            # a claim may be in Russian or Polish on a Windows console
    ap = argparse.ArgumentParser(description="Check findings before the owner sees them.")
    sub = ap.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("check")
    c.add_argument("file")
    c.add_argument("--no-rerun", action="store_true", help="skip re-running engine commands and reading files")
    a = ap.parse_args(argv)
    problems, total, open_ = check_file(a.file, rerun=not a.no_rerun)
    for p in problems:
        print("FAIL", p)
    for n in notes(load_findings(a.file)):
        print(n)
    if problems:
        print(f"{len(problems)} problems in {total} findings: not ready for the owner")
        return 1
    print(f"OK: {total} findings pass the gate ({open_} open)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
