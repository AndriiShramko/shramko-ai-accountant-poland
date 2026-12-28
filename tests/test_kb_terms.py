"""One term, one word in each language: a freelancer is not a liberal profession, the premium of a car is not a ZUS contribution,
a letter is not an e-mail. Every pair stands here with the wrong wording that was once in the texts."""
import re
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parent.parent
LANGS = ("pl", "en", "es", "uk", "ru")


def records():
    """All the words of a rule or of an answer, by language."""
    titles = yaml.safe_load((ROOT / "kb" / "titles.yaml").read_text(encoding="utf-8"))
    answers = yaml.safe_load((ROOT / "kb" / "answers.yaml").read_text(encoding="utf-8"))["answers"]
    rows = [(key, entry) for group in ("rules", "year_values") for key, entry in titles[group].items()] + [(row["id"], row) for row in answers]
    return {key: {lang: " ".join(entry[part][lang] for part in ("title", "note", "q", "a") if part in entry) for lang in LANGS} for key, entry in rows}


RECORDS = records()

# Term: the Polish words that call for it (None: the wrong word is wrong everywhere), then by language what must stand and what must not.
TERMS = {
    "liberal profession, not a freelancer": (r"woln\w+ zaw[oó]d", {
        "en": (r"liberal profession", r"freelanc"), "es": (r"profesi(?:ón|ones) liberal", r"[Ff]reelanc"), "uk": (r"wolny zawód", r"фриланс"), "ru": (r"wolny zawód", r"фриланс")}),
    "disability contribution, not a rent": (r"\brentow(?:e|a|ych|ą)\b", {
        "en": (r"[Dd]isability", r"\brent contribution"), "es": (r"incapacidad", r"cotizaci(?:ón|ones) (?:de|por) (?:renta|alquiler)"), "uk": (r"на випадок інвалідності", r"\bрентн"), "ru": (r"на случай инвалидности", r"\bрентн")}),
    "employment contract, not any work": (r"\betat", {
        "en": (r"[Ee]mployment", None), "es": (r"laboral", None), "uk": (r"[Тт]рудов", None), "ru": (r"[Тт]рудов", None)}),
    "by e-mail, not by post": (r"e-mail", {
        "en": (r"e-mail", None), "es": (r"correo electrónico", None), "uk": (r"електронн", None), "ru": (r"электронн", None)}),
    "from 2027, not since": (None, {
        "en": (None, r"\b[Ss]ince (?:\d+ [A-Z]\w+ )?(?:2027|2028)")}),
    "premium of a car policy, not a contribution": (r"ubezpieczeni\w+(?: \w+)*: składka|Składka na ubezpieczenie auta", {
        "en": (r"premium", None), "es": (r"\bprima\b", r"[Cc]otización del (?:coche|seguro)"), "uk": (r"страхова премія", r"[Сс]траховий внесок"), "ru": (r"страховая премия", r"[Сс]траховой взнос")}),
    "farmer exempt from VAT, not on the lump sum": (r"rolnik\w* ryczałtow", {
        "en": (r"VAT flat-rate farmers", r"(?<!VAT )flat-rate farmer"), "es": (r"agricultor\w* en régimen especial de VAT", r"agricultor\w* en (?:ryczałt|régimen especial(?! de VAT))"), "uk": (r"rolnik ryczałtowy", r"фермер\w* на ryczałt"), "ru": (r"rolnik ryczałtowy", r"фермер\w* на ryczałt")}),
    "a parcel by courier too": (r"pocztą lub kurierem", {
        "en": (r"post or courier", r"mail order"), "es": (r"por correo o (?:por )?mensajería", r"venta por correspondencia"), "uk": (r"поштою чи кур'єром", r"товар поштою"), "ru": (r"почтой или курьером", r"товар почтой")}),
    "registered seat, not an office": (r"bez siedziby", {
        "en": (r"no seat", None), "es": (r"sin domicilio social", r"\bsin (?:sede|oficina)\b"), "uk": (r"місцезнаходження", r"осідк"), "ru": (r"мест[оа] нахождения", r"без офиса")}),
    "combustion engine, not any engine": (r"spalinow", {
        "en": (r"combustion", None), "es": (r"combustión", None), "uk": (r"внутрішнього згоряння", None), "ru": (r"внутреннего сгорания", None)}),
    "goods of precious metal by annex 12": (r"metali szlachetnych", {
        "en": (r"annex 12", None), "es": (r"anexo 12", None), "uk": (r"додатка 12", None), "ru": (r"приложения 12", None)}),
    "a decree of the minister, not an order": (r"rozporządzeni", {
        "en": (r"regulation", None), "es": (r"[Rr]eglamento", r"\b[Oo]rden ministerial|\ben una orden\b"), "uk": (r"постанов", r"розпорядж"), "ru": (r"постановлени", r"распоряж")}),
    "deduction, not subtraction": (None, {
        "es": (None, r"\b(?:[Rr]est|[Dd]escont|[Dd]escuent)\w+ (?:el |del |ese )?VAT"), "uk": (None, r"\bвіднім"), "ru": (None, r"льгот\w* на детей")}),
    "form of taxation": (None, {
        "es": (None, r"forma del? impuesto"), "ru": (None, r"форм\w налога\b")}),
    "a fiscal offence, not a crime": (None, {
        "en": (None, r"\bpenal code"), "es": (None, r"\bpenal\b|\b[Dd]elitos?\b(?! fiscal)"), "uk": (None, r"кримінал"), "ru": (None, r"уголовн")}),
    "no code of our own lists": (None, {lang: (None, r"\bOQ-") for lang in LANGS}),
    # Spanish: the column "Not" of skills/jdg-accounting/references/words-es.md.
    "permanent establishment, not a fixed address": (r"stał\w+ miejsc\w+ prowadzenia", {
        "es": (r"establecimiento permanente", r"(?:establecimiento|lugar) fijo")}),
    "tax card, not a card to pay with": (r"\b[Kk]art\w+ podatkow", {
        "es": (r"[Cc]uota fija", r"[Tt]arjeta (?:fiscal|tributaria|de impuestos)")}),
    "advance of the income tax": (r"zaliczk", {
        "es": (r"[Aa]nticipo", r"[Pp]agos? a cuenta")}),
    "insolvency before a court": (r"upadłoś", {
        "es": (r"concurso", r"[Bb]ancarrota|[Qq]uiebra")}),
    "contract of mandate, not a term of office": (r"\b[Uu]mow\w+ zleceni|\b[Zz]leceni(?:e|a|em|u) (?:i|a|oraz) firm|zleceniobiorc", {
        "es": (r"[Cc]ontratos? de mandato", r"(?<!ontrato de )(?<!ontratos de )\bmandato\b")}),
    "full accounting, not any book": (r"ksi[ęą]g\w* rachunkow", {
        "es": (r"contabilidad completa", r"libros (?:de contabilidad|contables)")}),
    "the day the VAT falls due, not a duty": (r"obowiąz\w+ podatkow", {
        "es": (r"devengo", r"[Oo]bligación tributaria")}),
    "corrected invoice, not a credit note": (r"faktur\w+ korygując", {
        "es": (r"rectificativa", r"[Nn]otas? de crédito")}),
    "cash register, not any cash box": (r"\b[Kk]as\w+ (?:fiskaln|rejestruj)", {
        "es": (r"[Cc]aja registradora", r"[Cc]aja fiscal")}),
    "sanction in VAT, not a debt": (r"dodatkow\w+ zobowiązani", {
        "es": (r"recargo sancionador", r"[Dd]euda adicional")}),
    "ground for insurance, not a title": (r"tytuł\w* do ubezpiecze|inn\w+ tytuł", {
        "es": (r"motivos? de seguro", r"\b[Tt]ítulos?\b")}),
    "claim for payment, not a loan": (r"wierzytelno", {
        "es": (r"derechos? de cobro", r"\b[Cc]réditos?\b")}),
    "overpaid money": (r"[Nn]adpłat", {
        "es": (r"[Ee]xceso|de más", r"[Ss]obrepago")}),
    "application to an office, not a program": (r"\b[Ww]nios(?:ek|k)", {
        "es": (r"[Ss]olicit", r"\b[Aa]plicaci(?:ón|ones) (?:a|ante|de|para|RWS)\b")}),
    "health contribution": (r"[Ss]kładk\w+ zdrowotn", {
        "es": (r"[Cc]otiza", r"\b[Cc]ontribuci(?:ón|ones)\b")}),
    "pension of ZUS, not income": (r"\brent(?:a|y|ę|ą)\b", {
        "es": (r"pensi(?:ón|ones)", None)}),
    "the letter that names one's own offence": (r"czynn\w+ żal", {
        "es": (r"czynny żal", r"[Aa]rrepentimiento")}),
    "petty fiscal offence": (r"[Ww]ykroczeni", {
        "es": (r"infracción fiscal leve", r"\b[Ff]altas? (?:fiscal|leve)")}),
    "working day": (r"dni\w* robocz|dniu roboczym|dnia roboczego|dzień roboczy", {
        "es": (r"hábil", None)}),
    "day free of work, a Saturday too": (r"woln\w+ od pracy", {
        "es": (r"no (?:laborable|hábil)", None)}),
}


def slips(term, texts):
    """Languages of one record where the term is lost or the wrong word stands."""
    asked, by_language = TERMS[term]
    said = asked is not None and re.search(asked, texts["pl"])
    return [lang for lang, (must, never) in by_language.items()
            if (said and must and not re.search(must, texts[lang])) or (never and re.search(never, texts[lang]))]


@pytest.mark.parametrize("term", TERMS)
def test_a_term_has_its_own_word_in_each_language(term):
    wrong = {key: found for key, texts in RECORDS.items() if (found := slips(term, texts))}
    assert not wrong, term


@pytest.mark.parametrize("term", [t for t, (asked, _) in TERMS.items() if asked])
def test_the_polish_texts_still_use_the_term(term):
    """A row that no text calls for checks nothing."""
    assert any(re.search(TERMS[term][0], texts["pl"]) for texts in RECORDS.values())


# The wording that once stood in the texts, by language, after the Polish it was made from.
WRONG = {
    "liberal profession, not a freelancer": ("w wolnym zawodzie", {"en": "a freelancer", "es": "un freelance", "uk": "фрилансер", "ru": "фрилансер"}),
    "disability contribution, not a rent": ("składki rentowe", {"en": "a rent contribution", "es": "cotizaciones de alquiler", "uk": "рентні внески", "ru": "рентные взносы"}),
    "employment contract, not any work": ("firma i etat", {"en": "a job and a business", "es": "un trabajo y una empresa", "uk": "робота і фірма", "ru": "работа и фирма"}),
    "by e-mail, not by post": ("przychodzą e-mailem", {"en": "come by post", "es": "llegan por correo", "uk": "приходять поштою", "ru": "приходят по почте"}),
    "from 2027, not since": ("od 2027 r.", {"en": "Since 1 January 2027 the cash register"}),
    "premium of a car policy, not a contribution": ("Składka na ubezpieczenie auta", {"en": "the contribution", "es": "Cotización del seguro del coche", "uk": "Страховий внесок за авто", "ru": "Страховой взнос за автомобиль"}),
    "farmer exempt from VAT, not on the lump sum": ("rolnikom ryczałtowym", {"en": "flat-rate farmers", "es": "a agricultores en régimen especial", "uk": "фермерам на ryczałt", "ru": "фермерам на ryczałt"}),
    "a parcel by courier too": ("pocztą lub kurierem", {"en": "in mail order", "es": "en la venta por correspondencia", "uk": "товар поштою", "ru": "товар почтой"}),
    "registered seat, not an office": ("bez siedziby w Polsce", {"en": "without an office", "es": "sin oficina en Polonia", "uk": "без осідку", "ru": "без офиса"}),
    "combustion engine, not any engine": ("samochód spalinowy", {"en": "a car with an engine", "es": "un coche con motor", "uk": "авто з двигуном", "ru": "автомобиль с двигателем"}),
    "goods of precious metal by annex 12": ("towary z metali szlachetnych", {"en": "jewellery", "es": "joyas", "uk": "прикраси", "ru": "изделия"}),
    "a decree of the minister, not an order": ("w rozporządzeniu", {"en": "in an order", "es": "en una orden", "uk": "у розпорядженні", "ru": "в распоряжении"}),
    "deduction, not subtraction": ("odlicza się", {"es": "se resta el VAT", "uk": "віднімають VAT", "ru": "льготу на детей"}),
    "form of taxation": ("forma opodatkowania", {"es": "la forma del impuesto", "ru": "форма налога"}),
    "a fiscal offence, not a crime": ("karnie skarbowo", {"en": "under the fiscal penal code", "es": "en el código penal fiscal", "uk": "податковим кримінальним кодексом", "ru": "уголовно-фискального производства"}),
    "no code of our own lists": ("(OQ-CAR)", {"en": "(OQ-CAR)", "es": "(OQ-CAR)", "uk": "(OQ-CAR)", "ru": "(OQ-CAR)"}),
    "permanent establishment, not a fixed address": ("bez stałego miejsca prowadzenia działalności", {"es": "sin establecimiento fijo"}),
    "tax card, not a card to pay with": ("na karcie podatkowej", {"es": "con tarjeta tributaria"}),
    "advance of the income tax": ("zaliczka na PIT", {"es": "el pago a cuenta del PIT"}),
    "insolvency before a court": ("w upadłości", {"es": "en bancarrota"}),
    "contract of mandate, not a term of office": ("umowa zlecenia", {"es": "un mandato y una empresa"}),
    "full accounting, not any book": ("księgi rachunkowe", {"es": "libros de contabilidad"}),
    "the day the VAT falls due, not a duty": ("dzień obowiązku podatkowego", {"es": "el día de la obligación tributaria"}),
    "corrected invoice, not a credit note": ("faktura korygująca", {"es": "una nota de crédito"}),
    "cash register, not any cash box": ("kasa fiskalna", {"es": "una caja fiscal"}),
    "sanction in VAT, not a debt": ("dodatkowe zobowiązanie", {"es": "una deuda adicional"}),
    "ground for insurance, not a title": ("bez innego tytułu", {"es": "sin otro título"}),
    "claim for payment, not a loan": ("zbycie wierzytelności", {"es": "la venta del crédito"}),
    "overpaid money": ("zwrot nadpłaty", {"es": "la devolución del sobrepago"}),
    "application to an office, not a program": ("wniosek RWS", {"es": "la aplicación RWS"}),
    "health contribution": ("składka zdrowotna", {"es": "la contribución de salud"}),
    "pension of ZUS, not income": ("emerytura lub renta", {"es": "la renta de ZUS"}),
    "the letter that names one's own offence": ("złóż czynny żal", {"es": "presente un arrepentimiento"}),
    "petty fiscal offence": ("wykroczenie skarbowe", {"es": "una falta fiscal"}),
    "working day": ("następnego dnia roboczego", {"es": "al día siguiente"}),
    "day free of work, a Saturday too": ("dzień wolny od pracy", {"es": "el día festivo"}),
}


@pytest.mark.parametrize("term", TERMS)
def test_negative_control_the_wrong_word_is_caught_in_each_language(term):
    polish, wrong = WRONG[term]
    texts = {**dict.fromkeys(LANGS, ""), "pl": polish, **wrong}
    assert set(slips(term, texts)) == set(TERMS[term][1])
    assert all(re.search(never, texts[lang]) for lang, (_, never) in TERMS[term][1].items() if never)          # not only because the right word is missing


# Words of the same column that no Spanish text may hold, whatever the Polish says, each with the wrong wording.
NEVER_IN_SPANISH = {
    r"\b[Aa]utónom": "el autónomo exento de VAT",
    r"\b[Ff]irmas?\b": "la firma exenta de VAT",
    r"\b[Pp]ersonas? privada": "a una persona privada",
    r"\bHacienda\b": "Hacienda se lo devuelve",
    r"\b[Cc]ost[eo]s (?:deducibles|fiscales|de obtención)": "los costes deducibles",
    r"\b[Aa]livio": "el alivio de ZUS",
    r"\b[Tt]érminos?\b": "el término vence",
    r"(?:[Dd]eclaración|JPK\w*) rectificativ": "una declaración rectificativa",
    r"\b[Nn]o (?:hay|tiene|tienen|tengo) que\b": "no hay que enviarlo",
}


@pytest.mark.parametrize("never", NEVER_IN_SPANISH)
def test_a_false_friend_stands_in_no_spanish_text(never):
    assert re.search(never, NEVER_IN_SPANISH[never])
    assert not [key for key, texts in RECORDS.items() if re.search(never, texts["es"])]
