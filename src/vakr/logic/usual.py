"""Latency against usual: the usual figure, far from it, and shaky (Appendix E.60 #1 to #5).

**Usual** is the median of the last 14 days of 15-minute steps, so a line
that moves to a new level counts as usual after a week. With fewer than 3 days
of readings nothing is usual yet, and nothing is far.

**Far** is the owner's rule of 2026-12-24. A line that is usually under 3 ms is
far above 5 ms, and one that is usually at 5 ms or more is far above double. From
3 to under 5 ms the owner gave no rule: double there is a reading of the build,
to be confirmed. Half the usual delay or less, from 10 ms up, is far too: the
path changed. A smaller move counts only when an admin asked for it.

**Shaky** is jitter above double its usual, and at least 3 ms.

Both rest on the last three polls (``judged``), never on one alone.

**Wide** looks back: of the last 5 hours in 15-minute steps, three or more were
far from usual, or the jitter is shaky now (E.63 #28). A line can be back at its usual
delay and still have a wide spread.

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

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import timedelta
from enum import StrEnum

USUAL_WINDOW = timedelta(days=14)
"""How far back the usual figure looks (E.60 #1)."""
USUAL_HOURS = 72
"""Hours with a reading, 3 days of them, before a figure is known (E.60 #2). A device may be
polled once an hour, so the 15-minute steps with a reading can't be counted."""
JUDGED_POLLS = 3
JUDGED_INTERVALS = 2.5
"""Far and shaky rest on the last three polls, none of them more than this many intervals older
than the newest (E.60 #3)."""

SHORT_US = 3_000
SHORT_FAR_US = 5_000
"""A line that is usually under 3 ms is far above 5 ms (the owner, 2026-12-24)."""
FAR_TIMES = 2.0
"""A line from 5 ms up is far above double (the owner, 2026-12-24). From 3 to under 5 ms the same
is a reading of the build, which the owner has yet to confirm (E.60 #3)."""
FASTER_FROM_US = 10_000
"""From this usual delay up, half of it or less is far too (E.60 #3)."""
SHAKY_TIMES = 2.0
SHAKY_LEAST_US = 3_000
"""Jitter is shaky above double its usual and from 3 ms up (E.60 #5)."""


WIDE_STEPS = 3
"""Steps of 15 minutes that are far from usual, in the last 5 hours, from which a spread is wide
(E.63 #28)."""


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
        times: The delay of the last polls divided by the usual one; ``None`` when that is 0.
    """

    direction: Direction
    large: bool
    by_us: float
    times: float | None


def usual_of(steps: Mapping[int, float]) -> float | None:
    """Return the usual figure of a series of 15-minute steps.

    Args:
        steps: The steps that have a reading: the start in epoch seconds, and the value.

    Returns:
        float | None: Their median; ``None`` with readings in fewer than ``USUAL_HOURS`` hours.

    Raises:
        None
    """
    if len({at // 3600 for at in steps}) < USUAL_HOURS:
        return None
    ranked, middle = sorted(steps.values()), len(steps) // 2
    return ranked[middle] if len(ranked) % 2 else (ranked[middle - 1] + ranked[middle]) / 2


def judged(newest: Sequence[float], usual_us: float | None) -> float | None:
    """Return the figure of the last polls on which a verdict rests (E.60 #3, #5).

    It is far from usual only when two polls or more are: the median of three, and of two
    the one nearer to the usual figure.

    Args:
        newest: The values of the last polls that have one, the newest first.
        usual_us: The usual figure; ``None`` while it is not known.

    Returns:
        float | None: ``None`` with one poll or none, or without a usual figure.

    Raises:
        None
    """
    last = newest[:JUDGED_POLLS]
    if usual_us is None or len(last) < JUDGED_POLLS - 1:
        return None
    if len(last) < JUDGED_POLLS:
        return min(last, key=lambda value: abs(value - usual_us))
    return sorted(last)[JUDGED_POLLS // 2]


def move_of(now_us: float | None, usual_us: float | None, least_us: float | None) -> Move | None:
    """Judge a delay against its usual figure.

    Args:
        now_us: The delay of the last polls (``judged``); ``None`` without one.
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
        now_us: The jitter of the last polls (``judged``); ``None`` without one.
        usual_us: The usual jitter; ``None`` while it is not known.

    Returns:
        bool: True above double the usual jitter and from 3 ms up.

    Raises:
        None
    """
    if now_us is None or usual_us is None:
        return False
    return now_us >= SHAKY_LEAST_US and now_us > usual_us * SHAKY_TIMES


def far_steps(steps: Iterable[float], usual_us: float | None, least_us: float | None) -> int:
    """Count the steps of the recent path that are far from the usual delay (E.63 #28).

    Args:
        steps: The mean delay of each step that has a reading.
        usual_us: The usual delay; ``None`` while it is not known.
        least_us: The smallest move that counts beside the large ones (E.60 #4).

    Returns:
        int: Steps that ``move_of`` calls far.

    Raises:
        None
    """
    return sum(1 for step in steps if move_of(step, usual_us, least_us) is not None)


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
