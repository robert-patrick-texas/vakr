"""Latency against usual: the usual figure, far from it, and shaky (Appendix E.60 #1 to #5).

**Usual** is the median of the last 14 days of 15-minute steps, so a line
that moves to a new level counts as usual after a week. With fewer than 3 days
of steps nothing is usual yet, and nothing is far.

**Far** is the owner's rule of 2026-12-24. A line that is usually under 3 ms is
far above 5 ms. Any other is far above double. Half the usual delay or less, from
10 ms up, is far too: the path changed. A smaller move counts only when an
admin asked for it.

**Shaky** is jitter above double its usual, and at least 3 ms.

Dependencies:
    None beyond the standard library.

Safety:
    Pure. A missing figure gives no verdict; it is never taken as zero.

Example:
    >>> move_of(38_000, 33_000, None) is None
    True
    >>> move_of(5_200, 1_400, None).direction.value
    'slower'
    >>> move_of(38_000, 33_000, 5_000).large
    False
"""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import timedelta
from enum import StrEnum

USUAL_WINDOW = timedelta(days=14)
"""How far back the usual figure looks (E.60 #1)."""
USUAL_STEPS = 288
"""15-minute steps with a reading, 3 days of them, before a figure is known (E.60 #2)."""

SHORT_US = 3_000
SHORT_FAR_US = 5_000
"""A line that is usually under 3 ms is far above 5 ms (the owner, 2026-12-24)."""
FAR_TIMES = 2.0
"""Any other line is far above double (the owner, 2026-12-24)."""
FASTER_FROM_US = 10_000
"""From this usual delay up, half of it or less is far too (E.60 #3)."""
SHAKY_TIMES = 2.0
SHAKY_LEAST_US = 3_000
"""Jitter is shaky above double its usual and from 3 ms up (E.60 #5)."""


class Direction(StrEnum):
    """Which way a delay moved."""

    SLOWER = "slower"
    FASTER = "faster"


@dataclass(frozen=True, slots=True)
class Move:
    """A delay that is far from its usual figure.

    Attributes:
        direction: Slower or faster.
        large: By the rule that always counts; ``False``: only by the admin's setting.
        by_us: The size of the move, in microseconds.
        times: The delay now divided by the usual one; ``None`` for a usual delay of 0.
    """

    direction: Direction
    large: bool
    by_us: float
    times: float | None


def usual_of(values: Sequence[float]) -> float | None:
    """Return the usual figure of a series of 15-minute steps.

    Args:
        values: The steps that have a reading, in any order.

    Returns:
        float | None: Their median; ``None`` with fewer than ``USUAL_STEPS``.

    Raises:
        None
    """
    if len(values) < USUAL_STEPS:
        return None
    ranked, middle = sorted(values), len(values) // 2
    return ranked[middle] if len(ranked) % 2 else (ranked[middle - 1] + ranked[middle]) / 2


def move_of(now_us: float | None, usual_us: float | None, least_us: float | None) -> Move | None:
    """Judge a delay against its usual figure.

    Args:
        now_us: The delay now; ``None`` without a reading.
        usual_us: The usual delay; ``None`` while it is not known.
        least_us: The smallest move that counts beside the large ones (E.60 #4); ``None``
            when only large ones do.

    Returns:
        Move | None: ``None`` when the delay is within its usual, or nothing can be said.

    Raises:
        None
    """
    if now_us is None or usual_us is None:
        return None
    by = now_us - usual_us
    above = SHORT_FAR_US if usual_us < SHORT_US else usual_us * FAR_TIMES
    faster = usual_us >= FASTER_FROM_US and now_us <= usual_us / FAR_TIMES
    large = now_us > above or faster
    if not large and (least_us is None or abs(by) < least_us):
        return None
    way = Direction.SLOWER if by > 0 else Direction.FASTER
    return Move(way, large, abs(by), now_us / usual_us if usual_us > 0 else None)


def is_shaky(now_us: float | None, usual_us: float | None) -> bool:
    """Judge jitter against its usual figure.

    Args:
        now_us: The jitter now; ``None`` without a reading.
        usual_us: The usual jitter; ``None`` while it is not known.

    Returns:
        bool: True above double the usual jitter and from 3 ms up.

    Raises:
        None
    """
    if now_us is None or usual_us is None:
        return False
    return now_us >= SHAKY_LEAST_US and now_us > usual_us * SHAKY_TIMES


def move_size(move: Move, usual_us: float) -> tuple[bool, float]:
    """Return how much a move matters beside others: the shadows go to the largest.

    A short line would win each comparison by its share alone, so a usual delay
    under 3 ms counts as 3 ms.

    Args:
        move: The move.
        usual_us: The usual delay that it left.

    Returns:
        tuple[bool, float]: Larger sorts later: a large move first, then its share.

    Raises:
        None
    """
    return move.large, move.by_us / max(usual_us, SHORT_US)
