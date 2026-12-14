"""Engine tests on synthetic numbers only (no real taxpayer data in this repo)."""
from datetime import date
from decimal import Decimal as D

import pytest

from shramko_ksiegowy import calendar_pl, money, pit, vat, zus


def test_rounding_ordynacja_art_63():
    assert money.full_zloty("100.49") == D("100")
    assert money.full_zloty("100.50") == D("101")
    assert money.grosze("1.005") == D("1.01")
    with pytest.raises(TypeError):
        money.d(1.5)


def test_easter_and_holidays():
    assert calendar_pl.easter_sunday(2026) == date(2026, 4, 5)
    assert calendar_pl.easter_sunday(2027) == date(2027, 3, 28)
    assert date(2026, 12, 24) in calendar_pl.public_holidays(2026)


def test_deadline_shift():
    assert calendar_pl.monthly_deadline(2026, 10, 25) == date(2026, 10, 26)  # Sunday -> Monday
    assert calendar_pl.monthly_deadline(2026, 10, 20) == date(2026, 10, 20)  # Tuesday
    assert calendar_pl.monthly_deadline(2026, 9, 20) == date(2026, 9, 21)    # Sunday -> Monday
    assert calendar_pl.previous_working_day(date(2026, 9, 2)) == date(2026, 9, 1)


def test_pit_scale_and_advances():
    assert pit.tax_on_scale(D("50000"), 2026) == D("2400.00")
    assert pit.tax_on_scale(D("130000"), 2026) == D("14000.00")
    assert pit.tax_on_scale(D("20000"), 2026) == D("0")
    r = pit.advance_skala("60000.40", "0", "3000", 2026)
    assert r.tax_base == D("60000") and r.cumulative_tax == D("3600") and r.advance_due == D("600")
    # loss month: no refund
    assert pit.advance_skala("40000", "0", "3000", 2026).advance_due == D("0")


def test_zus_standard_base_2026():
    s = zus.social("5652.00", date(2026, 10, 1))
    assert (s.emerytalne, s.rentowe, s.chorobowe, s.wypadkowe, s.fundusz_pracy) == (
        D("1103.27"), D("452.16"), D("138.47"), D("94.39"), D("138.47"))
    assert s.total == D("1926.76")


def test_zus_low_base_no_fundusz_pracy():
    s = zus.social("3000.00", date(2026, 10, 1))
    assert s.fundusz_pracy == D("0")


def test_health_skala_minimum_and_percentage():
    assert zus.health_skala("-1500", date(2026, 10, 1)) == D("432.54")
    assert zus.health_skala("10000", date(2026, 10, 1)) == D("900.00")


def test_health_minimum_switches_on_1_february_not_1_january():
    # regression: January belongs to the previous health-contribution year
    assert zus.health_skala("0", date(2026, 1, 15)) == D("314.96")
    assert zus.health_skala("0", date(2026, 2, 1)) == D("432.54")


def test_health_base_minus_social_paid():
    # art. 81 ust. 2c: income of the previous month minus social contributions paid in it
    assert zus.health_skala("10000", date(2026, 10, 1), social_paid_in_previous_month="1000") == D("810.00")


def test_vat_declaration_carryover_and_reverse_charge():
    entries = [
        {"number": "S1", "vat_treatment": "domestic_23", "net_pln": "1000.00", "vat_pln": "230.00"},
        {"number": "S2", "vat_treatment": "services_eu_28b", "net_pln": "5000.40", "counterparty_vat_id": "DE123"},
        {"number": "C1", "vat_treatment": "other", "net_pln": "100.00", "vat_pln": "23.00"},
        {"number": "C2", "vat_treatment": "import_services_eu_28b", "net_pln": "200.00", "vat_pln": "46.00"},
        {"number": "C3", "vat_treatment": "no_deduction", "net_pln": "50.00", "vat_pln": "11.50"},
    ]
    r = vat.declaration(entries, carryover_from_previous="150")
    f = r.fields
    assert f["P_11"] == D("5000") and f["P_12"] == D("5000")
    assert f["P_38"] == D("276")            # 230 + 46
    assert f["P_48"] == D("219")            # 150 + 23 + 46
    assert r.to_pay == D("57") and r.carry_forward == D("0")
    assert r.vat_ue == [{"part": "E", "vat_id": "DE123", "net_pln": D("5000.40")}]


def test_late_interest():
    from shramko_ksiegowy.interest import late_interest
    assert late_interest("1000", date(2026, 4, 20), date(2026, 10, 20)) == D("53")   # 183 days x 10.5%
    assert late_interest("50", date(2026, 9, 20), date(2026, 10, 20)) == D("0")      # below 8.70 zl
    assert late_interest("1000", date(2026, 10, 20), date(2026, 10, 20)) == D("0")   # on time
