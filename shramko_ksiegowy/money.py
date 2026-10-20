"""Money arithmetic with Polish rounding rules.

All amounts are Decimal. Never use float for money.
"""
from decimal import ROUND_HALF_UP, Decimal

ZERO = Decimal("0")
GROSZ = Decimal("0.01")
ZLOTY = Decimal("1")


def d(value) -> Decimal:
    """Parse a number given as str/int/Decimal (floats are rejected on purpose)."""
    if isinstance(value, float):
        raise TypeError("pass money as str or Decimal, not float")
    if isinstance(value, str):
        value = value.replace(" ", "").replace(" ", "").replace(",", ".")
    return Decimal(value)


def grosze(value) -> Decimal:
    """Round to 0.01 zł, half up (contributions, VAT amounts on invoices)."""
    return d(value).quantize(GROSZ, rounding=ROUND_HALF_UP)


def full_zloty(value) -> Decimal:
    """Ordynacja podatkowa art. 63 §1: tax bases and tax amounts are rounded to
    full złoty — below 50 gr is dropped, 50 gr and more rounds up."""
    return d(value).quantize(ZLOTY, rounding=ROUND_HALF_UP)
