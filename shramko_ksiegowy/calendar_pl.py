"""Polish statutory deadlines: public holidays and the weekend/holiday shift
(Ordynacja podatkowa art. 12 §5)."""
from datetime import date, timedelta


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
