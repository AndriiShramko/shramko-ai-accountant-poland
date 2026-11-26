"""Cross-check of an office's monthly figures. Invented numbers."""
from decimal import Decimal as D

from shramko_ksiegowy.crosscheck import crosscheck


def test_reproduces_office_method_and_shows_lawful_fork():
    r = crosscheck("2026-10", D("60000.00"), D("2500"), D("12000.00"), D("3000.00"),
                   health_loss_carry=D("1000.00"), social_paid_ytd=D("8000.00"),
                   social_paid_prev_month=D("900.00"), office_pit="1100", office_zus="1939.20")
    # office method: round(0.12 * 60000 - 3600) - 2500 = 1100
    assert r["office_method"]["pit_advance"] == "1100"
    # health 9 % of (12000 - 1000) = 990.00; social on base 3000 with chorobowe = 949.20
    assert r["office_method"]["health"] == "990.00"
    assert r["reproduced"] == {"pit": True, "zus": True}
    # with deductions: base 52000 -> 2640 - 2500 = 140; health 9 % of 10100 = 909.00
    assert r["with_deductions"]["pit_advance"] == "140"
    assert r["with_deductions"]["health"] == "909.00"
    assert D(r["difference_pit"]) == D("960")


def test_rws_month_has_no_social_part():
    r = crosscheck("2026-12", D("50000"), D("0"), D("5000"), D("3000"), rws=True)
    assert r["office_method"]["social"] == "0"
    assert D(r["office_method"]["zus_total"]) == D(r["office_method"]["health"])
