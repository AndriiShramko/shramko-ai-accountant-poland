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
`ledger` may be listed and counts for neither side, and so does this engine under any other
source: it holds what we entered. A portal called papers, mail or program is still the portal.
`where` names the place (whose mailbox, folder or program), the period with its year and,
for mail, the words. `result` is absent, present (the claim falls) or not_reached (no check
at all: the finding may only be `open`). A verdict other than `match` and `open` also needs
`refuted` with `stands`, at every severity.

A claim that sounds like absence and has no `absence` is stopped. About the content of a
document one holds («brak VAT na fakturze», "a missing stamp") or a computed result («the
correction creates arrears») write `absence: no` and the reason in `absence_reason`; the
report then shows that reason. When the claim denies filing or paying, or a return, a UPO or a
payment is what is absent, the reason must name the document held or the result computed, not a
portal, a history or the ledger, and `refuted` with `stands` is needed at every severity. The
gate reads the words of a reason and not its truth: «the JPK is held» written over an empty
portal passes with a `stands`, so the NOTE line goes into the report and its reader checks it.

The list of words knows Russian, Ukrainian, Polish and English: a negation with a verb of
filing, paying, sending, registering, finding or seeing at most three words later, and words
such as missing, unpaid, arrears, brak, отсутствует, немає, «only one of the returns». It does
not catch an absence that is only implied («the return is still ahead of us», «the history ends
early», «file it today»), another language, a misspelt word, or «not booked», «not applied»,
«ujęto», «учтено», which speak of papers one holds. Such a claim names itself; the reader of
the report is the last check.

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
# What is filed or paid, and where it goes: words that are ordinary in the books («the revenue does not reach the threshold»,
# «a gap between two totals») are words of absence only beside these.
_RETURN = r"(?:returns?|filings?|upo|jpk|payments?)\b|deklarac|zeznan|wplat|декларац|отчетност|звітн|плат[еі]ж"
_AUTHORITY = r"(?:tax )?office\b|zus\b|зус\b|us\b|e-us\b|portal|urzed|skarb|налогов|податков|инспекц|портал"
_OTHER = (r"settled|sen[td]\b|regist|f(?:ound|ind)\b|locate|trace|see[ns]?\b|show|appear|exist|receiv|deliver|arriv|issued?\b|listed|visible|there\b"
          r"|ha(?:ve|s|d)\b|c[oa]me\b|(?:\w+\W+)?payer\b|(?:i|o)n\W+(?:\w+\W+){0,2}(?:register|list|portal|system|mailbox|ksef|vies|ceidg)\b"
          r"|wys(?:l|yl)|przes(?:l|yl)|przekaz|(?:za)?rejestr|figur|widni|widoczn|widac|widz|istni|(?:od)?znalez|odnalez|znajd|otrzym|dosta(?:l|rcz)|dotar"
          r"|wplyn|wystaw|rozlicz|ma(?:m|my|ja)?\b|jest (?:w|na) (?:\w+ )?(?:rejestr|wykaz|lis|bazie|ceidg|vies|ksef)|bylo\b(?!\W+\w+[nt]e\b)|pokaz|dorecz"
          r"|nadan|wniesion|podatnik|platnik|odnotow|potwierdz|dopeln|wykon|zrob|przesz(?:edl|l)|zawiera"
          r"|contain|confirm|ma[dk]e\b|done\b|do (?:the|any|it|them|his|her|its|their)\b"
          rf"|g[eo]t (?:\w+ ){{0,2}}?(?:{_RETURN}|money|answer|reply)|go out\b|reach(?:ed)? (?:\w+ ){{0,2}}?(?:{_AUTHORITY}|account\b|bank\b)"
          rf"|trafi\w* (?:do|na) (?:\w+ )?(?:{_AUTHORITY})|(?:wysz|zesz)(?:edl|l)\w* z\b|уш(?:ел|л)|пішо?[вл]"
          rf"|(?:попал|потрапи)\w* (?:(?:в|во|к|до) (?:\w+ )?(?:{_AUTHORITY})|на (?:\w+ )?(?:счет|рахун))"
          r"|содерж|подтвер|сдела|исполн|выполн|оформ|прош(?:ел|л)|містит|підтвер|зроб|викон|пройш(?:ов|л)"
          r"|отправ|направл|посла|посыл|присл|приш(?:ел|л)|приход|поступ|получ|(?:за)?регистр|состоит|стоит на|найд|наход|наше?л|обнаруж|числит|значитс|виж"
          r"|вид(?:н|ел|ит)|показыва|отображ|появ|представл|предостав|выстав|существ|име(?:ет|ем|ют)|было\b(?!\W+\w+[нт]о\b)|хват|внес|урегул|дош(?:ел|л)(?!\w* до (?:порог|лимит))|плательщ"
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
    r"|czynn\w+ zal\w*|просрочен\w*|прострочен(?:о|а|і|ий|ою)?|przeterminowan\w*"
    rf"|(?:gaps? in|luk[aei] w|(?:пробел|прогалин)\w* [вуі])\s+(?:\w+\s+){{0,2}}?(?:{_RETURN})\w*"
    r"|(?:only|just|tylko|jedynie|только|лишь|лише|тільки)\s+(?!(?:an? |the )?(?:half|part|polow|czesc|полов|част))\w+\s+"
    rf"(?:(?:{_RETURN})\w*\s+(?:of|z|ze|из|із|з)|(?:\w+\s+)?(?:of|z|ze|из|із|з)\s+(?:\S+\s+){{0,2}}?(?:{_RETURN})\w*)"
    rf"|(?:в|до|do)\s+(?:{_AUTHORITY})\w*\s+(?:не|nie)\s+\w+"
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
# The thing itself is absent, not a line inside it: «Brak UPO», and not «nie rozliczono importu usług w JPK».
SUBJECT = re.compile(rf"(?<!\bin )(?<!\bin the )(?<!\bw )(?<!\bwe )(?<!\bв )(?<!\bу )\b(?:{_RETURN})(?! (?:term|date|deadline|method)s?\b)")
# What an `absence: no` may rest on: a document one holds, or a result that was computed.
HELD = re.compile(
    r"invoic|receipt|contract|agreement|letter|document|\bfiles?\b|\bjpk|\bupo\b|confirmation|statement|declaration|\breturns?\b|register|certificate|comput|calculat|engine"
    r"|faktur|paragon|rachun|umow|\bpism|dokument|\bplik|potwierdz|wyciag|deklarac|ewidencj|rejestr|zaswiadcz|oblicz|wylicz"
    r"|фактур|\bсчет|чек\b|договор|письм|документ|файл|подтвержд|выписк|декларац|реестр|справк|расч[ие]т|рассчит|посчита|вычисл"
    r"|рахун|договір|лист\b|підтвердж|виписк|довідк|обчисл|розрах")
NO_THING = re.compile(r"\b(?:no|without|brak|bez|nie ma|нету?|без|немає|нема)\s+\w+")

# What the two texts of a check give away.
UNREACHED = re.compile(
    r"\b(?:no access|access denied|unavailable|unreachable|not (?:reached|opened|searched|checked|asked|read)|(?:password|session) expired|timed? ?out"
    r"|(?:could not|couldn't|cannot|can't|unable to|did not|didn't|failed to) (?:open|log|reach|enter|access|get (?:in|into|to|through|access)\b|search|check|load|read|ask)|(?:will|still to|yet to) (?:be )?(?:search|check|ask)"
    r"|(?:brak|bez) dostepu|niedostepn|nie (?:udalo(?! sie \w*nalez)|mozna(?! (?:bylo )?\w*nalez)|mogl(?!\w+ \w*nalez)|sprawdz|otw[ao]r|otwier|szuka|zapyta|pyta|zalogow)"
    r"|(?:нет|без) доступа|недоступ|не (?:откры|удалось(?! найти)|смог(?!\w* найти)|искал|провер|спрашив|спрос|зашел|зашл|вошел|вошл|дали (?:\w+ )?(?:доступ|парол|логин|войти|зайти|открыть)|загруз)"
    r"|(?:доступ|парол|логин)\w* (?:\w+ )?не (?:дал|получ|предостав)"
    r"|немає доступу|не (?:вдалос(?!\w* знайти)|зміг(?! знайти)|змогл(?!\w* знайти)|відкри|шука|перевір|пита|спита))")
NOTHING = re.compile(r"n't\b|\b(?:no|none|not|nothing|never|empty|zero|0|missing|absent|nic|nie|ani|brak\w*|zadn\w+|pust\w+|нет|не|ни|ничего|пуст\w*|отсутств\w*"
                     r"|нема|немає|нічого|жодн\w+|порожн\w*|відсутн\w*)\b")
PERIOD = re.compile(r"(?<!\d)20[1-4]\d(?!\d)|(?<![\w-])\d{1,2}[./-]\d{2}(?!\d)")          # a year, 06.26 or 6/26; the digit of JPK_V7M is no period
WORDS = re.compile(r"\b(?:words?|query|slow[ao]?|fraz[ay]?|слов[оа]?|запрос|запит|слів)\b|[«\"„“]")
MAILBOX = r"mail|poczt|skrzynk|outlook|inbox|imap|почт|пошт|ящик|скриньк"
OWN_PLACE = re.compile(rf"{MAILBOX}|paper|papier|folder|binder|segregator|teczk|program|bank|wyciag|archi[vw]|папк|бумаг|папер|програм|банк|выписк|виписк|архив|архів")
WHOSE = re.compile(r"accountant|accounting|bureau|owner|ksiegow|biur|wlascicie|бухгалт|владел|собственник|власник")
# The office under any of its names. The portal of an accounting bureau is no such place.
_SITE = (r"\be[- ]?urz[ae]d|\be-?us\b|gov\.pl|podatki\.gov|biznes\.gov|\be-?deklaracj|\be-?pit\b|\be-?zus\b|\bpue\b|\bepuap|\be-?mikrofirm|profil\w* zaufan"
         r"|(?:сайт|кабинет|кабінет|портал)\w* (?:налогов|податков)")
_PORTAL = (rf"{_SITE}|\bportal\w*(?! (?:of|for) (?:\w+ ){{0,2}}?(?:accountant|accounting|bureau)| (?:\w+ )?(?:biur|ksiegow))|\bпортал\w*(?! (?:\w+ )?бухгалт)"
           r"|\bhistor\w+ (?:of )?(?:\w+ )?(?:returns?\b|filings?\b|deklarac)|\bистори\w+ (?:\w+ )?декларац|\bісторі\w+ (?:\w+ )?декларац")
PORTAL = re.compile(_PORTAL)
# «folder Documents on the portal», «skrzynka e-US»: a word of one's own place does not make the portal one's own.
IN_PORTAL = re.compile(rf"\b(?:on|in|inside|at|na|w|we|в|во|на|у|tab|zakladk\w*|вкладк\w*|skrzynk\w*|mailbox|inbox)\s+(?:(?:of|the|a|same|tax|this|tym|samym|том|же|этом)\s+){{0,3}}(?:{_PORTAL})")
OFFICE_PLACE = re.compile(rf"{_SITE}|\bzus\b|\bksef\b|\bvies\b|\bceidg\b|tax office|urz[ae]d\w* skarbow|mikrorachun|\be-?dorecz"
                          r"|bial\w+ lis[tc]|white ?list|бел\w+ спис|wykaz\w* podatnik")
# The ledger of this engine: what we entered ourselves, whatever the check calls it. The ledger of the accountant is not it,
# nor are «our books at the previous accountant» and «nasza księgowa», a person. The owner's notes and the knowledge base are ours too.
_AT_ACCOUNTANT = r"(?! (?:at|with|of|kept by|held by|u|у|в) (?:\w+ ){0,2}?(?:accountant|accounting|bureau|ksiegow|biur|бухгалт|бюро))"
_LEDGER = r"(?<!accountant's )(?<!accountants' )(?<!bureau's )\bledger(?! (?:\w+ )?(?:of|kept by) (?:\w+ ){0,2}?(?:accountant|accounting|bureau))"
OURS = re.compile(
    rf"{_LEDGER}|shramko|\$ks\b|\b(?:this|our|own|the) engine\b|\bthis (?:program|tool)\b"
    r"|(?:\bour (?:own )?(?:program|books?|records?)|\bnasz\w* (?:\w+ )?(?:program|ksieg(?!ow(?!osc))|ewidencj)\w*"
    rf"|\bнаш\w* (?:\w+ )?(?:программ|програм|учет|облік|книг|реестр)\w*)\b{_AT_ACCOUNTANT}"
    r"|knowledge base|\bbaz\w* wiedzy|\bбаз\w* знан|\bnotes? of the owner|\bowner's (?:own )?notes?\b"
    r"|\b(?:notatk|заметк|нотатк)\w*\b(?! (?:\w+ )?(?:ksiegow|biur|бухгалт))")
# A report or a list of the office, a list of what was sent: held as a paper or not, what is not on it proves nothing.
_LISTED = (r"\b(?:report|list|statement|extract)s? (?:of|from) (?:the )?(?:returns\b|(?:sent|submitted|filed) (?:documents|returns|forms|declarations)|(?:documents|forms) (?:sent|submitted|filed))"
           r"|\b(?:report|list)s? (?:of|from) (?:the )?(?:tax )?office\b|\boffice(?:'s)? (?:report|list)\b"
           r"|\braport\w* (?:z )?(?:podatnik|urzed)|\blis(?:ta|ty|te|cie) (?:wyslanych|zlozonych)\b(?! faktur)"
           r"|\b(?:отчет|список|списк)\w* налоговой\b|\bзвіт\w* податкової\b|\bспис\w* (?:отправленн|поданн|надіслан|поданих)\w*\b(?! (?:счет|фактур|рахун))")
# As the reason of an `absence: no`; a result computed by the engine is a reason.
EMPTY_PLACE = re.compile(rf"{_PORTAL}|{_LEDGER}|{_LISTED}")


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


def _part(f: dict, key: str) -> dict:
    """A field with fields of its own; {} when nobody filled it in or wrote a bare word there (see _bare)."""
    return f[key] if isinstance(f.get(key), dict) else {}


def _bare(f: dict, key: str, shape: str) -> str:
    """What a message adds when `refuted: stands` stands where {by: ..., result: stands} belongs."""
    return f"; «{_said(f[key])}» is a bare text, write {key}: {shape}" if f.get(key) and not isinstance(f[key], dict) else ""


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
    if not re.search(r"[^\W\d_]{2}", where) or not PERIOD.search(where):
        return "where: name the place (whose mailbox, which account or folder) and the period searched, with its year"
    if source == "mail" and not WORDS.search(_plain(where)):
        return "where: name the words searched in the mail (words UPO, JPK, …)"
    if not found:
        return "no «found» (write «nothing» when nothing was found)"
    place, own = _place(check), source not in OFFICE
    if source != "ledger" and OURS.search(place):
        return "where names our own ledger, program or notes: it holds only what we entered and counts for neither side; search the mail, papers or program of whoever would have done it"
    if source in DOER | {"bank_statement"} and PORTAL.search(place) and not OWN_PLACE.search(place) or source in DOER and IN_PORTAL.search(place):
        return f"where names a portal, not {source}: a portal is the side of the office under any name"
    if source in DOER and not OWN_PLACE.search(place) and not WHOSE.search(place):
        return "where: name whose mailbox, folder or program it is (the previous accountant, the owner)"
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
        reason = _plain(_said(f.get("absence_reason")))
        if not reason:
            return ["absence: no needs absence_reason: why nothing had to be found (which document you hold, which result is computed)"]
        if is_open or not word or not (about or SUBJECT.search(_plain(_said(f.get("claim"))))):
            return []
        problems = []
        if EMPTY_PLACE.search(reason) or not HELD.search(NO_THING.sub("", reason)):
            problems.append("absence: no needs an absence_reason that names the document you hold or the result computed; a portal, a report or list of the office, a history of returns or the ledger that "
                            "shows nothing is an empty place: write absence with what and two checks")
        if f.get("verdict") != "match" and _part(f, "refuted").get("result") != "stands":
            problems.append(f"refuted: the claim says «{word}» of a return or a payment; absence: no needs an independent check with result stands here at every severity")
        return problems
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
            problems.append(f"absence: {searched} alone proves nothing; search next: {' or '.join(sorted(side))}{' of whoever would have done it' if side == DOER else ''}")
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
        money = _part(f, "money")
        if not money.get("who_paid") or not money.get("who_bears"):
            problems.append("money: who paid and who bears the amount" + _bare(f, "money", "{who_paid: …, who_bears: …}"))
    if _is_error(verdict):
        action = _part(f, "action")
        if action.get("required") not in ACTION_REQUIRED:
            problems.append("action: required must be yes, no or choice (is a fix an obligation or an option)" + _bare(f, "action", "{required: …, if_nothing: …, law: […]}"))
        if not _said(action.get("if_nothing")):
            problems.append("action: if_nothing, what happens when the owner does nothing")
        if not action.get("law"):
            problems.append("action: law, the articles that make the fix an obligation or an option")
    if f.get("severity") == "S1" and verdict not in ("match", "open"):
        refuted = _part(f, "refuted")
        if refuted.get("result") not in ("stands", "changed", "fell"):
            problems.append("refuted: an S1 verdict needs an independent check with result stands, changed or fell" + _bare(f, "refuted", "{by: …, result: …}"))
        elif refuted["result"] == "fell":
            problems.append("refuted: the independent check broke this verdict; rewrite it before the owner sees it")
    problems += check_absence(f)
    if f.get("absence") is not None and not _declined(f["absence"]) and verdict not in ("match", "open") \
            and _part(f, "refuted").get("result") != "stands":
        problems.append("refuted: an absence needs an independent check with result stands at every severity; let a fresh agent look for the thing itself"
                        + _bare(f, "refuted", "{by: …, result: …}"))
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
