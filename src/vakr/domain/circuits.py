"""A circuit's rates in Mb/s and in bit/s, and their bounds (META-007, Appendix E.41).

A carrier sells a circuit in Mb/s, so a person types Mb/s, with at most two
decimals. vakr stores whole bits per second, so sums stay exact (E.41). The
conversion uses integers and decimals only: 0.07 Mb/s is 70,000 bit/s, not
the 70,000.00000000001 of binary arithmetic. A rate with more decimals is
refused, never rounded.

Dependencies:
    decimal, re: Exact decimal numbers, and the text of one.
    vakr.domain.checks, errors: The integer check and ``ValidationError``.

Safety:
    Pure. Messages name the field, never the value.

Example:
    >>> mbps_to_bps(1.54, "down_mbps"), str(bps_to_mbps(1_540_000))
    (1540000, '1.54')
"""

import re
from decimal import Decimal

from vakr.domain.checks import require_int
from vakr.domain.errors import ValidationError

MIN_MBPS = Decimal("0.01")
MAX_MBPS = Decimal(10_000_000)
_BPS_PER_MBPS = 1_000_000
_STEP_BPS = 10_000  # 0.01 Mb/s: the smallest rate, and the step between two

MAX_ENTERPRISE_CIRCUIT_ID = 100
"""Longest circuit ID of the enterprise's own, in characters; hirdir's bound (E.41)."""

MAX_CIRCUIT_TYPE = 50
"""Longest type of a circuit, in characters: hirdir's list can be edited (E.43 #27)."""

RATE_FIELDS = {"port_mbps": "port_bps", "down_mbps": "down_bps", "up_mbps": "up_bps"}
"""Each rate as files, the API and commands name it, and the stored field that holds it."""

_MBPS_TEXT = re.compile(r"[0-9]{1,18}(\.[0-9]{1,18})?", re.ASCII)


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
    if not number:
        raise ValidationError(f"{field} must be a number of Mb/s", field=field)
    exact = Decimal(str(mbps)) if isinstance(mbps, float) else Decimal(mbps)
    if not exact.is_finite():
        raise ValidationError(f"{field} must be a number of Mb/s", field=field)
    if not MIN_MBPS <= exact <= MAX_MBPS:
        raise ValidationError(f"{field} must be from 0.01 to 10,000,000 Mb/s", field=field)
    # Integers, because decimal arithmetic rounds a long fraction to 28 digits.
    top, bottom = exact.as_integer_ratio()
    if top * 100 % bottom:
        raise ValidationError(f"{field} takes at most two decimals", field=field)
    return top * _BPS_PER_MBPS // bottom


def mbps_from_text(text: str) -> Decimal | None:
    """Read Mb/s from a CSV cell or a command option.

    Args:
        text: Such as ``"100"`` or ``"1.54"``.

    Returns:
        Decimal | None: The number, with every digit kept; ``None`` when the
        text is not plain digits with an optional decimal point.

    Raises:
        None
    """
    return Decimal(text) if _MBPS_TEXT.fullmatch(text) else None


def bps_to_mbps(bps: int | None) -> Decimal | None:
    """Convert a stored rate into the Mb/s a person reads.

    Args:
        bps: Whole bits per second, or ``None`` when the rate is blank.

    Returns:
        Decimal | None: The same rate in Mb/s, exactly; its text has no
        exponent. A blank rate stays blank.

    Raises:
        None
    """
    return None if bps is None else Decimal(bps) / _BPS_PER_MBPS


def mbps_number(bps: int | None) -> float | None:
    """Convert a stored rate into the number JSON shows, such as ``1.54``.

    Args:
        bps: Whole bits per second, or ``None`` when the rate is blank.

    Returns:
        float | None: The float that prints the rate's own digits.

    Raises:
        None
    """
    mbps = bps_to_mbps(bps)
    return None if mbps is None else float(mbps)


def lone_rate(
    port_bps: int | None, down_bps: int | None, up_bps: int | None
) -> tuple[str, str] | None:
    """Find one rate with no port speed, which leaves the blank direction nothing (E.41 #12).

    Args:
        port_bps: The circuit's port speed.
        down_bps: The download rate.
        up_bps: The upload rate.

    Returns:
        tuple[str, str] | None: The key of the rate given alone and the message, or
        ``None`` when the rates are fine.

    Raises:
        None
    """
    if port_bps is not None or (down_bps is None) == (up_bps is None):
        return None
    alone, other = ("down_mbps", "up_mbps") if up_bps is None else ("up_mbps", "down_mbps")
    return alone, f"needs port_mbps or {other}: a blank rate takes the port speed"


def require_rate(bps: object, field: str) -> None:
    """Require a stored rate that a person could have typed; ``None`` is blank.

    Args:
        bps: Candidate rate in bits per second.
        field: Field name for the error message.

    Returns:
        None

    Raises:
        ValidationError: If it is not an integer, is outside 0.01 to
            10,000,000 Mb/s, or is not a whole number of 0.01 Mb/s.
    """
    highest = int(MAX_MBPS) * _BPS_PER_MBPS
    require_int(bps, field, minimum=_STEP_BPS, maximum=highest, optional=True)
    if isinstance(bps, int) and bps % _STEP_BPS:
        raise ValidationError(f"{field} must be a whole number of 0.01 Mb/s", field=field)
