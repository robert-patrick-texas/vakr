"""A circuit's rates in Mb/s and in bit/s (META-007, Appendix E.41).

A carrier sells a circuit in Mb/s, so a person types Mb/s, with at most two
decimals. vakr stores whole bits per second, so sums stay exact (E.41). The
conversion uses integers and decimals only: 0.07 Mb/s is 70,000 bit/s, not
the 70,000.00000000001 of binary arithmetic. A rate with more decimals is
refused, never rounded.

Dependencies:
    decimal: Exact decimal numbers.
    vakr.domain.errors: ``ValidationError``.

Safety:
    Pure. Messages name the field, never the value.

Example:
    >>> mbps_to_bps(1.54, "down_mbps"), str(bps_to_mbps(1_540_000))
    (1540000, '1.54')
"""

from decimal import Decimal

from vakr.domain.errors import ValidationError

MIN_MBPS = Decimal("0.01")
MAX_MBPS = Decimal(10_000_000)
_BPS_PER_MBPS = 1_000_000


def mbps_to_bps(mbps: Decimal | float, field: str) -> int:
    """Convert a rate that a person typed into whole bits per second (E.41).

    Args:
        mbps: The rate in Mb/s. A float is read as its shortest decimal text,
            which is what was typed.
        field: Field name for the error message.

    Returns:
        int: The same rate in bits per second, exactly.

    Raises:
        ValidationError: If it is not a finite number, is outside 0.01 to
            10,000,000 Mb/s, or has more than two decimals.
    """
    number = isinstance(mbps, Decimal | int | float) and not isinstance(mbps, bool)
    exact = Decimal(str(mbps)) if number else Decimal("NaN")
    if not exact.is_finite():
        raise ValidationError(f"{field} must be a number of Mb/s", field=field)
    if not MIN_MBPS <= exact <= MAX_MBPS:
        raise ValidationError(f"{field} must be from 0.01 to 10,000,000 Mb/s", field=field)
    # Integers, because decimal arithmetic rounds a long fraction to 28 digits.
    top, bottom = exact.as_integer_ratio()
    if top * 100 % bottom:
        raise ValidationError(f"{field} takes at most two decimals", field=field)
    return top * _BPS_PER_MBPS // bottom


def bps_to_mbps(bps: int) -> Decimal:
    """Convert a stored rate into the Mb/s a person reads.

    Args:
        bps: Whole bits per second.

    Returns:
        Decimal: The same rate in Mb/s, exactly; its text has no exponent.

    Raises:
        None
    """
    return Decimal(bps) / _BPS_PER_MBPS
