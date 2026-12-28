"""The four languages of a title, a note and an answer say the same: the same numbers and rules, revenue is not income,
and an exception named in Polish is named in the other three. Each check has its negative control."""
import re
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parent.parent
LANGS = ("pl", "en", "uk", "ru")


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

# "Income tax" is the name of the tax, in each language with a word of its own.
REVENUE = {"pl": r"przych[oó]d(?!zi\b|zą)", "en": r"\brevenue", "uk": r"виру?ч[кц]", "ru": r"выруч[кц]"}
INCOME = {"pl": r"doch[oó]d(?!ow(?:y|ego|ym)\b)", "en": r"\bincome\b(?![ -]tax)", "uk": r"дохід|(?<!податок на )(?<!податку на )доход", "ru": r"(?<!по)доход"}


def money_words(text):
    return {lang: (bool(re.search(REVENUE[lang], text[lang], re.I)), bool(re.search(INCOME[lang], text[lang], re.I))) for lang in LANGS}


@pytest.mark.parametrize("where", TEXTS)
def test_revenue_and_income_are_two_words_in_each_language(where):
    said = money_words(TEXTS[where])
    assert len(set(said.values())) == 1, f"{where}: (revenue, income) by language: {said}"


def test_negative_control_revenue_translated_as_income_is_caught():
    said = money_words({"pl": "pierwszy przychód w roku", "en": "the first revenue", "uk": "перший дохід у році", "ru": "первый доход в году"})
    assert said["pl"] == said["en"] == (True, False) and said["uk"] == said["ru"] == (False, True)
    assert set(money_words({"pl": "podatek dochodowy", "en": "income tax", "uk": "податок на доходи", "ru": "подоходный налог"}).values()) == {(False, False)}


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
def test_the_four_languages_hold_the_same_numbers_and_rules(where):
    said = {lang: figures(TEXTS[where][lang]) for lang in LANGS}
    assert all(said[lang] == said["pl"] for lang in LANGS), said


def test_negative_control_a_number_lost_in_one_language_is_caught():
    assert figures("ponad 1 000 000 zł, 15%") == figures("above 1,000,000 zł, 15%") != figures("above 1,000,000 zł")
    assert figures("{pit.flat.rate} i 2027 r.") != figures("{pit.flat.rate}")
    assert figures("zob. pit.flat.rate") != figures("see the rate")
    assert figures("od 1.01.2027") == figures("since 1 January 2027") != figures("since 2 January 2027")


def test_every_number_has_a_unit():
    plain = [r["rule_id"] for r in LAW.values() if re.fullmatch(r"-?\d+(\.\d+)?", str(r.get("value", ""))) and not r.get("unit")]
    assert not plain, "without a unit a program reads working days as days"
    assert LAW["ksef.failure_send_days"]["unit"] == "working_days"


# ---------------- exceptions ----------------

# Where, what, and the word that names it in pl, en, uk, ru. An answer that leaves one out makes somebody pay too much or miss a deadline.
SAID = [
    ("pit.car.limit_other note", "a firm that rents cars out", ("wynajem", "renting", "в оренду", "в аренду")),
    ("pit.car.lease_limit note", "a rental under six months", ("mniej niż 6 miesięcy", "less than 6 months", "менше ніж на 6 місяців", "меньше чем на 6 месяцев")),
    ("pit.car.lease_limit note", "a contract signed before 2026", ("sprzed 2026", "before 2026", "до 2026", "до 2026")),
    ("vat.car.full note", "as a rule", ("Zwykle", "As a rule", "Зазвичай", "Обычно")),
    ("vat.car.full note", "cars for resale", ("odsprzedaży", "resale", "перепродажу", "перепродажи")),
    ("vat.car.full note", "ten persons", ("10 osób", "10 persons", "10 осіб", "10 человек")),
    ("vat.car.log note", "the confirmation of another driver's entries", ("potwierdza", "confirms", "підтверджує", "подтверждает")),
    ("pit.form.flat_due_day title", "a day of the month", ("dzień miesiąca", "day of the month", "день місяця", "день месяца")),
    ("pit.form.ryczalt_due_day title", "a day of the month", ("dzień miesiąca", "day of the month", "день місяця", "день месяца")),
    ("pit.form.change_before_due_day note", "revenue that ryczałt excludes", ("pit.ryczalt.not_for",) * 4),
    ("pit.flat.rate note", "the solidarity levy", ("pit.solidarity_levy",) * 4),
    ("pit.flat.health_deduction_limit_2027 title", "costs or deduction", ("kosztach lub odliczeniu", "costs or deducted", "витратах чи відрахуванні", "расходах или вычете")),
    ("pit.ryczalt.not_for note", "lost in the middle of the year", ("ust. 3",) * 4),
    ("pit.ryczalt.not_for note", "a temporary exemption", ("okresowe zwolnienie", "temporary exemption", "тимчасове звільнення", "временное освобождение")),
    ("pit.ryczalt.related_rent_2027 note", "accommodation too", ("zakwaterowania", "accommodation", "розміщення гостей", "размещения гостей")),
    ("zdr.ryczalt.base_by_revenue note", "revenue less the social contributions", ("po odjęciu", "taken off", "після відрахування", "после вычета")),
    ("sus.start_relief.months note", "who counts from the next month", ("https://www.biznes.gov.pl/pl/portal/00285",) * 4),
    ("vat.cash_register.paid_by_bank note", "the buyer only for goods sent", ("pocztą lub kurierem także", "by post or courier also", "поштою чи кур'єром, також", "почтой или курьером, также")),
    ("vat.cash_register.no_return_after_duty title", "only the exemption by amount", ("kwotowego", "by amount", "за сумою", "по сумме")),
    ("vat.cash_register.no_return_after_duty note", "the bank payment still works", ("vat.cash_register.paid_by_bank",) * 4),
    ("ksef.exceptions_by_decree note", "self-billing", ("samofakturowanie", "self-billing", "самофактурування", "самофактурирование")),
    ("ksef.offline_send_by note", "a certificate in advance", ("wcześniej", "in advance", "заздалегідь", "заранее")),
    ("vat.exemption_return_after title", "losing or giving up", ("utraty lub rezygnacji", "losing or giving it up", "втрати чи відмови", "потери или отказа")),
    ("vat.exemption_own_goods_abroad_2027 note", "not for the sales of 2026", ("za 2026", "of 2026", "за 2026", "за 2026")),
    ("exchange_rates.vat note", "an import of services: not the day of the seller's invoice", ("nie faktura zagranicznego sprzedawcy", "not the invoice of the foreign seller", "не фактура закордонного продавця", "не фактура зарубежного продавца")),
    ("exchange_rates.vat note", "the import of services is a reading", ("to odczytanie art. 31a", "a reading of art. 31a", "це прочитання art. 31a", "это прочтение art. 31a")),
    ("exchange_rates.vat note", "back to the basic rules for 12 months", ("po rezygnacji zasady podstawowe", "after giving them up, the basic rules", "після відмови від них основні правила", "после отказа от них основные правила")),
    ("exchange_rates.pit note", "a loss on ryczałt", ("na ryczałcie ujemna zmniejsza", "on ryczałt a loss reduces", "на ryczałt від'ємна зменшує", "на ryczałt отрицательная уменьшает")),
    ("car-costs a", "a contract signed before 2026", ("sprzed 2026", "before 2026", "до 2026", "до 2026")),
    ("car-costs a", "it is not settled", ("nie jest rozstrzygnięte", "not settled", "ясності немає", "ясности нет")),
    ("car-costs a", "the insurance", ("{pit.car.insurance_limit}",) * 4),
    ("flat-or-ryczalt-loses a", "the child relief", ("ulgi na dzieci", "child relief", "пільгу на дітей", "вычет на детей")),
    ("flat-or-ryczalt-loses a", "the tax-reducing amount, on both forms", ("kwoty zmniejszającej podatek: należą do skali", "tax-reducing amount: they belong", "зменшує податок: вони належать", "уменьшающей налог: они относятся")),
    ("flat-or-ryczalt-loses a", "revenue less the social contributions", ("po odjęciu składek", "after the social contributions", "після відрахування соціальних", "после вычета социальных")),
    ("jdg-pension-student a", "a disability", ("umiarkowany lub znaczny", "moderate or severe", "помірний чи значний", "умеренная либо значительная")),
    ("jdg-pension-student a", "the tax card", ("karcie podatkowej", "tax card", "податковій картці", "налоговой карте")),
    ("cash-register a", "the list is not complete", ("nie jest pełna lista", "not the full list", "не повний перелік", "не полный список")),
    ("cash-register a", "the buyer only for goods sent", ("przy wysyłce także kto kupił", "for goods also who bought", "для товару також хто купив", "для товара также кто купил")),
    ("cash-register a", "an exempt kind of sale", ("rodzaj sprzedaży jest zwolniony", "kind of sale is exempt", "звільнений сам вид продажу", "освобождён сам вид продажи")),
    ("ksef-who-stays-outside a", "self-billing without a NIP", ("bez NIP", "without a NIP", "без NIP", "без NIP")),
    ("ksef-does-not-work a", "a certificate in advance", ("zawczasu", "in advance", "заздалегідь", "заранее")),
    ("vat.correction.seller_less_outside note", "no confirmation when the buyer knows", ("ust. 15 pkt 6",) * 4),
    ("vat.correction.seller_less_ksef note", "a correction issued offline", ("ust. 13b", "ust. 13b", "ust. 13b", "ust. 13b")),
    ("vat.correction.seller_more note", "it is a reading, not the words of the act", ("Zwykłe odczytanie", "usually read", "зазвичай читають", "обычно читают")),
    ("pit.correction.revenue note", "an obvious slip goes back", ("oczywista omyłka", "obvious slip", "очевидна помилка", "очевидная ошибка")),
    ("suspension.who note", "staff on parental leave", ("wychowawczym", "childcare", "для догляду за дитиною", "по уходу за ребёнком")),
    ("suspension.vat_return note", "a service bought abroad", ("z zagranicy", "from abroad", "з-за кордону", "из-за границы")),
    ("suspension.vat_register note", "the dates from 2027", ("datami", "in dates", "датами", "датами")),
    ("suspension.health_cover note", "only without another title", ("bez innego tytułu", "no other title", "без іншої підстави", "без другого основания")),
    ("suspend-business a", "a month suspended in part", ("zdrowotna jest cała", "due in full", "платять повністю", "платят целиком")),
    ("suspend-business a", "a service bought abroad", ("z zagranicy", "bought abroad", "з-за кордону", "из-за границы")),
    ("vat.bad_debt.seller_conditions note", "a private buyer", ("osoba prywatna", "private person", "приватна особа", "частное лицо")),
    ("vat.bad_debt.buyer_days note", "paid by the end of the period", ("do ostatniego dnia okresu", "by the last day of the period", "до останнього дня періоду", "до последнего дня периода")),
    ("pit.bad_debt.conditions note", "not for a private or related buyer", ("firmie powiązanej", "related firm", "пов'язаній фірмі", "связанной фирме")),
    ("client-does-not-pay a", "no relief in PIT for a private client", ("w PIT ulgi nie ma", "in PIT there is no relief", "в PIT пільги немає", "в PIT льготы нет")),
    ("kks.czynny_zal_how note", "the interest stays", ("nie z odsetek", "not from interest", "не від пені", "не от пени")),
    ("kks.payment_late note", "the act sets no number of times", ("nie podaje", "does not say", "не каже", "не говорит")),
    ("vat.declaration.exempt_seller note", "a service bought abroad", ("z zagranicy", "from abroad", "з-за кордону", "из-за границы")),
    ("pit.advance_up_to_1000 note", "not the simplified advances", ("pit.advance_simplified",) * 4),
    ("month-without-sales a", "simplified advances", ("zaliczki uproszczone", "simplified advances", "спрощені аванси", "упрощённые авансы")),
    ("month-without-sales a", "an exempt firm that bought abroad", ("chyba że kupiła", "unless it bought", "хіба що купила", "разве что купила")),
    ("oss.which_sales note", "ordinary services stay in Poland", ("ma zwykle polski VAT", "usually has Polish VAT", "зазвичай має польський VAT", "обычно облагается польским VAT")),
    ("oss.return note", "no move from a Saturday", ("nie przesuwa się z soboty", "does not move from a Saturday", "не переносять із суботи", "не переносят с субботы")),
    ("sell-to-eu-consumers a", "OSS binds below the limit from 2027", ("poniżej limitu", "below the limit", "нижче ліміту", "ниже лимита")),
    ("quarterly.pit_advances note", "no notice in advance in PIT", ("nie zawiadamia się z góry", "is not told in advance", "наперед не повідомляють", "заранее не уведомляют")),
    ("quarterly.vat_who note", "a notice in advance in VAT", ("trzeba zawiadomić z góry", "must be told in advance", "треба повідомити наперед", "нужно уведомить заранее")),
    ("settle-quarterly a", "ZUS stays monthly", ("ZUS zostaje miesięczny", "ZUS stays monthly", "ZUS лишається щомісячним", "ZUS остаётся ежемесячным")),
    ("refund.zus_set_against note", "ZUS needs an application", ("trzeba wniosku o zwrot", "an application for a refund is needed", "потрібна заява про повернення", "нужно заявление о возврате")),
    ("refund.tax_set_against note", "tax comes back without one", ("Wniosku o zwrot zwykle nie trzeba", "Usually no application", "зазвичай не потрібна", "обычно не нужно")),
    ("pit.revenue_day.done note", "December work, January invoice", ("przychód grudnia", "revenue of December", "виручка грудня", "выручка декабря")),
    ("vat.prepayment_day note", "VAT although no revenue yet", ("w PIT przychodu jeszcze nie ma", "no revenue in PIT yet", "в PIT виручки ще немає", "в PIT выручки ещё нет")),
    ("refund.vat_days note", "no taxed sale, a longer wait", ("bez sprzedaży za granicę", "no sale abroad", "без продажу за кордон", "без продажи за границу")),
    ("correct-an-invoice a", "outside KSeF only after the confirmation", ("po potwierdzeniu odbioru", "receipt is confirmed", "після підтвердження отримання", "после подтверждения получения")),
    ("vat.correction.in_ksef note", "an old invoice too, for whoever is bound to KSeF", ("art. 106ga ust. 1",) * 4),
    ("vat.correction.in_ksef note", "small sales outside KSeF until the end of 2026", ("ksef.outside_limit_2026",) * 4),
    ("vat.correction.seller_less_outside note", "the period in which both conditions were met", ("ust. 15b",) * 4),
    ("pit.correction.revenue note", "no invoice, another document", ("innego dokumentu", "another document", "іншого документа", "другого документа")),
    ("pit.correction.cost note", "no invoice, another document", ("innego dokumentu", "another document", "іншого документа", "другого документа")),
    ("suspension.who note", "parental leave together with work", ("z pracą w tej firmie", "with work for this business", "з роботою в цій фірмі", "с работой в этой фирме")),
    ("suspension.start_and_end note", "a day before the application", ("wcześniejszy niż dzień", "earlier than the day", "раніший, ніж день", "раньше дня")),
    ("suspension.start_and_end note", "no work from that day", ("naprawdę nie działać", "must really not work", "справді не працювати", "действительно не работать")),
    ("suspension.start_and_end note", "resuming on another day", ("chyba że przedsiębiorca", "unless the entrepreneur", "хіба що підприємець", "если предприниматель не подаст")),
    ("suspension.allowed title", "old debts have to be paid", ("trzeba płacić", "must be paid", "треба платити", "надо платить")),
    ("suspension.zus_part_month note", "a higher declared base stays", ("wyższą podstawę", "a higher base", "вищу базу", "базу выше")),
    ("suspension.resume_zus note", "the start relief has run out", ("po raz pierwszy", "for the first time", "вперше", "впервые")),
    ("suspend-business a", "a day before the application", ("wcześniejszego niż wniosek", "earlier than the application", "ранішого за заяву", "раньше заявления")),
    ("suspend-business a", "old debts have to be paid", ("trzeba płacić", "must be paid", "треба платити", "надо платить")),
    ("vat.bad_debt.paid_later title", "the seller owes the VAT again", ("trzeba znowu wykazać", "is due again", "знову треба сплатити", "снова надо заплатить")),
    ("pit.bad_debt.buyer note", "a debtor with a loss", ("Przy stracie", "With a loss", "При збитку", "При убытке")),
    ("client-does-not-pay a", "the debtor raises the PIT base", ("niezapłacony koszt", "unpaid cost", "неоплачені витрати", "неоплаченный расход")),
    ("client-does-not-pay a", "a client taxed abroad", ("podatek dochodowy w Polsce", "income tax in Poland", "податок на доходи в Польщі", "подоходный налог в Польше")),
    ("ordynacja.paid_on note", "an account abroad", ("zagranicznym banku", "foreign bank", "закордонному банку", "заграничном банке")),
    ("ordynacja.instalments note", "the rules on state aid", ("de minimis",) * 4),
    ("sus.instalments note", "interest after a refusal", ("po odmowie", "after a refusal", "після відмови", "после отказа")),
    ("kks.jpk_late note", "a file never sent is graver", ("Niewysłanie", "Not sending", "Зовсім не надіслати", "Вовсе не отправить")),
    ("kks.payment_late note", "tax withheld from employees", ("pobrany od pracowników", "withheld from employees", "утриманим із працівників", "удержанным с работников")),
    ("late-jpk-or-payment a", "the letter on the day of the late file", ("tego samego dnia", "on the same day", "того самого дня", "в тот же день")),
    ("late-jpk-or-payment a", "tax withheld from employees", ("pobrany od pracowników", "withheld from employees", "утриманий із працівників", "удержанный с работников")),
    ("vat.declaration.exempt_seller note", "goods from the EU above the limit", ("ust. 8",) * 4),
    ("month-without-sales a", "goods from abroad too", ("usługę lub towar", "a service or goods", "послугу чи товар", "услугу или товар")),
    ("month-without-sales a", "advances of employees", ("{pit.withheld_due_day}",) * 4),
    ("pit.advance_simplified note", "no income in either earlier return", ("30 000 zł",) * 4),
    ("pit.advance_simplified note", "the health contribution on the flat tax", ("ust. 6j",) * 4),
    ("sus.dra_every_month note", "reports in the month of the contribution holiday", ("ust. 2fa",) * 4),
    ("oss.limit_goods_from_poland_2027 note", "electronic services still count", ("Usługi elektroniczne", "Electronic", "Електронні", "Электронные")),
    ("oss.which_sales note", "a live lesson has the VAT of the client's country", ("na żywo przez internet", "live over the internet", "наживо через інтернет", "вживую через интернет")),
    ("oss.over_limit note", "a small firm with an EX number", ("art. 113b",) * 4),
    ("oss.what_it_is note", "the day by which the first sale is still covered", ("art. 57d",) * 4),
    ("oss.what_it_is note", "goods sent to a firm without an EU VAT number", ("poza towarem", "except goods", "крім товару", "кроме товара")),
    ("oss.own_choice note", "proof of the VAT notice abroad", ("art. 22a ust. 4",) * 4),
    ("oss.own_choice note", "the notice before Polish VAT comes back", ("przed początkiem miesiąca", "before the beginning of the month", "до початку місяця", "до начала месяца")),
    ("oss.registration_is_choice_2027 note", "leaving OSS does not bring Polish VAT back at once", ("nie przywraca", "does not bring", "не повертає", "не возвращает")),
    ("sell-to-eu-consumers a", "electronic services still count from 2027", ("usługi elektroniczne jak dotąd", "electronic services as before", "електронні послуги, як і досі", "электронные услуги, как и раньше")),
    ("sell-to-eu-consumers a", "a live lesson has the VAT of the client's country", ("na żywo przez internet", "live over the internet", "наживо через інтернет", "вживую через интернет")),
    ("sell-to-eu-consumers a", "a small firm with an EX number", ("numer EX", "EX number", "номер EX", "номер EX")),
    ("quarterly.small_taxpayer_2027 note", "agents paid by commission", ("197 000 zł",) * 4),
    ("quarterly.vat_not_for note", "an old firm that has just registered", ("w starej firmie", "in an old firm", "у старій фірмі", "в старой фирме")),
    ("quarterly.vat_not_for note", "back to quarters after an import or a finding", ("4b",) * 4),
    ("quarterly.vat_not_for note", "the 12 and 6 months run from the end of the quarter", ("licząc od końca kwartału", "after the end of the quarter", "рахуючи від кінця кварталу", "считая с конца квартала")),
    ("quarterly.vat_back_to_monthly note", "the day of the notice that ends the cash method", ("do końca ostatniego kwartału", "by the end of the last quarter", "до кінця останнього кварталу", "до конца последнего квартала")),
    ("quarterly.vat_back_to_monthly note", "the cash method has to be given up first", ("zrezygnować", "give it up", "відмовитися", "отказаться")),
    ("settle-quarterly a", "advances of employees stay monthly", ("od pracowników", "from employees", "з працівників", "с работников")),
    ("refund.pit_return_days note", "a return sent in January", ("15 lutego", "15 February", "15 лютого", "15 февраля")),
    ("refund.corrected_return note", "a correction filed before October 2026", ("1.10.2026",) * 4),
    ("refund.vat_days note", "only foreign clients, the usual term", ("tylko za granicę", "only abroad", "лише за кордон", "только за границу")),
    ("overpaid-tax-or-zus a", "a sale abroad keeps the usual term", ("ani sprzedaży za granicę", "no sale abroad", "ні продажу за кордон", "и продажи за границу")),
    ("overpaid-tax-or-zus a", "a late application for the yearly health contribution", ("gdy się spóźnisz, ZUS rozliczy", "if you are late, ZUS settles", "якщо запізнишся, ZUS зарахує", "если опоздаешь, ZUS зачтёт")),
    ("pit.revenue_day.no_invoice note", "a loan is not revenue", ("Pożyczka", "A loan", "Позика", "Заём")),
    ("vat.prepayment_day note", "work done in the month of the payment", ("w tym samym miesiącu", "in the same month", "в тому самому місяці", "в том же месяце")),
    ("which-month-is-revenue a", "the cash method only for firms", ("tylko przy sprzedaży firmom", "only for sales to firms", "лише при продажу фірмам", "только при продаже фирмам")),
    ("vat.split_payment.obligatory_above note", "exactly the threshold is not above it", ("równo 15 000", "exactly 15,000", "рівно 15 000", "ровно 15 000")),
    ("vat.split_payment.obligatory_above note", "no words on the invoice, the duty stays", ("nie zwalnia kupującego", "does not free the buyer", "не звільняє покупця", "не освобождает покупателя")),
    ("vat.split_payment.buyer_penalty note", "the seller settled all the VAT", ("sprzedawca rozliczył cały VAT", "the seller settled all the VAT", "продавець відзвітував податковій за весь VAT", "продавец отчитался перед налоговой за весь VAT")),
    ("vat.split_payment.seller_penalty note", "the buyer paid by split payment anyway", ("kupujący i tak zapłacił", "the buyer paid this VAT by split payment anyway", "покупець і так сплатив", "покупатель и так уплатил")),
    ("vat.split_payment.list_transition note", "paid only in 2027: a reading", ("(odczytanie)", "(a reading)", "(це прочитання)", "(это прочтение)")),
    ("vat.split_payment.list_transition note", "paid only in 2027: either list binds", ("na starej albo na nowej liście", "on the old list or on the new one", "в старому або в новому списку", "в старом или в новом списке")),
    ("vat.split_payment.release note", "overdue taxes in instalments", ("rozłożone na raty", "in instalments", "розстрочено", "рассрочены")),
    ("vat.split_payment.protects note", "ordinary interest stays", ("zwykłe odsetki zostają", "ordinary interest stays", "звичайна пеня залишається", "обычная пеня остаётся")),
    ("vat.split_payment.protects note", "arrears above twice the VAT to deduct", ("większa niż dwukrotność VAT", "more than twice the VAT", "більша за подвоєний VAT", "больше удвоенного VAT")),
    ("pit.art22p.split_payment_until_2026 note", "the sanction in VAT stays", ("sankcja w VAT i grzywna zostają", "the sanction in VAT and the fine stay", "санкція у VAT і штраф залишаються", "санкция в VAT и штраф остаются")),
    ("split-payment-when a", "the buyer exempt from VAT", ("gdy masz zwolnienie z VAT", "when you are exempt from VAT", "коли ти звільнений від VAT", "когда ты освобождён от VAT")),
    ("split-payment-when a", "an invoice without VAT", ("bez kwoty VAT", "without an amount of VAT", "без суми VAT", "без суммы VAT")),
    ("split-payment-when a", "the old list around New Year", ("działa jeszcze stara", "the old one still works", "ще діє старий", "ещё действует старый")),
    ("split-payment-when a", "paid only in 2027: either list binds", ("na którejkolwiek z tych list", "on either list", "хоча б в одному з цих списків", "хотя бы в одном из этих списков")),
    ("split-payment-when a", "the seller settled all the VAT", ("sprzedawca rozliczył cały VAT", "the seller settled all the VAT", "відзвітував податковій за весь VAT", "отчитался перед налоговой за весь VAT")),
    ("vat.buyer_liability.services_2027 note", "only when the buyer had grounds to suppose it", ("miał podstawy przypuszczać", "had grounds to suppose", "мав підстави припускати", "имел основания предполагать")),
    ("vat.buyer_liability.services_2027 note", "small invoices add up in a month", ("przekroczyły w miesiącu 50 000", "exceeded 50,000", "перевищили за місяць 50 000", "не превысили за месяц 50 000")),
    ("pit.internet_relief note", "not on the flat tax", ("nie na podatku liniowym", "not on the flat tax", "не на лінійному податку", "не на линейном налоге")),
    ("pit.depreciation_rate_change_2027 note", "not for the return of 2026", ("nie dla zeznania za 2026", "not for the return for 2026", "не для декларації за 2026", "не для декларации за 2026")),
    ("pit.depreciation_rate_change_2027 note", "not on ryczałt", ("firmy na ryczałcie", "a business on ryczałt", "фірми на ryczałt", "фирмы на ryczałt")),
    ("ordynacja.remission_silent_2027 note", "not for instalments", ("nie dla rat", "not for instalments", "не для розстрочки", "не для рассрочки")),
    ("ordynacja.remission_silent_2027 note", "a summons ends the silence", ("wezwie do uzupełnienia", "asks in that time for missing parts", "попросить доповнити", "попросит дополнить")),
    ("ordynacja.remission_silent_2027 note", "not for ZUS", ("Składek ZUS to nie obejmuje", "ZUS contributions are not covered", "Внесків ZUS це не охоплює", "Взносов ZUS это не охватывает")),
    ("vat.vehicle_from_eu.from_2027 note", "who files no returns keeps the 14 days", ("nadal ma 14 dni", "still has 14 days", "і далі має 14 днів", "по-прежнему имеет 14 дней")),
    ("vat.vehicle_from_eu.from_2027 note", "a new vehicle from a private person", ("także od osoby prywatnej", "also a private person", "також у приватної особи", "также у частного лица")),
    ("vat.vehicle_from_eu.until_2026 note", "a new vehicle from a private person", ("także od osoby prywatnej", "also a private person", "також у приватної особи", "также у частного лица")),
    ("vat.registration.ends_with_ceidg_2027 note", "another activity with VAT", ("wynajem lokalu", "renting out premises", "здавання приміщення", "сдачи помещения")),
    ("pit.collected_payment.white_list_until_2026 note", "the liability for VAT stays", ("spoza białej listy zostaje", "outside the white list stays", "поза білим списком залишається", "вне белого списка остаётся")),
    ("pit.collected_payment.white_list_until_2026 note", "only above the threshold, between businesses", ("między firmami powyżej 15 000 zł", "between businesses above 15,000 zł", "між фірмами понад 15 000 zł", "между фирмами больше 15 000 zł")),
    ("pit.collected_payment.white_list_until_2026 note", "the notice has seven days", ("w 7 dni od pierwszego takiego przelewu", "within 7 days of the first such transfer", "за 7 днів від першого такого переказу", "в течение 7 дней с первого такого перевода")),
    ("pit.collected_payment.white_list_until_2026 note", "the notice does not help with cash", ("nie przy gotówce", "not with cash", "не при готівці", "не при наличных")),
    ("what-changes-2027 a", "other exceptions of KSeF stay", ("zostają inne wyjątki", "other exceptions stay", "інші винятки залишаються", "другие исключения остаются")),
    ("what-changes-2027 a", "a payment outside a payment account still costs the PIT cost", ("nadal odbiera go zapłata poza rachunkiem", "still does", "далі забирає її оплата поза", "по-прежнему отнимает его оплата вне")),
    ("what-changes-2027 a", "the penalties in VAT stay", ("odpowiedzialność w VAT zostają", "the liability in VAT stay", "відповідальність у VAT залишаються", "ответственность в VAT остаются")),
    ("vat.buyer_liability.services_2027 note", "an honest seller's debt", ("nierzetelnego rozliczania", "dishonest VAT accounting", "нечесним розрахунком", "нечестным расчётом")),
    ("what-changes-2027 a", "the relief for 2027 of who starts for 2026", ("ma ją też za 2027", "also has it for 2027", "має її і за 2027", "имеет её и за 2027")),
    ("what-changes-2027 a", "a receipt with a NIP is no invoice any more", ("paragon z Twoim NIP zwykle nie zastąpi", "a receipt with your NIP usually no longer stands in", "чек із твоїм NIP зазвичай не замінить", "чек с твоим NIP обычно не заменит")),
    ("what-changes-2027 a", "from which sum the buyer of services answers", ("dopiero przy fakturze od 15 000 zł i bez podzielonej", "only with an invoice from 15,000 zł and without split", "лише при фактурі від 15 000 zł і без розділеного", "только при фактуре от 15 000 zł и без раздельного")),
]


def unsaid(where, words, texts=TEXTS):
    return [lang for lang, word in zip(LANGS, words, strict=True) if word not in texts[where][lang]]


@pytest.mark.parametrize("where,what,words", SAID, ids=[f"{w}: {x}" for w, x, _ in SAID])
def test_an_exception_is_named_in_the_four_languages(where, what, words):
    assert not unsaid(where, words), what


def test_negative_control_an_exception_lost_in_one_language_is_caught():
    where, _, words = next(s for s in SAID if s[0] == "cash-register a")
    lost = dict(TEXTS[where], ru=TEXTS[where]["ru"].replace(words[3], ""))
    assert unsaid(where, words, {where: lost}) == ["ru"]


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
