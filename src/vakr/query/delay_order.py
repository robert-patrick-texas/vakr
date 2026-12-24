"""Which devices stand for a site, which get a shadow, and the order of a latency answer (E.60).

The orders put what a person looks for first. ``unusual`` goes by what is
wrong: no answer, then the largest loss, the largest move from usual, and the
largest jitter. ``delay`` goes from the highest delay to the lowest; a device
without a delay comes last, for it has no place in that order. With two
collectors the higher of the two counts: they are compared, never averaged.

Dependencies:
    vakr.logic.usual, natural: The size of a move, and names in natural order.
    vakr.query.listing: Our order of a site's devices.

Safety:
    Pure; each order ends with the name and the UUID, so it is total.

Example:
    >>> for_sites([], PerSite.ONE)
    []
"""

from collections.abc import Callable, Iterable, Sequence
from typing import Any
from uuid import UUID

from vakr.logic.natural import natural_key
from vakr.logic.usual import SHORT_US
from vakr.query.delay_rows import DOWN_ROW
from vakr.query.delay_views import DelayPosition, DelayRow, DelaySort, PerSite

type Key = tuple[Any, ...]
type Mark = tuple[UUID, UUID]
"""A device at one collector: one mark on a plot."""


def _name(row: DelayRow) -> Key:
    """Return the key by name.

    Args:
        row: The row.

    Returns:
        Key: Name, then UUID.

    Raises:
        None
    """
    return natural_key(row.name), str(row.device_id)


def our_key(row: DelayRow) -> Key:
    """Return the key of our order of a site's devices (E.60 #22).

    Args:
        row: The row.

    Returns:
        Key: Key devices first, then the number, then the name.

    Raises:
        None
    """
    return not row.key_device, row.place is None, row.place or 0, *_name(row)


def highest(row: DelayRow) -> float | None:
    """Return the highest delay that a collector has now.

    Args:
        row: The row.

    Returns:
        float | None: ``None`` when no collector has one.

    Raises:
        None
    """
    return max((p.delay_ms for p in row.positions if p.delay_ms is not None), default=None)


def move_weight(p: DelayPosition) -> tuple[bool, float]:
    """Return how much a position's move matters beside others.

    Args:
        p: One collector's view.

    Returns:
        tuple[bool, float]: Larger is more; ``(False, 0.0)`` for no move.

    Raises:
        None
    """
    if p.far is None or p.usual_delay_ms is None:
        return False, 0.0
    return p.far.large, p.far.by_ms / max(p.usual_delay_ms, SHORT_US / 1000)


def _unusual(row: DelayRow) -> Key:
    """Return the key by what is wrong, the worst first.

    Args:
        row: The row.

    Returns:
        Key: Smaller sorts first.

    Raises:
        None
    """
    seen = row.positions
    down = any(p.status.row == DOWN_ROW for p in seen)
    loss = max((p.loss_percent or 0.0 for p in seen if p.stands_out), default=0.0)
    large, share = max((move_weight(p) for p in seen), default=(False, 0.0))
    shaky = max((p.judged_jitter_ms or 0.0 for p in seen if p.shaky), default=0.0)
    return not down, -loss, not large, -share, -shaky, *_name(row)


def _by_delay(row: DelayRow) -> Key:
    """Return the key by delay, the highest first; a device without one is last.

    Args:
        row: The row.

    Returns:
        Key: Smaller sorts first.

    Raises:
        None
    """
    top = highest(row)
    return top is None, -(top or 0.0), *_name(row)


SORTS: dict[DelaySort, Callable[[DelayRow], Key]] = {
    DelaySort.UNUSUAL: _unusual,
    DelaySort.DELAY: _by_delay,
    DelaySort.NAME: _name,
}


def measured(row: DelayRow) -> int:
    """Say how little a device's pings tell now: the least comes first.

    Args:
        row: The row.

    Returns:
        int: 0 with a delay, 1 with a loss alone, as for a device that is down, and 2 when
        no collector has a fresh ping, as for a disabled device.

    Raises:
        None
    """
    if highest(row) is not None:
        return 0
    return 1 if any(p.loss_percent is not None for p in row.positions) else 2


def stand_for(rows: list[DelayRow], per_site: PerSite) -> list[DelayRow]:
    """Choose the devices that stand for one site.

    Args:
        rows: The site's devices, at least one.
        per_site: One, the best and the worst two, or all.

    Returns:
        list[DelayRow]: The devices.

    Raises:
        None
    """
    if per_site is PerSite.ONE:
        return [min(rows, key=lambda r: (measured(r), *our_key(r)))]
    if per_site is PerSite.ALL or len(rows) <= 4:
        return rows
    # Best first; a device without a delay is among the worst, so an outage stays in sight.
    ranked = sorted(rows, key=lambda r: (highest(r) is None, highest(r) or 0.0, *_name(r)))
    return [*ranked[:2], *ranked[-2:]]


def for_sites(rows: Sequence[DelayRow], per_site: PerSite) -> list[DelayRow]:
    """Keep the devices that stand for their sites (E.60 #8).

    Args:
        rows: Every device; those without a site count as one site.
        per_site: How many devices of each site.

    Returns:
        list[DelayRow]: The devices kept.

    Raises:
        None
    """
    sites: dict[UUID | None, list[DelayRow]] = {}
    for row in rows:
        sites.setdefault(row.site_id, []).append(row)
    return [row for group in sites.values() for row in stand_for(group, per_site)]


def shadowed(rows: Iterable[DelayRow], most: int | None) -> set[Mark]:
    """Choose the marks that get a shadow: the largest moves of each collector (E.60 #6).

    Args:
        rows: Every row that the answer may show.
        most: The most marks for each collector; ``None`` for all of them.

    Returns:
        set[Mark]: ``(collector, device)`` pairs.

    Raises:
        None
    """
    moved: dict[UUID, list[tuple[tuple[bool, float], str, UUID]]] = {}
    for row in rows:
        for p in row.positions:
            if p.far is not None:
                mark = (move_weight(p), str(row.device_id), row.device_id)
                moved.setdefault(p.collector_id, []).append(mark)
    return {(collector, device) for collector, marks in moved.items()
            for _, _, device in sorted(marks, reverse=True)[:most]}  # fmt: skip
