"""The five languages of a title, a note and an answer say the same: the same numbers and rules, revenue is not income,
and an exception named in Polish is named in the other four. Each check has its negative control."""
import re
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parent.parent
LANGS = ("pl", "en", "es", "uk", "ru")


def read(name):
    return yaml.safe_load((ROOT / name).read_text(encoding="utf-8"))


LAW_TEXT = (ROOT / "rulebook" / "pl" / "law.yaml").read_text(encoding="utf-8")
LAW_FILE = yaml.safe_load(LAW_TEXT)
LAW = {r["rule_id"]: r for r in LAW_FILE["rules"]}
TITLES = read("kb/titles.yaml")
ANSWERS = {a["id"]: a for a in read("kb/answers.yaml")["answers"]}

TEXTS = {f"{key} {part}": entry[part] for group in ("rules", "year_values") for key, entry in TITLES[group].items() for part in ("title", "note") if part in entry}
TEXTS |= {f"{key} {part}": row[part] for key, row in ANSWERS.items() for part in ("q", "a")}


# ---------------- revenue and income ----------------

# "Income tax" is the name of the tax, in each language with a word of its own; "(renta)" behind a Spanish pension is its Polish name.
REVENUE = {"pl": r"przych[oó]d(?!zi\b|zą)", "en": r"\brevenue", "es": r"\bingresos?\b", "uk": r"виру?ч[кц]", "ru": r"выруч[кц]"}
INCOME = {"pl": r"doch[oó]d(?!ow(?:y|ego|ym)\b)", "en": r"\bincome\b(?![ -]tax)", "es": r"(?<!sobre la )(?<!incapacidad \()\brentas?\b", "uk": r"дохід|(?<!податок на )(?<!податку на )доход", "ru": r"(?<!по)доход"}


def money_words(text):
    return {lang: (bool(re.search(REVENUE[lang], text[lang], re.I)), bool(re.search(INCOME[lang], text[lang], re.I))) for lang in LANGS}


@pytest.mark.parametrize("where", TEXTS)
def test_revenue_and_income_are_two_words_in_each_language(where):
    said = money_words(TEXTS[where])
    assert len(set(said.values())) == 1, f"{where}: (revenue, income) by language: {said}"


def test_negative_control_revenue_translated_as_income_is_caught():
    said = money_words({"pl": "pierwszy przychód w roku", "en": "the first revenue", "es": "la primera renta del año", "uk": "перший дохід у році", "ru": "первый доход в году"})
    assert said["pl"] == said["en"] == (True, False) and said["es"] == said["uk"] == said["ru"] == (False, True)
    assert set(money_words({"pl": "podatek dochodowy", "en": "income tax", "es": "impuesto sobre la renta", "uk": "податок на доходи", "ru": "подоходный налог"}).values()) == {(False, False)}
    assert money_words(dict.fromkeys(LANGS, "") | {"es": "pensión por incapacidad (renta)"})["es"] == (False, False)


# ---------------- numbers and rules ----------------

HOLE = re.compile(r"\{[^{}]+\}")
RULE_ID = re.compile(r"\b[a-z]\w*(?:\.\w+)+\b")


FORMS = re.compile(r"\b(?:PIT|VAT)-\d+\w*|\bJPK_V7M\b|\bK_\d+")          # names: one language may say "it" where another repeats the name


def figures(text):
    """Holes, ids of rules and numbers; 100 000 and 100,000 are the same number, 1.01.2027 and 1 January 2027 the same day."""
    holes = sorted(HOLE.findall(text))
    rest = FORMS.sub(" ", HOLE.sub(" ", re.sub(r"https?://[^\s)]+", " ", text)))
    rest = re.sub(r"\b0?(\d{1,2})\.\d\d\.(\d{4})", r"\1 \2", rest)
    ids = sorted(m for m in RULE_ID.findall(rest) if m in LAW)
    for m in ids:
        rest = rest.replace(m, " ")
    joined = re.sub(r"(?<=\d)[ \u00a0,](?=\d{3}(?!\d))", "", rest)
    return holes, ids, sorted(re.findall(r"\d+(?:[.,]\d+)?", joined.replace(",", ".")))


@pytest.mark.parametrize("where", TEXTS)
def test_the_languages_hold_the_same_numbers_and_rules(where):
    said = {lang: figures(TEXTS[where][lang]) for lang in LANGS}
    assert all(said[lang] == said["pl"] for lang in LANGS), said


def test_negative_control_a_number_lost_in_one_language_is_caught():
    assert figures("ponad 1 000 000 zł, 15%") == figures("above 1,000,000 zł, 15%") != figures("above 1,000,000 zł")
    assert figures("{pit.flat.rate} i 2027 r.") != figures("{pit.flat.rate}")
    assert figures("zob. pit.flat.rate") != figures("see the rate")
    assert figures("od 1.01.2027") == figures("since 1 January 2027") == figures("desde el 1 de enero de 2027") != figures("since 2 January 2027")


def test_every_number_has_a_unit():
    plain = [r["rule_id"] for r in LAW.values() if re.fullmatch(r"-?\d+(\.\d+)?", str(r.get("value", ""))) and not r.get("unit")]
    assert not plain, "without a unit a program reads working days as days"
    assert LAW["ksef.failure_send_days"]["unit"] == "working_days"


# ---------------- exceptions ----------------

# Where, what, and the word that names it in pl, en, es, uk, ru. An answer that leaves one out makes somebody pay too much or miss a deadline.
SAID = [
    ("sus.code_change note", "the reason of the deregistration and the same day", ("przyczynę 600 i pierwszy dzień bez tego kodu", "reason 600 and the first day without that code", "la causa 600 y el primer día sin ese código", "причину 600 і перший день без цього коду", "причину 600 и первый день без этого кода")),
    ("sus.code_change note", "waiting is what the program wants, not the act", ("każe program", "It is the program that makes you wait", "es el programa", "змушує програма", "заставляет программа")),
    ("sus.code_change note", "sickness insurance is ticked again", ("zaznaczyć w ZUA od nowa", "ticked in the ZUA again", "se marca de nuevo en la ZUA", "позначити в ZUA знову", "отметить в ZUA заново")),
    ("sus.code_change note", "a late paper costs the sickness insurance its first days", ("dopiero od dnia złożenia", "only from the day of filing", "solo vale desde el día de su presentación", "лише з дня подання", "только со дня подачи")),
    ("sus.mzp.leaving note", "the deregistration may go in December", ("można wysłać już w grudniu", "can be sent already in December", "se puede enviar ya en diciembre", "можна надіслати вже у грудні", "можно отправить уже в декабре")),
    ("sus.mzp.leaving note", "the new registration after the processing", ("po jego przetworzeniu", "after it has been processed", "una vez procesada la baja", "після його обробки", "после его обработки")),
    ("sus.mzp.registration_in_january note", "who moves in waits for the revenue of the year", ("lepiej poczekać do stycznia", "better to wait with the ZWUA until January", "conviene esperar a enero", "краще почекати до січня", "лучше подождать до января")),
    ("sus.instalments note", "no condition of paid current contributions in the act", ("nie uzależnia jednak rozpatrzenia wniosku", "does not, however, make the examination of the application depend", "no condiciona el examen de la solicitud", "не ставить розгляд заяви в залежність", "не ставит рассмотрение заявления в зависимость")),
    ("sus.code_change note", "registering the family again is a duty with a term", ("w ciągu 7 dni od zmiany: to już obowiązek z ustawy", "within 7 days after the change: that is a duty set by the act", "dentro de los 7 días siguientes al cambio: eso ya es una obligación legal", "протягом 7 днів після зміни: це вже обов'язок за законом", "в течение 7 дней после изменения: это уже обязанность по закону")),
    ("sus.code_change note", "one registration of a family member is enough", ("ani zgłoszony przez kogoś innego", "nor registered by somebody else", "ni lo haya dado de alta otra persona", "та не зареєстрований кимось іншим", "и не зарегистрирован кем-то другим")),
    ("pit.ryczalt.return_deadline note", "the rest is late already and goes with interest", ("zwykle już spóźniona: lepiej wpłacić ją od razu, z odsetkami", "usually late already: it is better to pay it at once, with interest", "ya fuera de plazo: conviene pagarlo enseguida, con intereses", "зазвичай уже прострочена: її краще сплатити одразу, з пенею", "обычно уже просрочена: её лучше заплатить сразу, с пеней")),
    ("pit.ryczalt.return_deadline note", "the exempt year of a first business is paid over five years", ("po 20% przy zeznaniach za pięć następnych lat", "in parts of 20%, with the returns for the five following years", "en partes del 20%, con las declaraciones de los cinco años siguientes", "частинами по 20%, разом із деклараціями за п'ять наступних років", "частями по 20%, вместе с декларациями за пять следующих лет")),
    ("vat.ue.wdt_zero_rate title", "the exception stands in the title", ("chyba że wyjaśni się to na piśmie", "unless this is explained in writing", "salvo explicación por escrito", "якщо не пояснити це письмово", "если не объяснить это письменно")),
    ("vat.ue.wdt_zero_rate note", "a proper explanation in writing to the head of the office", ("należycie wyjaśni to uchybienie na piśmie naczelnikowi", "properly explains the failure in writing to the head", "explica debidamente la falta por escrito al jefe", "належно пояснить це порушення письмово начальнику", "надлежаще объяснит это упущение письменно начальнику")),
    ("vat.ue.wdt_zero_rate note", "wrong data cost the rate too", ("albo gdy dane o niej są tam błędne", "or when its data there are wrong", "o cuando sus datos son erróneos", "або коли дані про нього там помилкові", "или когда данные о ней там ошибочны")),
    ("vat.ue.wdt_zero_rate note", "the 25th is still in time", ("ten dzień jest jeszcze w terminie", "that day is still in time", "ese día aún está dentro del plazo", "до 25 числа наступного місяця включно", "до 25 числа следующего месяца включительно")),
    ("vat.ue.wdt_zero_rate note", "a day off moves the 25th forward", ("sobota lub dzień wolny od pracy, termin przechodzi na następny dzień roboczy: ordynacja.deadline_shift", "a Saturday, Sunday or public holiday, the deadline moves to the next working day: ordynacja.deadline_shift", "sábado o día no laborable, el plazo pasa al siguiente día hábil: ordynacja.deadline_shift", "субота чи неробочий день, строк переходить на наступний робочий день: ordynacja.deadline_shift", "суббота или нерабочий день, срок переходит на следующий рабочий день: ordynacja.deadline_shift")),
    ("vat.ue.wdt_zero_rate note", "a seller exempt for small sales has no WDT", ("(art. 113) w ogóle nie ma WDT", "(art. 113) has no WDT at all", "(art. 113) no tiene ninguna WDT", "(art. 113), взагалі не має WDT", "(art. 113), вообще нет WDT")),
    ("vat.ue.wdt_zero_rate note", "the exempt seller neither lists the sale nor adds the domestic rate", ("nie podaje w VAT-UE i nie dolicza do niej stawki krajowej", "in VAT-UE and adds no domestic rate to it", "ni le añade el tipo nacional", "не подає у VAT-UE і не додає до нього внутрішньої ставки", "не показывает в VAT-UE и не прибавляет к ней внутреннюю ставку")),
    ("vat.ue.wdt_zero_rate note", "a new means of transport is a WDT for the exempt seller too", ("jest WDT także u takiej firmy", "is a WDT for such a business too", "es WDT también para esa empresa", "є WDT і для такої фірми", "считается WDT и для такой фирмы")),
    ("pit.ryczalt.return_deadline note", "the exempt year only for those who met all its conditions", ("tylko gdy spełnił wszystkie warunki z art. 21 ust. 8", "only when they met all the conditions of art. 21 ust. 8", "solo si cumplió todas las condiciones del art. 21 ust. 8", "лише якщо виконав усі умови з art. 21 ust. 8", "только если выполнил все условия из art. 21 ust. 8")),
    ("pit.ryczalt.return_deadline note", "five employees in every month before the exempt year", ("co najmniej 5 osób na umowie o pracę w przeliczeniu na pełne etaty w każdym miesiącu", "at least 5 people on employment contracts, counted as full-time posts, in every month", "al menos 5 personas con contrato laboral, contadas a jornada completa, en cada mes", "щонайменше 5 людей за трудовим договором у перерахунку на повну ставку в кожному місяці", "не меньше 5 человек по трудовому договору в пересчёте на полную ставку в каждом месяце")),
    ("pit.ryczalt.return_deadline note", "the statement by the last day of January, that day taken in", ("do 31 stycznia roku zwolnienia", "by 31 January of the exempt year", "hasta el 31 de enero del año exento, incluido", "до 31 січня року звільнення включно", "до 31 января года освобождения включительно")),
    ("late-jpk-or-payment a", "first look for the official receipt, also with whoever did the books", ("zapytaj o nie tego, kto prowadził Twoje księgi", "ask whoever did your books for it", "pídaselo a quien llevaba su contabilidad", "запитай про нього того, хто вів твій облік", "спроси о нём того, кто вёл твой учёт")),
    ("late-jpk-or-payment a", "a paper filed late is not sent twice", ("nie wysyłaj dokumentu drugi raz", "do not send the paper a second time", "no envíe el documento por segunda vez", "не надсилай документ удруге", "не отправляй документ второй раз")),
    ("late-jpk-or-payment a", "the search does not cost the day", ("nikt dziś nie odpowiada: nie czekaj", "nobody answers today: do not wait", "nadie le contesta hoy, no espere", "сьогодні ніхто не відповідає: не чекай", "сегодня никто не отвечает: не жди")),
    ("kks.czynny_zal_how note", "first check whether the file really was not sent", ("czy pliku naprawdę nie wysłano: UPO", "whether the file really was not sent: the UPO", "si de verdad no se envió el archivo: el UPO", "чи файл справді не надіслали: UPO", "действительно ли файл не отправили: UPO")),
    ("kks.czynny_zal_how note", "the search does not cost the day", ("nie ma UPO dziś, plik wysyła się dziś", "no UPO today, the file is sent today", "si hoy no aparece el UPO, el archivo se envía hoy", "немає UPO сьогодні, файл надсилають сьогодні", "нет UPO сегодня, файл отправляют сегодня")),
    ("vat.ue.wdt_zero_rate note", "the other conditions stay", ("nie zastąpi warunków", "does not replace the conditions", "no sustituye las condiciones", "не замінить умов", "не заменит условий")),
    ("vat.ue.wdt_zero_rate note", "not for services and purchases", ("Usług i zakupów to nie dotyczy", "Services and purchases are not covered", "No se aplica a servicios ni a compras", "Послуг і покупок це не стосується", "Услуг и покупок это не касается")),
    ("pomoc.de_minimis_papers note", "3 years before the day of the application", ("z 3 lat przed dniem wniosku", "from the 3 years before the day of the application", "de los 3 años anteriores al día de la solicitud", "за 3 роки перед днем заяви", "за 3 года перед днём заявления")),
    ("pomoc.de_minimis_papers note", "the tax office may give relief that is no state aid", ("ulgę, która pomocą publiczną nie jest", "relief that is not state aid", "un beneficio que no es ayuda pública", "пільгу, яка не є державною допомогою", "льготу, которая не является государственной помощью")),
    ("pomoc.de_minimis_papers note", "no such relief until the papers are in", ("takiej ulgi udzielić nie może", "it may not give such relief", "no puede conceder ese beneficio", "надати таку пільгу не може", "дать такую льготу нельзя")),
    ("pomoc.de_minimis_papers note", "the form stays in 2028", ("formularz zostaje", "the form stays", "el formulario se mantiene", "формуляр залишається", "формуляр остаётся")),
    ("ordynacja.instalments note", "the papers of de minimis aid", ("co wtedy dołączyć: pomoc.de_minimis_papers", "what to attach then: pomoc.de_minimis_papers", "qué adjuntar entonces: pomoc.de_minimis_papers", "що тоді додати: pomoc.de_minimis_papers", "что тогда приложить: pomoc.de_minimis_papers")),
    ("pomoc.de_minimis_papers note", "back from the day of the application, not calendar years", ("nie kalendarzowo", "not as calendar years", "no por años naturales", "а не календарно", "а не календарно")),
    ("pomoc.de_minimis_papers note", "a statement when there was no aid", ("że nie było żadnej", "that there was none", "de que no hubo ninguna", "що не було жодної", "что не было никакой")),
    ("pomoc.de_minimis_papers note", "the contribution holiday is such aid", ("też są pomocą de minimis", "is de minimis aid too", "también son ayuda de minimis", "теж є допомогою de minimis", "тоже помощь de minimis")),
    ("pomoc.de_minimis_papers note", "two of the papers are asked for by ZUS, not by the act", ("tych papierów ustawa nie wymienia", "the act does not name these papers", "la ley no menciona estos documentos", "цих паперів закон не називає", "этих бумаг закон не называет")),
    ("sus.instalments_summons note", "the time in the summons counts", ("termin wpisany w wezwaniu", "The time written in the summons", "el plazo escrito en el requerimiento", "строк, вписаний у вимозі", "срок, вписанный в требовании")),
    ("sus.instalments_summons note", "unexamined, and the interest runs", ("bez rozpoznania", "unexamined", "sin examinar", "без розгляду", "без рассмотрения")),
    ("zus-instalments a", "ZUS need not agree", ("ale nie musi", "but need not", "pero no está obligado", "але не зобов'язаний", "но не обязан")),
    ("zus-instalments a", "one late instalment and all is due", ("cała reszta jest do zapłaty od razu", "all the rest is due at once", "todo el resto se debe pagar de inmediato", "весь залишок треба сплатити одразу", "весь остаток надо уплатить сразу")),
    ("sus.code_change note", "waiting for the program does not move the legal day", ("nie przesuwa ostatniego dnia z ustawy", "does not move the last day set by the act", "no aplaza el último día que fija la ley", "не переносить останнього дня, названого в законі", "не переносит последний день, названный в законе")),
    ("sus.code_change note", "ZZA for those with health insurance only", ("składa ZZA zamiast ZUA", "files ZZA instead of ZUA", "presenta la ZZA en lugar de la ZUA", "подає ZZA замість ZUA", "подаёт ZZA вместо ZUA")),
    ("sus.code_change note", "the late sickness insurance is said with care", ("ZUS może uznać chorobowe dopiero", "ZUS may count the sickness insurance only", "ZUS puede considerar que ese seguro solo vale", "ZUS може визнати страхування лише", "ZUS может признать страхование только")),
    ("sus.code_change note", "the old sickness insurance ends no earlier than the day of filing", ("nie wcześniej jednak niż od dnia, w którym ZWUA złożono", "but not earlier than the day the ZWUA was filed", "pero no antes del día en que esta se presentó", "але не раніше дня, коли ZWUA подано", "но не раньше дня, когда ZWUA подано")),
    ("sus.code_change note", "family members: advice and not law", ("Rada, nie przepis: po zmianie kodu", "Advice, not law: after the change of the code", "Consejo, no norma: tras el cambio de código", "Порада, не припис закону: після зміни коду", "Совет, не норма закона: после смены кода")),
    ("sus.mzp.registration_in_january note", "waiting for the program does not move the end of January", ("nie przesuwa końca stycznia", "does not move the end of January", "no aplaza el fin de enero", "не переносить кінця січня", "не переносит конец января")),
    ("sus.mzp.registration_in_january note", "a late registration costs the relief of the year", ("ZUS odmawia ulgi na ten rok", "is refused the relief for that year", "le niega el beneficio de ese año", "ZUS відмовляє в пільзі на цей рік", "ZUS отказывает в льготе на этот год")),
    ("sus.mzp.registration_in_january note", "a right that begins in another month has its seven days", ("zaczyna się w innym miesiącu, jest na to 7 dni", "begins in another month, there are 7 days", "empieza en otro mes, hay 7 días", "починається в іншому місяці, на це є 7 днів", "начинается в другом месяце, на это есть 7 дней")),
    ("zus-instalments a", "after a late instalment the rest comes with interest", ("do zapłaty od razu, z odsetkami", "due at once, with interest", "pagar de inmediato, con intereses", "сплатити одразу, з пенею", "уплатить сразу, с пеней")),
    ("zus-instalments a", "no prolongation fee after a disaster or an unforeseen event", ("chyba że powodem była klęska żywiołowa lub wypadek losowy", "unless the reason was a natural disaster or an unforeseen event", "salvo que la causa haya sido una catástrofe natural o un suceso fortuito", "хіба що причиною було стихійне лихо чи непередбачена подія", "если только причиной не были стихийное бедствие или непредвиденное событие")),
    ("pit.car.limit_other note", "a firm that rents cars out", ("wynajem", "renting", "alquiler o leasing", "в оренду", "в аренду")),
    ("pit.car.lease_limit note", "a rental under six months", ("mniej niż 6 miesięcy", "less than 6 months", "menos de 6 meses", "менше ніж на 6 місяців", "меньше чем на 6 месяцев")),
    ("pit.car.lease_limit note", "a contract signed before 2026", ("sprzed 2026", "before 2026", "anterior a 2026", "до 2026", "до 2026")),
    ("vat.car.full note", "as a rule", ("Zwykle", "As a rule", "Por regla general", "Зазвичай", "Обычно")),
    ("vat.car.full note", "cars for resale", ("odsprzedaży", "resale", "reventa", "перепродажу", "перепродажи")),
    ("vat.car.full note", "ten persons", ("10 osób", "10 persons", "10 personas", "10 осіб", "10 человек")),
    ("vat.car.log note", "the confirmation of another driver's entries", ("potwierdza", "confirms", "confirma", "підтверджує", "подтверждает")),
    ("pit.form.flat_due_day title", "a day of the month", ("dzień miesiąca", "day of the month", "día del mes", "день місяця", "день месяца")),
    ("pit.form.ryczalt_due_day title", "a day of the month", ("dzień miesiąca", "day of the month", "día del mes", "день місяця", "день месяца")),
    ("pit.form.ryczalt_due_day title", "the day for choosing", ("zgłosić wybór ryczałtu", "report choosing ryczałt", "comunicar la elección de ryczałt", "повідомити про вибір ryczałt", "сообщить о выборе ryczałt")),
    ("pit.form.ryczalt_due_day note", "choosing is not paying", ("dzień wyboru, nie zapłaty", "for choosing, not for paying", "para elegir, no para pagar", "день вибору, а не сплати", "день выбора, а не оплаты")),
    ("pit.form.ryczalt_due_day note", "where the day for paying stands", ("pit.ryczalt.payment_due_day",) * 5),
    ("pit.ryczalt.payment_due_day title", "pay by, in the next month", ("do kiedy zapłacić, dzień następnego miesiąca", "by when to pay it, day of the next month", "hasta cuándo pagarlo, día del mes siguiente", "до якого числа сплатити, день наступного місяця", "до какого числа платить, день следующего месяца")),
    ("pit.ryczalt.payment_due_day note", "that day is still in time", ("w tym dniu jest jeszcze w terminie", "on that day is still in time", "ese mismo día aún está dentro del plazo", "в цей день ще вчасна", "в этот день ещё вовремя")),
    ("pit.ryczalt.payment_due_day note", "December, the day itself taken in", ("do 20 stycznia włącznie", "by 20 January, that day included", "hasta el 20 de enero inclusive", "до 20 січня включно", "до 20 января включительно")),
    ("pit.ryczalt.payment_due_day note", "the last quarter in January too", ("za ostatni kwartał też w styczniu", "for the last quarter in January too", "por el último trimestre también en enero", "за останній квартал теж у січні", "за последний квартал тоже в январе")),
    ("pit.ryczalt.return_deadline title", "PIT-28, file by", ("PIT-28: do kiedy złożyć", "PIT-28: by when to file", "PIT-28: hasta cuándo presentar", "PIT-28: до якого числа подати", "PIT-28: до какого числа подать")),
    ("pit.ryczalt.return_deadline note", "that day is still in time", ("w tym dniu jest jeszcze w terminie", "on that day is still in time", "ese mismo día aún está dentro del plazo", "в цей день, ще вчасна", "в этот день, ещё вовремя")),
    ("pit.ryczalt.return_deadline note", "an earlier one counts from the first day", ("liczy się jak złożone 15 lutego", "counts as filed on 15 February", "cuenta como presentada el 15 de febrero", "вважається поданою 15 лютого", "считается поданной 15 февраля")),
    ("pit.ryczalt.return_deadline note", "no day of its own for the rest", ("ustawa nie podaje osobnego dnia", "the act names no day of its own", "la ley no fija un día propio", "закон не називає окремого дня", "закон не называет отдельного дня")),
    ("zus-pit-december-2026 a", "ryczałt by the same day", ("ryczałt, w tym samym terminie", "by the same day", "el ryczałt en su lugar, en el mismo plazo", "ryczałt, у той самий строк", "ryczałt, в тот же срок")),
    ("sus.correction_limit title", "a ceiling, not a time to wait", ("przez ile lat", "for how many years", "durante cuántos años", "протягом скількох років", "в течение скольких лет")),
    ("pit.form.change_before_due_day note", "revenue that ryczałt excludes", ("pit.ryczalt.not_for",) * 5),
    ("pit.flat.rate note", "the solidarity levy", ("pit.solidarity_levy",) * 5),
    ("pit.flat.health_deduction_limit_2027 title", "costs or deduction", ("kosztach lub odliczeniu", "costs or deducted", "gasto o deducción", "витратах чи відрахуванні", "расходах или вычете")),
    ("pit.ryczalt.not_for note", "lost in the middle of the year", ("ust. 3",) * 5),
    ("pit.ryczalt.not_for note", "a temporary exemption", ("okresowe zwolnienie", "temporary exemption", "exención temporal", "тимчасове звільнення", "временное освобождение")),
    ("pit.ryczalt.related_rent_2027 note", "accommodation too", ("zakwaterowania", "accommodation", "alojamiento", "розміщення гостей", "размещения гостей")),
    ("zdr.ryczalt.base_by_revenue note", "revenue less the social contributions", ("po odjęciu", "taken off", "después de restar", "після відрахування", "после вычета")),
    ("sus.start_relief.months note", "who counts from the next month", ("https://www.biznes.gov.pl/pl/portal/00285",) * 5),
    ("vat.cash_register.paid_by_bank note", "the buyer only for goods sent", ("pocztą lub kurierem także", "by post or courier also", "correo o mensajería, también", "поштою чи кур'єром, також", "почтой или курьером, также")),
    ("vat.cash_register.no_return_after_duty title", "only the exemption by amount", ("kwotowego", "by amount", "por importe", "за сумою", "по сумме")),
    ("vat.cash_register.no_return_after_duty note", "the bank payment still works", ("vat.cash_register.paid_by_bank",) * 5),
    ("ksef.exceptions_by_decree note", "self-billing", ("samofakturowanie", "self-billing", "autofacturación", "самофактурування", "самофактурирование")),
    ("ksef.offline_send_by note", "a certificate in advance", ("wcześniej", "in advance", "de antemano", "заздалегідь", "заранее")),
    ("vat.exemption_return_after title", "losing or giving up", ("utraty lub rezygnacji", "losing or giving it up", "pérdida o renuncia", "втрати чи відмови", "потери или отказа")),
    ("vat.exemption_own_goods_abroad_2027 note", "not for the sales of 2026", ("za 2026", "of 2026", "ventas de 2026", "за 2026", "за 2026")),
    ("exchange_rates.vat note", "an import of services: not the day of the seller's invoice", ("nie faktura zagranicznego sprzedawcy", "not the invoice of the foreign seller", "no la factura del vendedor extranjero", "не фактура закордонного продавця", "не фактура зарубежного продавца")),
    ("exchange_rates.vat note", "the import of services is a reading", ("to odczytanie art. 31a", "a reading of art. 31a", "una lectura del art. 31a", "це прочитання art. 31a", "это прочтение art. 31a")),
    ("exchange_rates.vat note", "back to the basic rules for 12 months", ("po rezygnacji zasady podstawowe", "after giving them up, the basic rules", "tras renunciar a ellas, las reglas básicas", "після відмови від них основні правила", "после отказа от них основные правила")),
    ("exchange_rates.pit note", "a loss on ryczałt", ("na ryczałcie ujemna zmniejsza", "on ryczałt a loss reduces", "en el ryczałt la negativa reduce", "на ryczałt від'ємна зменшує", "на ryczałt отрицательная уменьшает")),
    ("car-costs a", "a contract signed before 2026", ("sprzed 2026", "before 2026", "anterior a 2026", "до 2026", "до 2026")),
    ("car-costs a", "it is not settled", ("nie jest rozstrzygnięte", "not settled", "no está resuelto", "ясності немає", "ясности нет")),
    ("car-costs a", "the insurance", ("{pit.car.insurance_limit}",) * 5),
    ("flat-or-ryczalt-loses a", "the child relief", ("ulgi na dzieci", "child relief", "deducción por hijos", "пільгу на дітей", "вычет на детей")),
    ("flat-or-ryczalt-loses a", "the tax-reducing amount, on both forms", ("kwoty zmniejszającej podatek: należą do skali", "tax-reducing amount: they belong", "reduce el impuesto: corresponden a la escala", "зменшує податок: вони належать", "уменьшающей налог: они относятся")),
    ("flat-or-ryczalt-loses a", "revenue less the social contributions", ("po odjęciu składek", "after the social contributions", "restadas las cotizaciones sociales", "після відрахування соціальних", "после вычета социальных")),
    ("jdg-pension-student a", "a disability", ("umiarkowany lub znaczny", "moderate or severe", "moderado o grave", "помірний чи значний", "умеренная либо значительная")),
    ("jdg-pension-student a", "the tax card", ("karcie podatkowej", "tax card", "cuota fija", "податковій картці", "налоговой карте")),
    ("cash-register a", "the list is not complete", ("nie jest pełna lista", "not the full list", "No es la lista completa", "не повний перелік", "не полный список")),
    ("cash-register a", "the buyer only for goods sent", ("przy wysyłce także kto kupił", "for goods also who bought", "en el envío también quién compró", "для товару також хто купив", "для товара также кто купил")),
    ("cash-register a", "an exempt kind of sale", ("rodzaj sprzedaży jest zwolniony", "kind of sale is exempt", "tipo de venta está exento", "звільнений сам вид продажу", "освобождён сам вид продажи")),
    ("ksef-who-stays-outside a", "self-billing without a NIP", ("bez NIP", "without a NIP", "sin NIP", "без NIP", "без NIP")),
    ("ksef-does-not-work a", "a certificate in advance", ("zawczasu", "in advance", "con antelación", "заздалегідь", "заранее")),
    ("vat.correction.seller_less_outside note", "no confirmation when the buyer knows", ("ust. 15 pkt 6",) * 5),
    ("vat.correction.seller_less_ksef note", "a correction issued offline", ("ust. 13b", "ust. 13b", "ust. 13b", "ust. 13b", "ust. 13b")),
    ("vat.correction.seller_more note", "it is a reading, not the words of the act", ("Zwykłe odczytanie", "usually read", "Lectura habitual", "зазвичай читають", "обычно читают")),
    ("pit.correction.revenue note", "an obvious slip goes back", ("oczywista omyłka", "obvious slip", "error evidente", "очевидна помилка", "очевидная ошибка")),
    ("suspension.who note", "staff on parental leave", ("wychowawczym", "childcare", "excedencia por cuidado de hijos", "для догляду за дитиною", "по уходу за ребёнком")),
    ("suspension.vat_return note", "a service bought abroad", ("z zagranicy", "from abroad", "del extranjero", "з-за кордону", "из-за границы")),
    ("suspension.vat_register note", "the dates from 2027", ("datami", "in dates", "con fechas", "датами", "датами")),
    ("suspension.health_cover note", "only without another title", ("bez innego tytułu", "no other title", "sin otro motivo de seguro", "без іншої підстави", "без другого основания")),
    ("suspend-business a", "a month suspended in part", ("zdrowotna jest cała", "due in full", "se debe entera", "платять повністю", "платят целиком")),
    ("suspend-business a", "a service bought abroad", ("z zagranicy", "bought abroad", "del extranjero", "з-за кордону", "из-за границы")),
    ("vat.bad_debt.seller_conditions note", "a private buyer", ("osoba prywatna", "private person", "es un particular", "приватна особа", "частное лицо")),
    ("vat.bad_debt.buyer_days note", "paid by the end of the period", ("do ostatniego dnia okresu", "by the last day of the period", "el último día del periodo", "до останнього дня періоду", "до последнего дня периода")),
    ("pit.bad_debt.conditions note", "not for a private or related buyer", ("firmie powiązanej", "related firm", "empresa vinculada", "пов'язаній фірмі", "связанной фирме")),
    ("client-does-not-pay a", "no relief in PIT for a private client", ("w PIT ulgi nie ma", "in PIT there is no relief", "en el PIT no hay este ajuste", "в PIT пільги немає", "в PIT льготы нет")),
    ("kks.czynny_zal_how note", "the interest stays", ("nie z odsetek", "not from interest", "no de los intereses", "не від пені", "не от пени")),
    ("kks.payment_late note", "the act sets no number of times", ("nie podaje", "does not say", "la ley no dice", "не каже", "не говорит")),
    ("vat.declaration.exempt_seller note", "a service bought abroad", ("z zagranicy", "from abroad", "del extranjero", "з-за кордону", "из-за границы")),
    ("pit.advance_up_to_1000 note", "not the simplified advances", ("pit.advance_simplified",) * 5),
    ("month-without-sales a", "simplified advances", ("zaliczki uproszczone", "simplified advances", "anticipos simplificados", "спрощені аванси", "упрощённые авансы")),
    ("month-without-sales a", "an exempt firm that bought abroad", ("chyba że kupiła", "unless it bought", "salvo que haya comprado", "хіба що купила", "разве что купила")),
    ("oss.which_sales note", "ordinary services stay in Poland", ("ma zwykle polski VAT", "usually has Polish VAT", "normalmente lleva VAT polaco", "зазвичай має польський VAT", "обычно облагается польским VAT")),
    ("oss.return note", "no move from a Saturday", ("nie przesuwa się z soboty", "does not move from a Saturday", "no se traslada por caer en sábado", "не переносять із суботи", "не переносят с субботы")),
    ("sell-to-eu-consumers a", "OSS binds below the limit from 2027", ("poniżej limitu", "below the limit", "por debajo del límite", "нижче ліміту", "ниже лимита")),
    ("quarterly.pit_advances note", "no notice in advance in PIT", ("nie zawiadamia się z góry", "is not told in advance", "No se avisa de antemano", "наперед не повідомляють", "заранее не уведомляют")),
    ("quarterly.vat_who note", "a notice in advance in VAT", ("trzeba zawiadomić z góry", "must be told in advance", "hay que avisar a la oficina de antemano", "треба повідомити наперед", "нужно уведомить заранее")),
    ("settle-quarterly a", "ZUS stays monthly", ("ZUS zostaje miesięczny", "ZUS stays monthly", "mensuales ZUS", "ZUS лишається щомісячним", "ZUS остаётся ежемесячным")),
    ("refund.zus_set_against note", "ZUS needs an application", ("trzeba wniosku o zwrot", "an application for a refund is needed", "hace falta solicitar la devolución", "потрібна заява про повернення", "нужно заявление о возврате")),
    ("refund.tax_set_against note", "tax comes back without one", ("Wniosku o zwrot zwykle nie trzeba", "Usually no application", "Normalmente no hace falta", "зазвичай не потрібна", "обычно не нужно")),
    ("pit.revenue_day.done note", "December work, January invoice", ("przychód grudnia", "revenue of December", "ingreso de diciembre", "виручка грудня", "выручка декабря")),
    ("vat.prepayment_day note", "VAT although no revenue yet", ("w PIT przychodu jeszcze nie ma", "no revenue in PIT yet", "en el PIT todavía no hay ingreso", "в PIT виручки ще немає", "в PIT выручки ещё нет")),
    ("refund.vat_days note", "no taxed sale, a longer wait", ("bez sprzedaży za granicę", "no sale abroad", "sin ventas al extranjero", "без продажу за кордон", "без продажи за границу")),
    ("correct-an-invoice a", "outside KSeF only after the confirmation", ("po potwierdzeniu odbioru", "receipt is confirmed", "tras la confirmación de recepción", "після підтвердження отримання", "после подтверждения получения")),
    ("vat.correction.in_ksef note", "an old invoice too, for whoever is bound to KSeF", ("art. 106ga ust. 1",) * 5),
    ("vat.correction.in_ksef note", "small sales outside KSeF until the end of 2026", ("ksef.outside_limit_2026",) * 5),
    ("vat.correction.seller_less_outside note", "the period in which both conditions were met", ("ust. 15b",) * 5),
    ("pit.correction.revenue note", "no invoice, another document", ("innego dokumentu", "another document", "otro documento", "іншого документа", "другого документа")),
    ("pit.correction.cost note", "no invoice, another document", ("innego dokumentu", "another document", "otro documento", "іншого документа", "другого документа")),
    ("suspension.who note", "parental leave together with work", ("z pracą w tej firmie", "with work for this business", "con trabajo en esa empresa", "з роботою в цій фірмі", "с работой в этой фирме")),
    ("suspension.start_and_end note", "a day before the application", ("wcześniejszy niż dzień", "earlier than the day", "anterior al día", "раніший, ніж день", "раньше дня")),
    ("suspension.start_and_end note", "no work from that day", ("naprawdę nie działać", "must really not work", "no puede tener actividad real", "справді не працювати", "действительно не работать")),
    ("suspension.start_and_end note", "resuming on another day", ("chyba że przedsiębiorca", "unless the entrepreneur", "salvo que el empresario", "хіба що підприємець", "если предприниматель не подаст")),
    ("suspension.allowed title", "old debts have to be paid", ("trzeba płacić", "must be paid", "debe pagar", "треба платити", "надо платить")),
    ("suspension.zus_part_month note", "a higher declared base stays", ("wyższą podstawę", "a higher base", "base mayor", "вищу базу", "базу выше")),
    ("suspension.resume_zus note", "the start relief has run out", ("po raz pierwszy", "for the first time", "por primera vez", "вперше", "впервые")),
    ("suspend-business a", "a day before the application", ("wcześniejszego niż wniosek", "earlier than the application", "anterior a la solicitud", "ранішого за заяву", "раньше заявления")),
    ("suspend-business a", "old debts have to be paid", ("trzeba płacić", "must be paid", "hay que pagarlas", "треба платити", "надо платить")),
    ("vat.bad_debt.paid_later title", "the seller owes the VAT again", ("trzeba znowu wykazać", "is due again", "otra vez el VAT", "знову показують", "снова показывают")),
    ("pit.bad_debt.buyer note", "a debtor with a loss", ("Przy stracie", "With a loss", "Con pérdida", "При збитку", "При убытке")),
    ("client-does-not-pay a", "the debtor raises the PIT base", ("niezapłacony koszt", "unpaid cost", "gasto no pagado", "неоплачені витрати", "неоплаченный расход")),
    ("client-does-not-pay a", "a client taxed abroad", ("podatek dochodowy w Polsce", "income tax in Poland", "impuesto sobre la renta en Polonia", "податок на доходи в Польщі", "подоходный налог в Польше")),
    ("ordynacja.paid_on note", "an account abroad", ("zagranicznym banku", "foreign bank", "banco o entidad de pago extranjeros", "закордонному банку", "заграничном банке")),
    ("ordynacja.instalments note", "the rules on state aid", ("de minimis",) * 5),
    ("sus.instalments note", "interest after a refusal", ("po odmowie", "after a refusal", "tras una denegación", "після відмови", "после отказа")),
    ("kks.jpk_late note", "a file never sent is graver", ("Niewysłanie", "Not sending", "No enviar el registro en absoluto", "Зовсім не надіслати", "Вовсе не отправить")),
    ("kks.payment_late note", "tax withheld from employees", ("pobrany od pracowników", "withheld from employees", "retenido a los empleados", "утриманим із працівників", "удержанным с работников")),
    ("late-jpk-or-payment a", "the letter on the day of the late file", ("tego samego dnia", "on the same day", "el mismo día", "того самого дня", "в тот же день")),
    ("late-jpk-or-payment a", "tax withheld from employees", ("pobrany od pracowników", "withheld from employees", "retenido a los empleados", "утриманий із працівників", "удержанный с работников")),
    ("vat.declaration.exempt_seller note", "goods from the EU above the limit", ("ust. 8",) * 5),
    ("month-without-sales a", "goods from abroad too", ("usługę lub towar", "a service or goods", "un servicio o un bien", "послугу чи товар", "услугу или товар")),
    ("month-without-sales a", "advances of employees", ("{pit.withheld_due_day}",) * 5),
    ("pit.advance_simplified note", "no income in either earlier return", ("30 000 zł",) * 5),
    ("pit.advance_simplified note", "the health contribution on the flat tax", ("ust. 6j",) * 5),
    ("sus.dra_every_month note", "reports in the month of the contribution holiday", ("ust. 2fa",) * 5),
    ("oss.limit_goods_from_poland_2027 note", "electronic services still count", ("Usługi elektroniczne", "Electronic", "servicios electrónicos", "Електронні", "Электронные")),
    ("oss.which_sales note", "a live lesson has the VAT of the client's country", ("na żywo przez internet", "live over the internet", "en directo por internet", "наживо через інтернет", "вживую через интернет")),
    ("oss.over_limit note", "a small firm with an EX number", ("art. 113b",) * 5),
    ("oss.what_it_is note", "the day by which the first sale is still covered", ("art. 57d",) * 5),
    ("oss.what_it_is note", "goods sent to a firm without an EU VAT number", ("poza towarem", "except goods", "salvo los bienes", "крім товару", "кроме товара")),
    ("oss.own_choice note", "proof of the VAT notice abroad", ("art. 22a ust. 4",) * 5),
    ("oss.own_choice note", "the notice before Polish VAT comes back", ("przed początkiem miesiąca", "before the beginning of the month", "antes de que empiece el mes", "до початку місяця", "до начала месяца")),
    ("oss.registration_is_choice_2027 note", "leaving OSS does not bring Polish VAT back at once", ("nie przywraca", "does not bring", "no devuelve", "не повертає", "не возвращает")),
    ("sell-to-eu-consumers a", "electronic services still count from 2027", ("usługi elektroniczne jak dotąd", "electronic services as before", "los servicios electrónicos como hasta ahora", "електронні послуги, як і досі", "электронные услуги, как и раньше")),
    ("sell-to-eu-consumers a", "a live lesson has the VAT of the client's country", ("na żywo przez internet", "live over the internet", "en directo por internet", "наживо через інтернет", "вживую через интернет")),
    ("sell-to-eu-consumers a", "a small firm with an EX number", ("numer EX", "EX number", "número EX", "номер EX", "номер EX")),
    ("quarterly.small_taxpayer_2027 note", "agents paid by commission", ("197 000 zł",) * 5),
    ("quarterly.vat_not_for note", "an old firm that has just registered", ("w starej firmie", "in an old firm", "en una empresa antigua", "у старій фірмі", "в старой фирме")),
    ("quarterly.vat_not_for note", "back to quarters after an import or a finding", ("4b",) * 5),
    ("quarterly.vat_not_for note", "the 12 and 6 months run from the end of the quarter", ("licząc od końca kwartału", "after the end of the quarter", "contados desde el fin del trimestre", "рахуючи від кінця кварталу", "считая с конца квартала")),
    ("quarterly.vat_back_to_monthly note", "the day of the notice that ends the cash method", ("do końca ostatniego kwartału", "by the end of the last quarter", "antes de que termine el último trimestre", "до кінця останнього кварталу", "до конца последнего квартала")),
    ("quarterly.vat_back_to_monthly note", "the cash method has to be given up first", ("zrezygnować", "give it up", "renunciar", "відмовитися", "отказаться")),
    ("settle-quarterly a", "advances of employees stay monthly", ("od pracowników", "from employees", "retenidos a los empleados", "з працівників", "с работников")),
    ("refund.pit_return_days note", "a return sent in January", ("15 lutego", "15 February", "15 de febrero", "15 лютого", "15 февраля")),
    ("refund.corrected_return note", "a correction filed before October 2026", ("1.10.2026", "1.10.2026", "1 de octubre de 2026", "1.10.2026", "1.10.2026")),
    ("refund.vat_days note", "only foreign clients, the usual term", ("tylko za granicę", "only abroad", "solo al extranjero", "лише за кордон", "только за границу")),
    ("overpaid-tax-or-zus a", "a sale abroad keeps the usual term", ("ani sprzedaży za granicę", "no sale abroad", "ni ventas al extranjero", "ні продажу за кордон", "и продажи за границу")),
    ("overpaid-tax-or-zus a", "a late application for the yearly health contribution", ("gdy się spóźnisz, ZUS rozliczy", "if you are late, ZUS settles", "si usted se retrasa, ZUS liquidará", "якщо запізнишся, ZUS зарахує", "если опоздаешь, ZUS зачтёт")),
    ("pit.revenue_day.no_invoice note", "a loan is not revenue", ("Pożyczka", "A loan", "Un préstamo", "Позика", "Заём")),
    ("vat.prepayment_day note", "work done in the month of the payment", ("w tym samym miesiącu", "in the same month", "en el mismo mes", "в тому самому місяці", "в том же месяце")),
    ("which-month-is-revenue a", "the cash method only for firms", ("tylko przy sprzedaży firmom", "only for sales to firms", "solo funciona en las ventas a empresas", "лише при продажу фірмам", "только при продаже фирмам")),
    ("vat.split_payment.obligatory_above note", "exactly the threshold is not above it", ("równo 15 000", "exactly 15,000", "15 000 zł exactos todavía no obligan", "рівно 15 000", "ровно 15 000")),
    ("vat.split_payment.list_2027 note", "parts of computers come in", ("komputery i części do nich, drukarki", "computers and parts for them, printers", "ordenadores y sus piezas, impresoras", "комп'ютери і частини до них, принтери", "компьютеры и части к ним, принтеры")),
    ("vat.split_payment.obligatory_above note", "no words on the invoice, the duty stays", ("nie zwalnia kupującego", "does not free the buyer", "no libera al comprador", "не звільняє покупця", "не освобождает покупателя")),
    ("vat.split_payment.buyer_penalty note", "the seller settled all the VAT", ("Sankcji nie ma, gdy sprzedawca rozliczył cały VAT", "There is none when the seller settled all the VAT", "No hay sanción cuando el vendedor liquidó ante la oficina tributaria todo el VAT", "Санкції немає, коли продавець відзвітував податковій за весь VAT", "Санкции нет, когда продавец отчитался перед налоговой за весь VAT")),
    ("vat.split_payment.seller_penalty note", "the buyer paid by split payment anyway", ("Sankcji nie ma, gdy kupujący i tak zapłacił ten VAT w podzielonej płatności", "There is no sanction when the buyer paid this VAT by split payment anyway", "No hay sanción cuando el comprador pagó de todos modos ese VAT con pago dividido", "Санкції немає, коли покупець і так сплатив цей VAT розділеним платежем", "Санкции нет, когда покупатель и так уплатил этот VAT раздельным платежом")),
    ("vat.split_payment.list_transition note", "paid only in 2027: a reading", ("albo na nowej liście (odczytanie)", "or on the new one (a reading)", "o en la nueva (una lectura)", "або в новому списку (це прочитання)", "или в новом списке (это прочтение)")),
    ("vat.split_payment.list_transition note", "paid only in 2027: either list binds", ("bezpiecznie jest zapłacić w podzielonej płatności, gdy pozycja jest na starej albo na nowej liście", "it is safe to pay by split payment when the item is on the old list or on the new one", "lo seguro es pagar con pago dividido cuando la línea está en la lista anterior o en la nueva", "безпечно заплатити розділеним платежем, коли позиція є в старому або в новому списку", "безопасно заплатить раздельным платежом, когда позиция есть в старом или в новом списке")),
    ("vat.split_payment.list_transition note", "the old list only for what is on it", ("Gdy pozycja jest tylko na nowej liście albo gdy", "When the item is only on the new list, or when", "Cuando la línea está solo en la lista nueva, o cuando", "Коли позиція є тільки в новому списку або коли", "Когда позиция есть только в новом списке или когда")),
    ("vat.split_payment.release note", "overdue taxes in instalments", ("chyba że są rozłożone na raty", "unless they are in instalments", "salvo que estén en pago a plazos", "хіба що їх розстрочено", "если только они не рассрочены")),
    ("vat.split_payment.protects note", "ordinary interest stays", ("zwykłe odsetki zostają", "ordinary interest stays", "los intereses ordinarios siguen", "звичайна пеня залишається", "обычная пеня остаётся")),
    ("vat.split_payment.protects note", "arrears above twice the VAT to deduct", ("nie działa to, gdy zaległość jest większa niż dwukrotność VAT", "this does not work when the arrears are more than twice the VAT", "no funciona cuando la deuda vencida es mayor que el doble del VAT", "це не діє, коли заборгованість більша за подвоєний VAT", "это не действует, когда задолженность больше удвоенного VAT")),
    ("pit.art22p.split_payment_until_2026 note", "the sanction in VAT stays", ("sankcja w VAT i grzywna zostają", "the sanction in VAT and the fine stay", "la sanción del VAT y la multa siguen", "санкція у VAT і штраф залишаються", "санкция в VAT и штраф остаются")),
    ("split-payment-when a", "the buyer exempt from VAT", ("także gdy masz zwolnienie z VAT", "also when you are exempt from VAT", "también si usted está exento de VAT", "також коли ти звільнений від VAT", "также когда ты освобождён от VAT")),
    ("split-payment-when a", "an invoice without VAT", ("Nie musisz przy fakturze bez kwoty VAT", "You do not have to for an invoice without an amount of VAT", "No es obligatorio con una factura sin importe de VAT", "Не мусиш при фактурі без суми VAT", "Не обязан при фактуре без суммы VAT")),
    ("split-payment-when a", "the old list around New Year", ("a faktura w drugim, także po {from:vat.split_payment.list_transition} działa jeszcze stara", "the invoice in the other, the old one still works also after {from:vat.split_payment.list_transition}", "la factura del otro, también después del {from:vat.split_payment.list_transition} se aplica todavía la anterior", "а фактура в іншому, також після {from:vat.split_payment.list_transition} ще діє старий", "а фактура в другом, также после {from:vat.split_payment.list_transition} ещё действует старый")),
    ("split-payment-when a", "paid only in 2027: either list binds", ("bezpiecznie jest zapłacić tak, jeśli pozycja jest na którejkolwiek z tych list", "it is safe to pay this way if the item is on either list", "lo seguro es pagar así si la línea está en cualquiera de las dos listas", "безпечно заплатити так, якщо позиція є хоча б в одному з цих списків", "безопасно заплатить так, если позиция есть хотя бы в одном из этих списков")),
    ("split-payment-when a", "sold or invoiced in 2026, paid in 2027", ("Gdy sprzedaż albo faktura jest z 2026 r., a płacisz w 2027 r., bezpiecznie", "When the sale or the invoice is of 2026 and you pay in 2027, it is safe", "Cuando la venta o la factura es de 2026 y usted paga en 2027, lo seguro", "Коли продаж або фактура з 2026 року, а платиш у 2027 році, безпечно", "Когда продажа или фактура 2026 года, а платишь в 2027 году, безопасно")),
    ("split-payment-when a", "the seller settled all the VAT", ("chyba że sprzedawca rozliczył cały VAT", "unless the seller settled all the VAT", "salvo que el vendedor haya liquidado ante la oficina tributaria todo el VAT", "хіба що продавець відзвітував податковій за весь VAT", "если только продавец не отчитался перед налоговой за весь VAT")),
    ("vat.buyer_liability.services_2027 note", "only when the buyer had grounds to suppose it", ("Tylko gdy kupujący wiedział lub miał podstawy przypuszczać", "Only when the buyer knew or had grounds to suppose", "solo cuando sabía o tenía motivos para suponer", "Лише коли покупець знав або мав підстави припускати", "Только когда покупатель знал или имел основания предполагать")),
    ("vat.buyer_liability.services_2027 note", "small invoices add up in a month", ("chyba że te usługi od jednego sprzedawcy przekroczyły w miesiącu 50 000", "unless these services from one seller exceeded 50,000", "salvo que esos servicios de un mismo vendedor hayan superado en el mes 50 000", "хіба що ці послуги від одного продавця перевищили за місяць 50 000", "если только эти услуги от одного продавца не превысили за месяц 50 000")),
    ("pit.internet_relief note", "not on the flat tax", ("nie na podatku liniowym", "not on the flat tax", "no en el impuesto lineal", "не на лінійному податку", "не на линейном налоге")),
    ("pit.depreciation_rate_change_2027 note", "not for the return of 2026", ("nie dla zeznania za 2026", "not for the return for 2026", "no para la declaración correspondiente a 2026", "не для декларації за 2026", "не для декларации за 2026")),
    ("pit.depreciation_rate_change_2027 note", "not on ryczałt", ("Nie dla majątku firmy na ryczałcie", "Not for the assets of a business on ryczałt", "No para los bienes de una empresa en el ryczałt", "Не для майна фірми на ryczałt", "Не для имущества фирмы на ryczałt")),
    ("ordynacja.remission_silent_2027 note", "not for instalments", ("nie dla rat", "not for instalments", "no para pagos a plazos", "не для розстрочки", "не для рассрочки")),
    ("ordynacja.remission_silent_2027 note", "a summons ends the silence", ("Milczenie nie działa, gdy urząd w tym czasie wezwie do uzupełnienia", "Silence does not work when the office asks in that time for missing parts", "no equivale a un sí cuando la oficina tributaria pide en ese tiempo completar", "Мовчання не діє, коли податкова за цей час попросить доповнити", "Молчание не действует, когда налоговая за это время попросит дополнить")),
    ("ordynacja.remission_silent_2027 note", "one monthly minimum wage for the whole year", ("Kwota z wniosków z całego roku, razem z odsetkami, nie może przekroczyć jednej miesięcznej płacy minimalnej", "The amount in the requests of the whole year, with interest, may not exceed one monthly minimum wage", "El importe de las solicitudes de todo el año, con los intereses, no puede pasar de un salario mínimo mensual", "Сума із заяв за весь рік, разом із пенею, не може перевищити одну місячну мінімальну зарплату", "Сумма из заявлений за весь год, вместе с пеней, не может превысить одну месячную минимальную зарплату")),
    ("ordynacja.remission_silent_2027 note", "not for ZUS", ("Składek ZUS to nie obejmuje", "ZUS contributions are not covered", "cotizaciones de ZUS no están incluidas", "Внесків ZUS це не охоплює", "Взносов ZUS это не охватывает")),
    ("vat.vehicle_from_eu.from_2027 note", "who files no returns keeps the 14 days", ("Kto deklaracji nie składa i kupuje tylko nowy pojazd, na przykład firma zwolniona z VAT, nadal ma 14 dni", "Whoever files no returns and buys only a new vehicle, for example a business exempt from VAT, still has 14 days", "Quien no presenta declaraciones y compra solo un vehículo nuevo, por ejemplo una empresa exenta de VAT, sigue teniendo 14 días", "Хто декларацій не подає і купує лише новий транспортний засіб, наприклад фірма, звільнена від VAT, і далі має 14 днів", "Кто деклараций не подаёт и покупает только новое транспортное средство, например фирма, освобождённая от VAT, по-прежнему имеет 14 дней")),
    ("vat.vehicle_from_eu.from_2027 note", "a new vehicle from a private person", ("także od osoby prywatnej", "also a private person", "también a un particular", "також у приватної особи", "также у частного лица")),
    ("vat.vehicle_from_eu.until_2026 note", "a new vehicle from a private person", ("także od osoby prywatnej", "also a private person", "también a un particular", "також у приватної особи", "также у частного лица")),
    ("vat.registration.ends_with_ceidg_2027 note", "another activity with VAT", ("Tylko gdy nie zostaje inna działalność z VAT, na przykład wynajem lokalu", "Only when no other activity with VAT is left, for example renting out premises", "Solo cuando no queda otra actividad con VAT, por ejemplo el alquiler de un local", "Лише коли не залишається іншої діяльності з VAT, наприклад здавання приміщення", "Только когда не остаётся другой деятельности с VAT, например сдачи помещения")),
    ("vat.registration.ends_with_ceidg_2027 note", "another activity with VAT keeps the registration", ("gdy zostaje, rejestracja trwa dalej", "if one is left, the registration goes on", "si queda, el registro continúa", "коли залишається, реєстрація триває", "когда остаётся, регистрация продолжается")),
    ("pit.collected_payment.white_list_until_2026 note", "the liability for VAT stays", ("Odpowiedzialność za VAT sprzedawcy przy koncie spoza białej listy zostaje", "The liability for the seller's VAT with an account outside the white list stays", "La responsabilidad por el VAT del vendedor si se paga a una cuenta fuera de la lista blanca sigue", "Відповідальність за VAT продавця при рахунку поза білим списком залишається", "Ответственность за VAT продавца при счёте вне белого списка остаётся")),
    ("pit.collected_payment.white_list_until_2026 note", "only above the threshold, between businesses", ("Gdy przy transakcji między firmami powyżej 15 000 zł", "When in a transaction between businesses above 15,000 zł", "Cuando en una operación entre empresas de más de 15 000 zł", "Коли в угоді між фірмами понад 15 000 zł", "Когда в сделке между фирмами больше 15 000 zł")),
    ("pit.collected_payment.white_list_until_2026 note", "the notice has seven days, for each account", ("nie zawiadomi urzędu w 7 dni od pierwszego przelewu na to konto", "does not notify the tax office within 7 days of the first transfer to that account", "no avisa a la oficina tributaria en el plazo de 7 días desde la primera transferencia a esa cuenta", "не повідомить податкову протягом 7 днів від першого переказу на цей рахунок", "не сообщит налоговой в течение 7 дней с первого перевода на этот счёт")),
    ("pit.collected_payment.white_list_until_2026 note", "the notice does not help with cash", ("nie przy gotówce", "not with cash", "no con efectivo", "не при готівці", "не при наличных")),
    ("what-changes-2027 a", "other exceptions of KSeF stay", ("zostają inne wyjątki", "other exceptions stay", "siguen otras excepciones", "інші винятки залишаються", "другие исключения остаются")),
    ("what-changes-2027 a", "a payment outside a payment account still costs the PIT cost", ("nadal odbiera go zapłata poza rachunkiem", "still does", "todavía lo quita pagar sin usar una cuenta", "далі забирає її оплата поза", "по-прежнему отнимает его оплата вне")),
    ("what-changes-2027 a", "the penalties in VAT stay", ("odpowiedzialność w VAT zostają", "the liability in VAT stay", "la responsabilidad en el VAT siguen", "відповідальність у VAT залишаються", "ответственность в VAT остаются")),
    ("vat.buyer_liability.services_2027 note", "an honest seller's debt", ("Nie ma jej też, gdy dług sprzedawcy nie wziął się z nierzetelnego rozliczania", "There is none either when the seller's debt did not come from dishonest VAT accounting", "Tampoco responde cuando la deuda del vendedor no viene de una liquidación deshonesta", "Немає її і тоді, коли борг продавця не пов'язаний з нечесним розрахунком", "Нет её и тогда, когда долг продавца не связан с нечестным расчётом")),
    ("what-changes-2027 a", "the relief for 2027 of who starts for 2026", ("ma ją też za 2027", "also has it for 2027", "la tiene también para 2027", "має її і за 2027", "имеет её и за 2027")),
    ("what-changes-2027 a", "a receipt with a NIP is no invoice any more", ("paragon z 2027 r. z Twoim NIP zwykle nie zastąpi", "a receipt of 2027 with your NIP usually no longer stands in", "un tique de 2027 con su NIP normalmente no sustituye", "чек 2027 року з твоїм NIP зазвичай не замінить", "чек 2027 года с твоим NIP обычно не заменит")),
    ("what-changes-2027 a", "no invoice for a receipt without the NIP", ("podaj NIP przed wydrukiem paragonu i poproś o fakturę", "give your NIP before the receipt is printed and ask for an invoice", "dé su NIP antes de que se imprima el tique y pida una factura", "назви NIP до друку чека і попроси фактуру", "назови NIP до печати чека и попроси фактуру")),
    ("what-changes-2027 a", "from which sum the buyer of services answers", ("dopiero przy fakturze od 15 000 zł i bez podzielonej", "only with an invoice from 15,000 zł and without split", "solo con una factura desde 15 000 zł y sin pago", "лише при фактурі від 15 000 zł і без розділеного", "только при фактуре от 15 000 zł и без раздельного")),
    ("unregistered.who note", "not in a civil partnership", ("Bez rejestracji nie wolno działać w spółce cywilnej", "Without registration you may not work in a civil partnership", "Sin registro no se puede trabajar en una sociedad civil", "Без реєстрації не можна працювати в spółka cywilna", "Без регистрации нельзя работать в spółka cywilna")),
    ("unregistered.who note", "not a foreigner who is not on the list", ("ani cudzoziemcowi spoza listy w ustawie", "nor as a foreigner who is not on the list in the act", "ni puede hacerlo un extranjero que no figure en la lista de la ley", "і не може іноземець, якого немає у списку закону", "и не может иностранец, которого нет в списке закона")),
    ("unregistered.who note", "some temporary permits are on the list", ("te, które mają go na studia lub jako Niebieską Kartę UE, oraz małżonkowie obywateli polskich", "those who have it for studies or as an EU Blue Card, and the spouses of Polish citizens", "los que la tienen por estudios o como Tarjeta Azul UE, y los cónyuges de ciudadanos polacos", "ті, хто має його для навчання у виші або як Блакитну карту ЄС, і чоловік чи дружина громадянина Польщі", "те, у кого оно для учёбы в вузе или как Голубая карта ЕС, и муж или жена гражданина Польши")),
    ("unregistered.who note", "a work permit alone is not enough", ("Samo zezwolenie na pobyt czasowy i pracę nie wystarcza", "A temporary residence and work permit alone is not enough", "No basta con un permiso de residencia temporal y trabajo", "Самого дозволу на тимчасове проживання і роботу не досить", "Одного разрешения на временное проживание и работу недостаточно")),
    ("unregistered.who note", "a right from an agreement: our reading of the words", ("według słów ustawy też nie wystarcza; to nasze odczytanie", "is not enough either by the wording of the act; this is our reading", "tampoco basta según las palabras de la ley; es nuestra lectura", "за словами закону теж не досить; це наше прочитання", "по словам закона тоже недостаточно; это наше прочтение")),
    ("unregistered.who note", "the government says more", ("mówi szerzej: wolno każdemu, kto może prowadzić JDG na takich zasadach jak Polak, także z kartą CUKR", "speaks more widely: whoever may run a JDG on the same terms as a Polish citizen may do it, also with a CUKR card", "es más amplio: puede hacerlo todo el que pueda tener una JDG en las mismas condiciones que un ciudadano polaco, también con la tarjeta CUKR", "говорить ширше: можна кожному, хто може вести JDG на тих самих умовах, що й поляк, також із карткою CUKR", "говорит шире: можно каждому, кто вправе вести JDG на тех же условиях, что и поляк, также с картой CUKR")),
    ("unregistered.who note", "work with a licence is registered", ("wpisu do rejestru działalności regulowanej, trzeba zarejestrować", "in the register of regulated activity has to be registered", "en el registro de actividades reguladas debe registrarse", "в реєстрі регульованої діяльності, треба зареєструвати", "в реестре регулируемой деятельности, надо зарегистрировать")),
    ("unregistered.limit_passed note", "from the day of passing, not of the application", ("od dnia, w którym limit został przekroczony, a nie od dnia wniosku", "from the day the limit was passed, not from the day of the application", "desde el día en que se superó el límite, no desde el día de la solicitud", "з дня, коли ліміт перевищено, а не з дня заяви", "со дня, когда лимит превышен, а не со дня заявления")),
    ("unregistered.vat note", "some sales have no exemption", ("Zwolnienia nie mają niektóre towary i usługi", "Some goods and services have no exemption", "Algunos bienes y servicios no tienen exención", "Деякі товари й послуги звільнення не мають", "У некоторых товаров и услуг освобождения нет")),
    ("unregistered.zus note", "a contract of mandate has its contributions", ("składki płaci ten, kto zleca pracę", "the one who orders the work registers them with ZUS and pays", "lo da de alta en ZUS y paga las cotizaciones quien encarga el trabajo", "внески платить той, хто замовляє роботу", "взносы платит тот, кто заказывает работу")),
    ("unregistered.pit note", "money received, not money due", ("Inaczej niż w limicie liczą się tu pieniądze otrzymane", "Unlike in the limit, what counts here is the money received", "A diferencia del límite, aquí cuenta el dinero recibido", "Інакше ніж у ліміті, тут рахують гроші, отримані", "Иначе, чем в лимите, здесь считают деньги, полученные")),
    ("unregistered.pit note", "a cost in its own year", ("a koszty odejmuje się w roku, w którym je poniesiono", "costs are deducted in the year in which they were incurred", "los gastos se deducen en el año en que se hicieron", "а витрати відраховують у тому році, в якому їх понесено", "а расходы вычитают в том году, в котором они понесены")),
    ("sick_leave.gainful_work note", "the benefit was lost before that day too", ("Tak było też przed 13.04.2026", "This was so before 13 April 2026 too", "También era así antes del 13 de abril de 2026", "Так було й до 13 квітня 2026", "Так было и до 13 апреля 2026")),
    ("sick_leave.gainful_work note", "a small employer checks only his own sick pay", ("a za czas zasiłku tylko ten, który zgłasza do ubezpieczenia chorobowego ponad 20 osób", "but for the time of the benefit only one who has more than 20 people registered", "por el tiempo de la prestación, solo el que tiene a más de 20 personas", "а за час допомоги лише той, хто має понад 20 людей", "а за время пособия только тот, у кого больше 20 человек")),
    ("sick_leave.gainful_work note", "ZUS settles a doubt", ("zgodnie z jego celem, rozstrzyga ZUS", "was used for its purpose, ZUS settles it", "conforme a su finalidad, decide ZUS", "за його метою, вирішує ZUS", "по его назначению, решает ZUS")),
    ("sick_leave.gainful_work note", "an incidental act", ("Wyjątek: czynność incydentalna", "The exception: an incidental act", "La excepción: un acto ocasional", "Виняток: разова, епізодична дія (czynność incydentalna)", "Исключение: разовое, эпизодическое действие (czynność incydentalna)")),
    ("sick_leave.gainful_work note", "an order of the employer is no reason", ("polecenie pracodawcy taką okolicznością nie jest", "an order of the employer is not such a circumstance", "una orden del empleador no es una circunstancia así", "доручення роботодавця такою обставиною не є", "поручение работодателя таким обстоятельством не является")),
    ("sick_leave.two_titles_2027 note", "the doctor may refuse", ("Lekarz może, ale nie musi się zgodzić", "The doctor may agree but does not have to", "El médico puede aceptar, pero no está obligado", "Лікар може погодитися, але не мусить", "Врач может согласиться, но не обязан")),
    ("sick_leave.two_titles_2027 note", "a leave already written stays", ("zwolnienia już wystawionego dla firmy sam nie znosi", "by itself it does not undo a leave already written", "por sí sola no anula una baja ya emitida", "уже виписаного для фірми сам не скасовує", "уже выписанный для фирмы само не отменяет")),
    ("sick_leave.tell_payer_2027 note", "not a small employer", ("Nie dotyczy to mniejszego pracodawcy", "This does not cover a smaller employer", "No se aplica a un empleador más pequeño", "за якого допомогу виплачує ZUS, це не стосується", "за которого пособия выплачивает ZUS, это не касается")),
    ("kpir.spis_days note", "an empty stock is no exception", ("nie zwalnia firmy, która nic nie ma na stanie", "does not free a business that has nothing in stock", "no libera a la empresa que no tiene existencias", "не звільняє фірму, яка нічого не має на складі", "не освобождает фирму, у которой ничего нет на складе")),
    ("kpir.spis_sheet note", "the cash method and what is not paid", ("Kto stosuje metodę kasową w PIT, odejmuje od wartości niezapłaconą część zakupów od innych firm", "Whoever uses the cash method in PIT takes off the value the unpaid part of purchases from other businesses", "Quien usa el método de caja en el PIT resta del valor la parte no pagada de las compras a otras empresas", "Хто застосовує касовий метод у PIT, зменшує вартість на незаплачену частину закупівель в інших фірм", "Кто применяет кассовый метод в PIT, вычитает из стоимости неоплаченную часть покупок у других фирм")),
    ("kpir.spis_sheet note", "the lower market price", ("a gdy cena rynkowa jest niższa, po rynkowej", "or at the market price when it is lower", "si el de mercado es más bajo, al de mercado", "якщо ринкова ціна нижча, за ринковою", "если рыночная цена ниже, по рыночной")),
    ("kpir.cost_columns note", "the sum leaves two columns out", ("bez 12 i 13", "without 12 and 13", "sin la 12 ni la 13", "без 12 і 13", "без 12 и 13")),
    ("sus.mzp.leaving note", "seven days within the year", ("jest 7 dni od zmiany", "it is 7 days from the change", "o la persona renuncia, son 7 días desde el cambio", "є 7 днів від зміни", "есть 7 дней со дня изменения")),
    ("sus.mzp.leaving note", "the act does not name the loss of the relief", ("nie wymienia osobno utraty ulgi", "does not name the loss of the relief on its own", "no nombra aparte la pérdida de la reducción", "не називає окремо втрати пільги", "не называет отдельно потерю льготы")),
    ("zus.maly_zus_plus.revenue_limit note", "the bill is not law", ("nie jest prawem", "is not law", "no es ley", "не є законом", "не закон")),
    ("maly-zus-plus-2027 a", "whoever loses the relief registers too", ("Kto od stycznia traci ulgę, zgłasza się", "Whoever loses the relief from January registers", "Quien pierde la reducción desde enero se da de alta", "Хто із січня втрачає пільгу, реєструється", "Кто с января теряет льготу, регистрируется")),
    ("sell-without-business a", "not in a civil partnership", ("Nie wolno tak działać w spółce cywilnej", "You may not work this way in a civil partnership", "No se puede trabajar así en una sociedad civil", "Так не можна працювати в spółka cywilna", "Так нельзя работать в spółka cywilna")),
    ("sell-without-business a", "a work permit alone is not enough", ("samo zezwolenie na pobyt czasowy i pracę nie wystarcza", "a temporary residence and work permit alone is not enough", "no basta con un permiso de residencia temporal y trabajo", "самого дозволу на тимчасове проживання і роботу не досить", "одного разрешения на временное проживание и работу недостаточно")),
    ("sell-without-business a", "a right from an agreement: our reading of the words", ("według słów ustawy też nie wystarcza; to nasze odczytanie. Rządowy serwis mówi szerzej", "is not enough either by the wording of the act; this is our reading. The government's website speaks more widely", "tampoco basta según las palabras de la ley; es nuestra lectura. El portal del Gobierno polaco es más amplio", "за словами закону теж не досить; це наше прочитання. Урядовий портал говорить ширше", "по словам закона тоже недостаточно; это наше прочтение. Правительственный портал говорит шире")),
    ("sell-without-business a", "sums not paid yet count", ("liczą się też kwoty jeszcze niezapłacone", "sums not paid yet count too", "cuentan también los importes aún no pagados", "рахуються й ще не заплачені суми", "считаются и ещё не оплаченные суммы")),
    ("sell-without-business a", "a contract of mandate has its contributions", ("umowa zlecenia może mieć własne składki", "a contract of mandate may bring its own contributions", "un contrato de mandato puede tener sus propias cotizaciones", "umowa zlecenia може мати власні внески", "у umowa zlecenia могут быть свои взносы")),
    ("sick-leave-job-and-jdg a", "the other way round needs the doctor too", ("zgoda lekarza jest potrzebna tak samo", "you need the doctor's consent just the same", "el acuerdo del médico hace falta igualmente", "згода лікаря потрібна так само", "согласие врача нужно так же")),
    ("sick-leave-job-and-jdg a", "the doctor may refuse", ("Lekarz może odmówić", "The doctor may refuse", "El médico puede negarse", "Лікар може відмовити", "Врач может отказать")),
    ("sick-leave-job-and-jdg a", "without the consent the benefit is lost", ("Bez zgody lekarza choroba dotyczy także firmy, a praca w niej odbiera zasiłek", "Without the doctor's consent the illness counts for the business too, and work in it takes away the benefit", "Sin el acuerdo del médico, la enfermedad cuenta también para la empresa y trabajar en ella quita la prestación", "Без згоди лікаря хвороба стосується й фірми, а праця в ній забирає допомогу", "Без согласия врача болезнь касается и фирмы, а работа в ней отнимает пособие")),
    # A translation that can be read the other way round: before or after, a ceiling or a minimum, get back or give back, a condition left out.
    ("vat.bad_debt.seller_days title", "days after the due date, not before it", ("po ilu dniach od terminu", "days after the due date", "cuántos días tras el vencimiento", "через скільки днів після строку", "через сколько дней после срока")),
    ("vat.bad_debt.seller_days title", "the seller gets the VAT back, not gives it back", ("może odzyskać VAT", "may take VAT back", "puede recuperar el VAT", "може повернути собі VAT", "может вернуть себе VAT")),
    ("client-does-not-pay q", "getting back, not giving back", ("Czy odzyskam VAT", "Can I get the VAT and the tax back", "¿Puedo recuperar el VAT", "Чи отримаю я назад VAT", "Получу ли я обратно VAT")),
    ("vat.bad_debt.buyer_days title", "days after the due date, not before it", ("po ilu dniach od terminu", "days after the due date", "cuántos días tras el vencimiento", "через скільки днів після строку", "через сколько дней после срока")),
    ("pit.bad_debt.seller_days title", "days after the due date, not before it", ("po ilu dniach od terminu", "days after the due date", "cuántos días tras el vencimiento", "через скільки днів після строку", "через сколько дней после срока")),
    ("vat.bad_debt.seller_conditions title", "years to use the relief, not to wait for it", ("przez ile lat", "for how many years", "durante cuántos años", "протягом скількох років", "в течение скольких лет")),
    ("pit.bad_debt.conditions title", "years to use the relief, not to wait for it", ("przez ile lat", "for how many years", "durante cuántos años", "протягом скількох років", "сколько лет доступна")),
    ("vat.bad_debt.paid_later title", "in the period of the payment", ("w okresie zapłaty", "in the period of payment", "en el periodo de pago", "у періоді оплати", "в периоде оплаты")),
    ("pit.revenue_day.cash_method title", "a ceiling, not a minimum", ("do jakiego przychodu", "up to what revenue", "hasta qué ingresos", "до якої виручки", "до какой выручки")),
    ("sus.mzp.leaving title", "within seven days after, not seven days before", ("w ciągu roku w 7 dni", "during the year within 7 days", "durante el año, en 7 días", "серед року протягом 7 днів", "среди года в течение 7 дней")),
    ("vat.vehicle_from_eu.from_2027 title", "a vehicle, not carriage", ("VAT od pojazdu", "VAT on a vehicle", "VAT de vehículos", "VAT за транспортний засіб", "VAT за транспортное средство")),
    ("vat.vehicle_from_eu.from_2027 title", "within fourteen days, not fourteen days before", ("nie w 14 dni", "not in 14 days", "no en 14 días", "не протягом 14 днів", "не в течение 14 дней")),
    ("what-changes-2027 a", "a vehicle, not carriage", ("kupujący pojazd w UE", "vehicle", "vehículo", "купує транспортний засіб", "покупает транспортное средство")),
    ("vat.exemption_register_before note", "the day itself is too late", ("przed dniem, w którym zwolnienie przepada", "before the day the exemption ends", "antes del día en que se pierde", "не пізніше ніж за день до втрати", "не позже чем за день до потери")),
    ("vat.exemption_give_up note", "the day itself is too late", ("przed dniem pierwszej sprzedaży", "before the day of its first sale", "antes del día de la primera venta", "не пізніше ніж за день до першого продажу", "не позже чем за день до первой продажи")),
    ("vat-exemption-lost a", "the day itself is too late", ("przed dniem utraty zwolnienia", "before the day the exemption is lost", "antes del día en que se pierde", "не пізніше ніж за день до втрати", "не позже чем за день до потери")),
    ("ksef.token_made_before_2027 title", "1 January is not before 1 January", ("przed 1 stycznia 2027", "before 1 January 2027", "antes del 1 de enero de 2027", "раніше 1 січня 2027", "раньше 1 января 2027")),
    ("pit.art22p.white_list_until_2026 title", "1 January is not before 1 January", ("przed 1.01.2027", "before 1 January 2027", "antes del 1 de enero de 2027", "раніше 1.01.2027", "раньше 1.01.2027")),
    ("pit.art22p.white_list_until_2026 note", "issued in December, not for December", ("Faktura z grudnia 2026", "issued in December 2026", "emitida en diciembre de 2026", "виставлена в грудні 2026", "выставленная в декабре 2026")),
    ("vat.split_payment.list_transition note", "issued in the month, not for the month", ("z fakturą ze stycznia i faktura z grudnia", "issued in January, and an invoice issued in December", "emitida en enero, y factura emitida en diciembre", "виставленою в січні, і фактура, виставлена в грудні", "выставленной в январе, и фактура, выставленная в декабре")),
    ("pit.revenue_day.done note", "issued in January, not for January", ("faktura ze stycznia", "issued in January", "emitida en enero", "фактура із січня", "фактура выставлена в январе")),
    ("which-month-is-revenue a", "issued in January, not for January", ("z fakturą ze stycznia", "issued in January", "emitida en enero", "з фактурою із січня", "выставленной в январе")),
    ("vat.jpk.penalty_per_error title", "only when the summons brought nothing", ("gdy wezwanie pozostało bez skutku", "left after its summons", "si el requerimiento de la oficina no tuvo efecto", "якщо вимогу податкової не виконано", "если требование налоговой не выполнено")),
    ("kks.correction_protection title", "there are conditions", ("są warunki", "conditions apply", "hay requisitos", "є умови", "есть условия")),
    ("pit.flat.lost_former_employer title", "a job of this year", ("w tym roku", "in that year's job", "su empleo ese año", "цього року", "в этом году")),
    ("pit.ryczalt.lost_former_employer title", "a job of this year or the last", ("w tym lub zeszłym roku", "this or last year's job", "este año o el pasado", "цього чи минулого року", "в этом или прошлом году")),
    ("sick_leave.two_titles_until_2026 title", "work in the firm takes the benefit away", ("praca w firmie odbiera zasiłek", "JDG work loses the benefit", "trabajar enfermo en la empresa quita la prestación", "праця у фірмі забирає допомогу", "работа в фирме отнимает пособие")),
    ("sick-leave-job-and-jdg a", "an incidental act", ("czynność incydentalna", "an incidental act", "un acto ocasional", "разова, епізодична дія (czynność incydentalna)", "разовое, эпизодическое действие (czynność incydentalna)")),
    ("kpir.spis_sheet note", "two prices are allowed", ("po cenie zakupu lub nabycia", "at the purchase price or the acquisition price (cena nabycia", "al precio de compra o de adquisición (cena nabycia", "за ціною купівлі або придбання (cena nabycia", "по цене покупки или приобретения (cena nabycia")),
    ("vat.customer_status.vies title", "the customer gave the number", ("gdy podał numer VAT", "if it gave a VAT number", "si dio un n.º VAT", "якщо він дав номер VAT", "если он дал номер VAT")),
    ("vat.correction.in_ksef title", "the number of the invoice being corrected", ("poprawianej faktury", "of that invoice", "de la corregida", "фактури, яку виправляють", "исправляемой фактуры")),
    ("ordynacja.deadline_shift title", "a public holiday too, not a day off of one's own", ("dzień wolny od pracy", "Saturday, Sunday or public holiday", "día no laborable", "неробочий день", "нерабочий день")),
    ("jpk-december-2026 a", "a public holiday too, not a day off of one's own", ("dzień wolny od pracy", "Saturday, Sunday or public holiday", "día no laborable", "неробочий день", "нерабочий день")),
    ("ordynacja.instalments note", "any chance event, not only an injury", ("wypadek losowy", "wypadek losowy", "suceso fortuito", "wypadek losowy", "wypadek losowy")),
    ("oss.limit note", "broadcasting, not speech", ("nadawcze", "broadcasting", "radiodifusión", "радіомовлення", "вещательные")),
    ("sell-to-eu-consumers a", "each of the two years on its own", ("w roku ani w poprzednim roku", "nor", " ni ", "ані за попередній рік", "ни в этом году, ни в прошлом")),
    ("sus.mzp.months title", "sixty months of the business, not of the calendar", ("60 miesięcy działalności", "60 months of the business", "60 meses de actividad", "60 місяців діяльності", "60 месяцев деятельности")),
    ("maly-zus-plus-2027 a", "sixty months of the business, not of the calendar", ("60 miesięcy działalności", "60 months of the business", "60 meses de actividad", "60 місяців діяльності", "60 месяцев деятельности")),
]


def unsaid(where, words, texts=TEXTS):
    return [lang for lang, word in zip(LANGS, words, strict=True) if word not in texts[where][lang]]


@pytest.mark.parametrize("where,what,words", SAID, ids=[f"{w}: {x}" for w, x, _ in SAID])
def test_an_exception_is_named_in_each_language(where, what, words):
    assert not unsaid(where, words), what


def test_negative_control_an_exception_lost_in_one_language_is_caught():
    where, _, words = next(s for s in SAID if s[0] == "cash-register a")
    for lang, word in zip(LANGS, words, strict=True):
        lost = TEXTS[where] | {lang: TEXTS[where][lang].replace(word, "")}
        assert unsaid(where, words, {where: lost}) == [lang]


def test_negative_control_the_opposite_sentence_is_caught():
    """A word that names only the case stands in "there is a sanction also when the seller settled all the VAT" too."""
    where, _, words = next(s for s in SAID if s[0] == "vat.split_payment.buyer_penalty note")
    opposite = {"pl": "Sankcja jest także, gdy sprzedawca rozliczył cały VAT", "en": "There is one also when the seller settled all the VAT", "es": "Hay sanción también cuando el vendedor liquidó ante la oficina tributaria todo el VAT",
                "uk": "Санкція є і тоді, коли продавець відзвітував податковій за весь VAT", "ru": "Санкция есть и тогда, когда продавец отчитался перед налоговой за весь VAT"}
    assert unsaid(where, words, {where: opposite}) == list(LANGS)


# ---------------- before a day ----------------

# "до 20 числа" takes the 20th in, "przed dniem" leaves the day out: who files VAT-R on the very day is late.
BEFORE_THE_DAY = r"\b[Pp]rzed (?:dniem\b|1\.01\.|1 stycznia)"
DAY_TAKEN_IN = {"en": r"\b(?:by|until|up to) (?:the day\b|1 January)", "es": r"\bhasta el (?:día\b|1 de enero)", "uk": r"\bдо (?:дня\b|1\.01\.|1 січня)", "ru": r"\bдо (?:дня\b|1\.01\.|1 января)"}


def day_taken_in(text):
    return [lang for lang, words in DAY_TAKEN_IN.items() if re.search(BEFORE_THE_DAY, text["pl"]) and re.search(words, text[lang])]


@pytest.mark.parametrize("where", TEXTS)
def test_before_a_day_leaves_the_day_out(where):
    assert not day_taken_in(TEXTS[where]), where


def test_negative_control_the_day_itself_taken_in_is_caught():
    late = {"pl": "przed dniem utraty zwolnienia", "en": "by the day the exemption is lost", "es": "hasta el día en que se pierde la exención", "uk": "до дня втрати звільнення", "ru": "до дня потери освобождения"}
    right = {"pl": late["pl"], "en": "before the day the exemption is lost", "es": "antes del día en que se pierde la exención", "uk": "не пізніше ніж за день до втрати звільнення", "ru": "не позже чем за день до потери освобождения"}
    assert day_taken_in(late) == ["en", "es", "uk", "ru"] and not day_taken_in(right)
    assert day_taken_in(late | {"pl": "do dnia utraty zwolnienia"}) == []


# The provision that holds the exception stands in the quote, so that nobody has to believe the note.
@pytest.mark.parametrize("rule_id,words", [
    ("pit.car.lease_limit", "na okres krótszy niż 6 miesięcy"),
    ("vat.car.full", "przeznaczonych wyłącznie do: a) odprzedaży"),
    ("pit.ryczalt.not_for", "z dniem uzyskania przychodów z tych rodzajów działalności"),
    ("zdr.ryczalt.base_by_revenue", "są pomniejszane o kwoty opłaconych składek"),
    ("ksef.exceptions_by_decree", "wystawianymi przez nabywcę towarów lub usług zgodnie z art. 106d ust. 1"),
    ("ksef.offline_send_by", "obowiązany pobrać z Krajowego Systemu e-Faktur certyfikat"),
    ("vat.cash_register.first_sale_goods", "m) wyrobów z metali szlachetnych lub z udziałem tych metali, których dostawa nie może korzystać"),
    ("pit.correction.revenue", "nie jest spowodowana błędem rachunkowym lub inną oczywistą omyłką"),
    ("suspension.shortest", "obejmuje wyłącznie pełny miesiąc luty"),
    ("suspension.vat_return", "podatników dokonujących importu usług"),
    ("vat.bad_debt.buyer_days", "Przepisu ust. 1 nie stosuje się, jeżeli dłużnik uregulował należność"),
    ("pit.bad_debt.conditions", "nie jest w trakcie postępowania restrukturyzacyjnego"),
    ("kks.payment_late", "uporczywie nie wpłaca"),
    ("oss.return", "przypada na sobotę lub dzień ustawowo wolny od pracy"),
    ("oss.limit_goods_from_poland_2027", "nie posiada stałego miejsca prowadzenia działalności gospodarczej"),
    ("quarterly.vat_not_for", "nie przekroczyła, w żadnym miesiącu z tych okresów, kwoty 50 000 zł"),
    ("quarterly.pit_advances", "o których mowa w art. 22k ust. 11"),
    ("refund.zus_set_against", "a w razie ich braku – na poczet przyszłych składek, chyba że płatnik składek złoży wniosek o zwrot"),
    ("refund.vat_days", "może przedłużyć ten termin"),
    ("pit.revenue_day.cash_method", "wynikają z transakcji między podatnikiem a przedsiębiorcą"),
    ("pit.revenue_day.done", "albo częściowego wykonania usługi"),
    ("vat.correction.in_ksef", "dla których nie został nadany numer identyfikujący"),
    ("vat.correction.seller_less_outside", "zostały łącznie spełnione przesłanki określone w ust. 15 pkt 6"),
    ("pit.correction.cost", "w przypadku braku faktury, inny dokument"),
    ("suspension.who", "którzy nie łączą korzystania z urlopu rodzicielskiego z wykonywaniem pracy"),
    ("pit.bad_debt.buyer", "różnica zwiększa podstawę obliczenia podatku"),
    ("ordynacja.paid_on", "dzień uznania kwoty na rachunku bankowym organu podatkowego"),
    ("kks.jpk_late", "podlega karze grzywny do 240 stawek dziennych"),
    ("kks.payment_late", "Płatnik lub inkasent, który pobranego podatku nie wpłaca w terminie"),
    ("vat.declaration.exempt_seller", "przekroczyła kwotę, o której mowa w art. 10 ust. 1 pkt 2"),
    ("pit.advance_simplified", "nie są możliwe wpłaty zaliczek w uproszczonej formie"),
    ("sus.dra_every_month", "z zastrzeżeniem ust. 2fa pkt 1–3"),
    ("oss.limit_goods_from_poland_2027", "oraz całkowitej wartości usług, o których mowa w art. 28k ust. 1"),
    ("oss.which_sales", "transmitowana lub w inny sposób udostępniana wirtualnie"),
    ("oss.over_limit", "kwoty 100 000 euro, może skorzystać ze zwolnienia"),
    ("oss.own_choice", "licząc od dnia wykonania pierwszej usługi"),
    ("quarterly.vat_back_to_monthly", "za pierwszy miesięczny okres rozliczeniowy"),
    ("refund.vat_days", "świadczenia usług poza terytorium kraju i niedokonującym sprzedaży opodatkowanej"),
    ("pit.revenue_day.no_invoice", "otrzymanych lub zwróconych pożyczek (kredytów)"),
    ("vat.prepayment_day", "otrzymał w tym samym miesiącu, w którym dokonał czynności"),
    ("pit.ryczalt.payment_due_day", "a za miesiąc grudzień – w terminie do dnia 20 stycznia następnego roku podatkowego"),
    ("pit.ryczalt.return_deadline", "zeznanie złożone przed początkiem terminu uznaje się za złożone w dniu 15 lutego"),
    ("vat.cash_register.paid_by_bank", "na czyją rzecz została dokonana (dane nabywcy, w tym jego adres) 42 Świadczenie usług"),
    ("vat.split_payment.not_for", "w zakresie, w jakim kwoty należności są potrącane"),
    ("vat.split_payment.buyer_penalty", "rozliczył całą kwotę podatku wynikającą z faktury"),
    ("vat.vehicle_from_eu.until_2026", "podmiot inny niż wymieniony w ust. 2 pkt 2 – jeżeli przedmiotem nabycia są nowe środki transportu"),
    ("vat.split_payment.protects", "przekraczającej dwukrotność kwoty podatku naliczonego"),
    ("vat.split_payment.list_transition", "po dniu 31 grudnia 2026 r., dla których faktura została wystawiona przed dniem 1 stycznia 2027 r."),
    ("vat.buyer_liability.services_2027", "wiedział lub miał uzasadnione podstawy"),
    ("vat.buyer_liability.services_2027", "w nierzetelnym rozliczaniu podatku w celu odniesienia korzyści majątkowej"),
    ("ordynacja.remission_silent_2027", "nie przekracza w roku podatkowym wysokości minimalnego wynagrodzenia"),
    ("vat.registration.ends_with_ceidg_2027", "nie prowadzi innej działalności opodatkowanej"),
    ("unregistered.who", "w ramach umowy spółki cywilnej"),
    ("unregistered.who", "osobami zagranicznymi innymi niż wymienione"),
    ("unregistered.limit_share", "choćby nie zostały faktycznie otrzymane"),
    ("sick_leave.gainful_work", "z wyłączeniem czynności incydentalnych"),
    ("sick_leave.two_titles_2027", "na żądanie ubezpieczonego można nie wystawić"),
    ("kpir.spis_days", "utraty w ciągu roku podatkowego prawa do opłacania podatku"),
    ("kpir.spis_sheet", "jeżeli są one niższe od cen zakupu lub nabycia"),
    ("sus.mzp.leaving", "następuje w styczniu tego roku"),
    ("sus.code_change", "tylko wówczas, gdy zgłoszenie do ubezpieczeń emerytalnego i rentowych zostanie dokonane w terminie określonym w art. 36 ust. 4 albo 4b"),
    ("sus.instalments", "nie posiada zadłużenia z tytułu należności z tytułu składek, nieobjętych umową"),
    ("pomoc.de_minimis_papers", "albo oświadczenia o nieotrzymaniu takiej pomocy w tym okresie"),
    ("vat.ue.wdt_zero_rate", "chyba że podatnik należycie na piśmie wyjaśnił uchybienie naczelnikowi urzędu skarbowego"),
    ("pomoc.de_minimis_papers", "1) które nie stanowią pomocy publicznej; 2) które stanowią pomoc de minimis"),
    ("pit.ryczalt.return_deadline", "przed upływem terminów określonych na złożenie zeznań za pięć kolejnych lat podatkowych"),
    ("vat.ue.wdt_zero_rate", "u którego sprzedaż nie jest zwolniona od podatku na podstawie art. 113 ust. 1 i 9"),
    ("vat.ue.wdt_zero_rate", "jeżeli przedmiotem dostawy są nowe środki transportu"),
    ("pit.ryczalt.return_deadline", "w każdym miesiącu co najmniej 5 osób w przeliczeniu na pełne etaty"),
    ("pit.ryczalt.return_deadline", "na piśmie w terminie do dnia 31 stycznia roku podatkowego, w którym podatnik będzie korzystał z tego zwolnienia"),
    ("sus.code_change", "ma obowiązek zgłosić do ubezpieczenia zdrowotnego członków rodziny"),
    ("sus.instalments_summons", "nie krótszym niż siedem dni"),
    ("pit.internet_relief_ends_2027", "zachowuje prawo do tego odliczenia w zeznaniu podatkowym składanym za 2027 r."),
])
def test_the_quote_holds_the_exception(rule_id, words):
    assert words in LAW[rule_id]["quote"]


# ---------------- the day of a consolidated text ----------------

def test_every_consolidated_text_has_its_own_day():
    """One date for all of them was wrong for three: a text of August does not know an act of November."""
    head = LAW_TEXT[:LAW_TEXT.index("\nsources:")]
    days = dict(re.findall(r"\b([A-Z]+) (\d{4}-\d\d-\d\d)\b", head))
    assert set(days) == {key for key, url in LAW_FILE["sources"].items() if "/text/U/" in url}
    assert all(day <= str(LAW_FILE["defaults"]["checked"]) for day in days.values()) and len(set(days.values())) > 1
