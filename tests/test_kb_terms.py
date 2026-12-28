"""One term, one word in each language: a freelancer is not a liberal profession, the premium of a car is not a ZUS contribution,
a letter is not an e-mail. Every pair stands here with the wrong wording that was once in the texts."""
import re
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parent.parent
LANGS = ("pl", "en", "uk", "ru")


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
        "en": (r"liberal profession", r"freelanc"), "uk": (r"wolny zawód", r"фриланс"), "ru": (r"wolny zawód", r"фриланс")}),
    "disability contribution, not a rent": (r"\brentow(?:e|a|ych|ą)\b", {
        "en": (r"[Dd]isability", r"\brent contribution"), "uk": (r"на випадок інвалідності", r"\bрентн"), "ru": (r"на случай инвалидности", r"\bрентн")}),
    "employment contract, not any work": (r"\betat", {
        "en": (r"[Ee]mployment", None), "uk": (r"[Тт]рудов", None), "ru": (r"[Тт]рудов", None)}),
    "by e-mail, not by post": (r"e-mail", {
        "en": (r"e-mail", None), "uk": (r"електронн", None), "ru": (r"электронн", None)}),
    "from 2027, not since": (None, {
        "en": (None, r"\b[Ss]ince (?:\d+ [A-Z]\w+ )?(?:2027|2028)")}),
    "premium of a car policy, not a contribution": (r"ubezpieczeni\w+(?: \w+)*: składka|Składka na ubezpieczenie auta", {
        "en": (r"premium", None), "uk": (r"страхова премія", r"[Сс]траховий внесок"), "ru": (r"страховая премия", r"[Сс]траховой взнос")}),
    "farmer exempt from VAT, not on the lump sum": (r"rolnik\w* ryczałtow", {
        "en": (r"VAT flat-rate farmers", r"(?<!VAT )flat-rate farmer"), "uk": (r"rolnik ryczałtowy", r"фермер\w* на ryczałt"), "ru": (r"rolnik ryczałtowy", r"фермер\w* на ryczałt")}),
    "a parcel by courier too": (r"pocztą lub kurierem", {
        "en": (r"post or courier", r"mail order"), "uk": (r"поштою чи кур'єром", r"товар поштою"), "ru": (r"почтой или курьером", r"товар почтой")}),
    "registered seat, not an office": (r"bez siedziby", {
        "en": (r"no seat", None), "uk": (r"місцезнаходження", r"осідк"), "ru": (r"мест[оа] нахождения", r"без офиса")}),
    "combustion engine, not any engine": (r"spalinow", {
        "en": (r"combustion", None), "uk": (r"внутрішнього згоряння", None), "ru": (r"внутреннего сгорания", None)}),
    "goods of precious metal by annex 12": (r"metali szlachetnych", {
        "en": (r"annex 12", None), "uk": (r"додатка 12", None), "ru": (r"приложения 12", None)}),
    "a decree of the minister, not an order": (r"rozporządzeni", {
        "en": (r"regulation", None), "uk": (r"постанов", r"розпорядж"), "ru": (r"постановлени", r"распоряж")}),
    "deduction, not subtraction": (None, {
        "uk": (None, r"\bвіднім"), "ru": (None, r"льгот\w* на детей")}),
    "form of taxation": (None, {
        "ru": (None, r"форм\w налога\b")}),
    "a fiscal offence, not a crime": (None, {
        "en": (None, r"\bpenal code"), "uk": (None, r"кримінал"), "ru": (None, r"уголовн")}),
    "no code of our own lists": (None, {lang: (None, r"\bOQ-") for lang in LANGS}),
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
    "liberal profession, not a freelancer": ("w wolnym zawodzie", {"en": "a freelancer", "uk": "фрилансер", "ru": "фрилансер"}),
    "disability contribution, not a rent": ("składki rentowe", {"en": "a rent contribution", "uk": "рентні внески", "ru": "рентные взносы"}),
    "employment contract, not any work": ("firma i etat", {"en": "a job and a business", "uk": "робота і фірма", "ru": "работа и фирма"}),
    "by e-mail, not by post": ("przychodzą e-mailem", {"en": "come by post", "uk": "приходять поштою", "ru": "приходят по почте"}),
    "from 2027, not since": ("od 2027 r.", {"en": "Since 1 January 2027 the cash register"}),
    "premium of a car policy, not a contribution": ("Składka na ubezpieczenie auta", {"en": "the contribution", "uk": "Страховий внесок за авто", "ru": "Страховой взнос за автомобиль"}),
    "farmer exempt from VAT, not on the lump sum": ("rolnikom ryczałtowym", {"en": "flat-rate farmers", "uk": "фермерам на ryczałt", "ru": "фермерам на ryczałt"}),
    "a parcel by courier too": ("pocztą lub kurierem", {"en": "in mail order", "uk": "товар поштою", "ru": "товар почтой"}),
    "registered seat, not an office": ("bez siedziby w Polsce", {"en": "without an office", "uk": "без осідку", "ru": "без офиса"}),
    "combustion engine, not any engine": ("samochód spalinowy", {"en": "a car with an engine", "uk": "авто з двигуном", "ru": "автомобиль с двигателем"}),
    "goods of precious metal by annex 12": ("towary z metali szlachetnych", {"en": "jewellery", "uk": "прикраси", "ru": "изделия"}),
    "a decree of the minister, not an order": ("w rozporządzeniu", {"en": "in an order", "uk": "у розпорядженні", "ru": "в распоряжении"}),
    "deduction, not subtraction": ("odlicza się", {"uk": "віднімають VAT", "ru": "льготу на детей"}),
    "form of taxation": ("forma opodatkowania", {"ru": "форма налога"}),
    "a fiscal offence, not a crime": ("karnie skarbowo", {"en": "under the fiscal penal code", "uk": "податковим кримінальним кодексом", "ru": "уголовно-фискального производства"}),
    "no code of our own lists": ("(OQ-CAR)", {"en": "(OQ-CAR)", "uk": "(OQ-CAR)", "ru": "(OQ-CAR)"}),
}


@pytest.mark.parametrize("term", TERMS)
def test_negative_control_the_wrong_word_is_caught_in_each_language(term):
    polish, wrong = WRONG[term]
    assert set(slips(term, {"pl": polish, "en": "", "uk": "", "ru": "", **wrong})) == set(TERMS[term][1])
