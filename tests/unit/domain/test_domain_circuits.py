"""Tests for a circuit's rates in Mb/s and in bit/s (META-007, E.41).

A person types Mb/s with at most two decimals; storage keeps whole bits per
second. The conversion must be exact both ways, and refuse what it would
have to round.

Dependencies:
    pytest, hypothesis: Tables and the round trip.
    vakr.domain.circuits: Under test.

Example:
    $ uv run pytest tests/unit/domain/test_domain_circuits.py
"""

from decimal import Decimal

import pytest
from hypothesis import given
from hypothesis import strategies as st

from vakr.domain.circuits import bps_to_mbps, mbps_to_bps
from vakr.domain.errors import ValidationError


@pytest.mark.parametrize(
    ("mbps", "bps"),
    [
        pytest.param(100, 100_000_000, id="E.41 whole Mb/s"),
        pytest.param(1.54, 1_540_000, id="E.41 a float is read as it was typed"),
        pytest.param(0.07, 70_000, id="E.41 a float that binary arithmetic gets wrong"),
        pytest.param(4.35, 4_350_000, id="E.41 another one"),
        pytest.param(Decimal("1.50"), 1_500_000, id="E.41 a trailing zero"),
        pytest.param(
            Decimal("1.5400"), 1_540_000, id="E.41 zeros after two decimals change nothing"
        ),
        pytest.param(0.01, 10_000, id="E.41 lowest"),
        pytest.param(10_000_000, 10**13, id="E.41 highest"),
    ],
)
def test_e41_mbps_to_whole_bps_is_exact(mbps: Decimal | float, bps: int) -> None:
    """E.41: Mb/s become whole bit/s with no rounding.

    Args:
        mbps: The rate as a person typed it.
        bps: The stored rate.

    Returns:
        None

    Raises:
        None
    """
    assert mbps_to_bps(mbps, "down_mbps") == bps


@pytest.mark.parametrize(
    ("mbps", "reason"),
    [
        pytest.param(1.544, "at most two decimals", id="E.41 a T1 is not rounded"),
        pytest.param(
            Decimal("1.5" + "0" * 40 + "1"), "at most two decimals", id="E.41 far decimals"
        ),
        pytest.param(0, "from 0.01 to 10,000,000", id="E.41 zero"),
        pytest.param(-5, "from 0.01 to 10,000,000", id="E.41 negative"),
        pytest.param(0.009, "from 0.01 to 10,000,000", id="E.41 too small"),
        pytest.param(Decimal("10000000.01"), "from 0.01 to 10,000,000", id="E.41 too large"),
        pytest.param(Decimal("1E+999999"), "from 0.01 to 10,000,000", id="SEC-019 huge exponent"),
        pytest.param(float("nan"), "must be a number", id="E.41 NaN"),
        pytest.param(Decimal("sNaN"), "must be a number", id="E.41 signalling NaN"),
        pytest.param(float("inf"), "must be a number", id="E.41 infinity"),
        pytest.param(True, "must be a number", id="E.41 a flag is not a rate"),
        pytest.param("100", "must be a number", id="E.41 text is not a rate"),
    ],
)
def test_e41_mbps_out_of_bounds_or_too_precise_is_refused(mbps: object, reason: str) -> None:
    """E.41: outside 0.01 to 10,000,000 Mb/s, or more than two decimals, is refused.

    Args:
        mbps: A value that is not a rate.
        reason: Part of the message.

    Returns:
        None

    Raises:
        None
    """
    with pytest.raises(ValidationError, match=reason) as caught:
        mbps_to_bps(mbps, "up_mbps")  # ty: ignore[invalid-argument-type]
    assert caught.value.field == "up_mbps"


@given(st.integers(min_value=1, max_value=10**9))
def test_e41_every_storable_rate_survives_the_round_trip(hundredths: int) -> None:
    """E.41: each rate of 0.01 to 10,000,000 Mb/s reads back as the same bit/s, even as a float.

    Args:
        hundredths: The rate in 0.01 Mb/s.

    Returns:
        None

    Raises:
        None
    """
    mbps = bps_to_mbps(hundredths * 10_000)
    assert mbps is not None
    assert mbps_to_bps(mbps, "port_mbps") == hundredths * 10_000
    assert mbps_to_bps(float(mbps), "port_mbps") == hundredths * 10_000


@pytest.mark.parametrize(
    ("bps", "text"),
    [(100_000_000, "100"), (1_540_000, "1.54"), (1_500_000, "1.5"), (10_000, "0.01"),
     (10**13, "10000000")],
)  # fmt: skip
def test_e41_bps_to_mbps_reads_plainly(bps: int, text: str) -> None:
    """E.41: a stored rate is written as a person would type it, never as ``1E+2``.

    Args:
        bps: The stored rate.
        text: The expected text.

    Returns:
        None

    Raises:
        None
    """
    assert str(bps_to_mbps(bps)) == text
