"""Polish statutory deadlines: public holidays, the weekend/holiday shift
(Ordynacja podatkowa art. 12 §5) and the list of deadlines of a JDG on the
progressive scale with monthly VAT.

  python -m shramko_ksiegowy.calendar_pl --days 60
"""
import argparse
import json
import sys
from datetime import date, timedelta

from . import rules


def easter_sunday(year: int) -> date:
    """Anonymous Gregorian algorithm."""
    a = year % 19
    b, c = divmod(year, 100)
    d_, e = divmod(b, 4)
    f = (b + 8) // 25
    g = (b - f + 1) // 3
    h = (19 * a + b - d_ - g + 15) % 30
    i, k = divmod(c, 4)
    l_ = (32 + 2 * e + 2 * i - h - k) % 7
    m = (a + 11 * h + 22 * l_) // 451
    month, day = divmod(h + l_ - 7 * m + 114, 31)
    return date(year, month, day + 1)


def public_holidays(year: int) -> set[date]:
    """Days free from work under ustawa z 18.01.1951 o dniach wolnych od pracy.
    24 December is a public holiday from 2025 onward."""
    e = easter_sunday(year)
    days = {
        date(year, 1, 1), date(year, 1, 6),
        e, e + timedelta(days=1),            # Easter Sunday, Easter Monday
        date(year, 5, 1), date(year, 5, 3),
        e + timedelta(days=49),              # Pentecost Sunday
        e + timedelta(days=60),              # Corpus Christi
        date(year, 8, 15), date(year, 11, 1), date(year, 11, 11),
        date(year, 12, 25), date(year, 12, 26),
    }
    if year >= 2025:
        days.add(date(year, 12, 24))
    return days


def is_working_day(day: date) -> bool:
    return day.weekday() < 5 and day not in public_holidays(day.year)


def shift_deadline(day: date) -> date:
    """A deadline on Saturday, Sunday or a public holiday moves to the next working day."""
    while not is_working_day(day):
        day += timedelta(days=1)
    return day


def monthly_deadline(year: int, month: int, day_of_month: int) -> date:
    return shift_deadline(date(year, month, day_of_month))


def previous_working_day(day: date) -> date:
    """Last working day strictly before `day` (used for NBP rate selection)."""
    day -= timedelta(days=1)
    while not is_working_day(day):
        day -= timedelta(days=1)
    return day


def _previous_month(year: int, month: int) -> str:
    return f"{year - 1}-12" if month == 1 else f"{year}-{month - 1:02d}"


def _book_files(tax_year: int) -> list[str]:
    """What is sent with the annual return: the book, and the fixed-asset register unless its year is exempt."""
    first, last = map(int, rules.rule("pit.jpk_st.exempt_years")["value"].split("–"))
    return ["JPK_PKPIR"] if first <= tax_year <= last else ["JPK_PKPIR", "JPK_ST"]


def _month_deadlines(year: int, month: int) -> list[dict]:
    """Everything due in calendar month year-month, for the previous month or year.
    Each deadline names the rule of rulebook/pl/law.yaml it comes from."""
    period = _previous_month(year, month)
    d20 = monthly_deadline(year, month, 20)
    d25 = monthly_deadline(year, month, 25)
    zus_note = {2: (" with the Mały ZUS Plus data", " с данными Mały ZUS Plus"),
                5: (" with the annual health settlement", " с годовым расчётом здоровья")}.get(month, ("", ""))
    zus_rule = {2: "sus.mzp.data_in_january_dra", 5: "zdr.annual_settlement"}.get(month, "sus.due_day")
    out = [
        {"date": d20, "code": "zus", "period": period, "rule_id": zus_rule,
         "what": f"ZUS: DRA and payment for {period}{zus_note[0]}",
         "what_ru": f"ZUS: DRA и оплата за {period}{zus_note[1]}"},
        # one line for both: ryczałt has the same day, December included (pit.ryczalt.payment_due_day)
        {"date": d20, "code": "pit", "period": period, "rule_id": "pit.advance_due_day",
         "what": f"PIT advance for {period} (on ryczałt: the ryczałt for that month)",
         "what_ru": f"Аванс PIT за {period} (на ryczałt: сам ryczałt за этот месяц)"},
        {"date": d20, "code": "kpir", "period": period, "rule_id": "kpir.entries_due",
         "what": f"KPiR entries for {period}", "what_ru": f"Записи KPiR за {period}"},
        {"date": d25, "code": "jpk", "period": period, "rule_id": "vat.declaration.due_day",
         "what": f"JPK_V7M and VAT for {period}, VAT-UE if there were EU transactions",
         "what_ru": f"JPK_V7M и VAT за {period}, VAT-UE если были операции в ЕС"},
    ]
    if month == 1:                                 # neither is shifted: the day named by the act is the safe one
        out.append({"date": date(year, 1, 31), "code": "mzp", "period": str(year), "rule_id": "sus.mzp.registration_in_january",
                    "what": f"ZUS: new registration when moving to Mały ZUS Plus from January {year}",
                    "what_ru": f"ZUS: перерегистрация при переходе на Mały ZUS Plus с января {year}"})
        out.append({"date": date(year, 1, 31), "code": "mzp_leave", "period": str(year), "rule_id": "sus.mzp.leaving",
                    "what": f"ZUS: new registration with the code of full ZUS, if Mały ZUS Plus ended with {year - 1} (revenue over the limit or the months used up); the deregistration (ZWUA) goes first and may be sent in December",
                    "what_ru": f"ZUS: перерегистрация с кодом полного ZUS, если Mały ZUS Plus закончился с {year - 1} годом (выручка выше лимита или месяцы исчерпаны); сначала снятие с учёта (ZWUA), его можно отправить ещё в декабре"})
    if month == 5:                                 # a month after the day of the return, as long as an application is needed
        refund = shift_deadline(date(year, 5, 30))
        if refund <= rules.rule("zdr.refund_application")["effective_to"]:
            out.append({"date": refund, "code": "zdr_refund", "period": str(year - 1), "rule_id": "zdr.refund_application",
                        "what": f"Application for the overpaid health contribution of {year - 1}, if there is one",
                        "what_ru": f"Заявление на возврат переплаты здоровья за {year - 1}, если она есть"})
    if month == 4:
        out.append({"date": shift_deadline(date(year, 4, 30)), "code": "pit36", "period": str(year - 1),
                    "rule_id": "pit.return_deadline", "what": f"PIT-36 for {year - 1} (tax scale)",
                    "what_ru": f"PIT-36 за {year - 1} (шкала)"})
        # the calendar does not know the form of taxation: the line itself says whom it concerns
        out.append({"date": shift_deadline(date(year, 4, 30)), "code": "pit28", "period": str(year - 1),
                    "rule_id": "pit.ryczalt.return_deadline",
                    "what": f"PIT-28 for {year - 1}, only for those on ryczałt (a business or private renting)",
                    "what_ru": f"PIT-28 за {year - 1}, только для тех, кто на ryczałt (фирма или частная аренда)"})
        if year >= 2027:
            out.append({"date": shift_deadline(date(year, 4, 30)), "code": "jpk_pkpir", "period": str(year - 1),
                        "rule_id": "pit.jpk_pkpir_and_st", "what": f"{' and '.join(_book_files(year - 1))} for {year - 1}",
                        "what_ru": f"{' и '.join(_book_files(year - 1))} за {year - 1}"})
    if month == 12:
        out.append({"date": date(year, 12, 31), "code": "spis", "period": str(year),
                    "rule_id": "kpir.spis_z_natury", "what": f"Spis z natury at the end of {year}",
                    "what_ru": f"Spis z natury на конец {year}"})
    return out


def legal_deadlines(start: date, end: date, rws_free_month: str = None) -> list[dict]:
    """Deadlines between two days, both included, by date. `rws_free_month` (YYYY-MM)
    adds the last day to apply for that free month (SUS art. 36d ust. 1); that day is
    not shifted, since the application must be filed within the month before."""
    out, year, month = [], start.year, start.month
    while (year, month) <= (end.year, end.month):
        out += _month_deadlines(year, month)
        year, month = (year + 1, 1) if month == 12 else (year, month + 1)
    if rws_free_month:
        y, m = map(int, rws_free_month.split("-"))
        last = date(y, m, 1) - timedelta(days=1)
        out.append({"date": last, "code": "rws", "period": rws_free_month, "rule_id": "sus.rws.filing_month",
                    "what": f"RWS application for {rws_free_month}", "what_ru": f"Заявление RWS на {rws_free_month}"})
    return sorted((x for x in out if start <= x["date"] <= end), key=lambda x: (x["date"], x["code"]))


def main(argv=None):
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(description="Statutory deadlines of a JDG in the coming days.")
    ap.add_argument("--days", type=int, default=30)
    ap.add_argument("--from", dest="start", help="YYYY-MM-DD (default: today)")
    ap.add_argument("--rws", help="free month YYYY-MM, adds the last day of the application")
    a = ap.parse_args(argv)
    start = date.fromisoformat(a.start) if a.start else date.today()
    rows = legal_deadlines(start, start + timedelta(days=a.days), a.rws)
    print(json.dumps([{**x, "date": x["date"].isoformat()} for x in rows], ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
