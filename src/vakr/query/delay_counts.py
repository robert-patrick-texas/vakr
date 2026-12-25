"""How many devices of a latency answer stand out, and how many are known to be well (E.60, E.63).

A plot says in words what it leaves out. So each count claims no more than was read: a
device without a usual figure is not "within its usual" (E.63 #16).

Dependencies:
    vakr.query.delay_rows, delay_views: The rows, and the shapes.

Safety:
    Pure. One device may be in several counts.

Example:
    >>> counts([]).as_usual
    0
"""

from collections.abc import Callable, Sequence
from dataclasses import replace

from vakr.domain.ids import CollectorId
from vakr.query.delay_rows import DOWN_ROW, QUIET_ROWS
from vakr.query.delay_views import DelayCounts, DelayPosition, DelayRow


def _any(rows: Sequence[DelayRow], test: Callable[[DelayPosition], bool]) -> int:
    """Count the devices of which one collector's view passes a test.

    Args:
        rows: The devices.
        test: The test.

    Returns:
        int: The devices.

    Raises:
        None
    """
    return sum(1 for r in rows if any(test(p) for p in r.positions))


def _lossy(p: DelayPosition) -> bool:
    """Tell whether a device answered and lost a probe.

    Args:
        p: One collector's view.

    Returns:
        bool: True for a loss that stands out; a device without any answer is counted apart.

    Raises:
        None
    """
    return p.stands_out and bool(p.loss_percent) and p.status.row != DOWN_ROW


def _as_usual(row: DelayRow) -> bool:
    """Tell whether a device is known to be within its usual (E.63 #16).

    Args:
        row: The device.

    Returns:
        bool: False where a collector has a fresh ping result and nothing to compare it with, and
        for a device that a person took out of service.

    Raises:
        None
    """
    if any(p.stands_out for p in row.positions):
        return False
    seen = [p for p in row.positions if p.loss_percent is not None]
    return bool(seen) and all(
        p.judged_delay_ms is not None and p.status.row not in QUIET_ROWS for p in seen
    )


def seen_alone(rows: Sequence[DelayRow], collector: CollectorId) -> list[DelayRow]:
    """Return what one collector sees of some devices.

    Args:
        rows: The devices.
        collector: The collector.

    Returns:
        list[DelayRow]: The devices, each with that collector's view or none.

    Raises:
        None
    """
    return [replace(r, positions=tuple(p for p in r.positions if p.collector_id == collector))
            for r in rows]  # fmt: skip


def counts(rows: Sequence[DelayRow]) -> DelayCounts:
    """Count what the devices show.

    Args:
        rows: Every device that the filters took.

    Returns:
        DelayCounts: The counts.

    Raises:
        None
    """
    return DelayCounts(
        devices=len(rows),
        stands_out=_any(rows, lambda p: p.stands_out),
        no_answer=_any(rows, lambda p: p.status.row == DOWN_ROW),
        loss=_any(rows, _lossy),
        far=_any(rows, lambda p: p.far is not None),
        shaky=_any(rows, lambda p: p.shaky),
        no_reading=len(rows) - _any(rows, lambda p: p.loss_percent is not None),
        usual_unknown=len(rows) - _any(rows, lambda p: p.usual_delay_ms is not None),
        as_usual=sum(1 for r in rows if _as_usual(r)),
        quiet=_any(rows, lambda p: p.loss_percent is not None and p.status.row in QUIET_ROWS),
    )
