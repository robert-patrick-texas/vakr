"""The octets of several interfaces, each collector apart (E.60 #13, #14, MPOS-008).

Dependencies:
    vakr.ports.telemetry.volumes: The store's counts.
    vakr.query.graph_parts: Which collector counts, and when.

Safety:
    A direction of which nothing was measured has no octets, never 0 (invariant 1).

Example:
    >>> VOLUME_NOTE.partition(" ")[0]
    'Octets'
"""

from collections import defaultdict
from collections.abc import Callable, Mapping
from datetime import datetime

from vakr.domain.catalog import Collector
from vakr.domain.ids import CollectorId, InterfaceId
from vakr.domain.series import TimeWindow
from vakr.ports.telemetry.volumes import SideCount, VolumeCount, VolumeQuery
from vakr.query.graph_parts import read_parts
from vakr.query.history_context import Subject
from vakr.query.volume_views import VolumePosition, VolumeSide, VolumeView

VOLUME_NOTE = (
    "Octets are counted between two samples of one collector. The time that no such pair covers "
    "is not measured, and nothing is added for it."
)


type _Part = tuple[Collector, TimeWindow, VolumeCount | None]


def side(count: SideCount, window: TimeWindow) -> VolumeSide:
    """Return one direction as shown.

    Args:
        count: The octets and the time they cover.
        window: The window.

    Returns:
        VolumeSide: The octets, and the minutes measured and not measured.

    Raises:
        None
    """
    whole = window.duration.total_seconds()
    # The first sample may reach back before the window by a part of one interval.
    measured = min(count.seconds, whole)
    return VolumeSide(count.octets if count.measured_us else None, round(measured / 60, 2),
                      round((whole - measured) / 60, 2))  # fmt: skip


def volume_views(
    port: VolumeQuery, subjects: Mapping[InterfaceId, Subject], window: TimeWindow,
    only: CollectorId | None, local: str,
) -> tuple[VolumeView, ...]:  # fmt: skip
    """Count the octets of several interfaces, each from the collector that reads it.

    Over the time of a change each of the two counts its own part of the window, so that no
    counter counts twice (E.87 #5). The store is asked once for all interfaces of one collector.

    Args:
        port: The store's counts.
        subjects: The interfaces that exist, in the order asked.
        window: The window.
        only: Only this collector, if given.
        local: This node's collector name; unknown, every collector is shown.

    Returns:
        tuple[VolumeView, ...]: One entry for each interface.

    Raises:
        StorageError: If the store cannot be read.
    """
    plans = {i: read_parts(s, only, local, window, _reader(port, i, s, window, only), _counted)
             for i, s in subjects.items()}  # fmt: skip
    asked: dict[CollectorId, list[InterfaceId]] = defaultdict(list)
    for i, plan in plans.items():
        for c, _, count in plan:
            if count is None:
                asked[c.id].append(i)
    counted = {c: port.volumes(c, ids, window) for c, ids in asked.items()}
    cut = port.exact_from()
    return tuple(VolumeView(i, subjects[i].name,
                            tuple(_position(c, count or counted[c.id][i], part, cut)
                                  for c, part, count in plan))
                 for i, plan in plans.items())  # fmt: skip


def _reader(
    port: VolumeQuery, i: InterfaceId, s: Subject, window: TimeWindow, only: CollectorId | None
) -> Callable[[Collector, TimeWindow], _Part]:
    """Return what reads one interface: at once where a choice may fall into the window, else later.

    Args:
        port: The store's counts.
        i: The interface.
        s: Its inventory.
        window: The window.
        only: Only this collector, if given.

    Returns:
        Callable[[Collector, TimeWindow], _Part]: Gives the collector, its part, and its counts;
        ``None`` for counts that the one read of all interfaces will give.

    Raises:
        None
    """
    later = only is not None or all(c.since <= window.start for c in s.device.collector_choices)
    return lambda c, part: (c, part, None if later else port.volumes(c.id, [i], part)[i])


def _counted(part: _Part) -> bool:
    """Tell whether a collector counted something in its part of the window.

    Args:
        part: The collector, its part, and its counts, if they are known already.

    Returns:
        bool: True unless it is known that it measured nothing.

    Raises:
        None
    """
    count = part[2]
    return count is None or bool(count.inbound.measured_us or count.outbound.measured_us)


def _position(
    c: Collector, count: VolumeCount, part: TimeWindow, cut: datetime | None
) -> VolumePosition:
    """Return what one collector counted.

    Args:
        c: The collector.
        count: Its counts.
        part: The time in which it counted.
        cut: Where the single samples begin, if older ones are gone.

    Returns:
        VolumePosition: The entry.

    Raises:
        None
    """
    exact = part.start if cut is None or cut <= part.start else cut
    return VolumePosition(c.id, c.position, side(count.inbound, part), side(count.outbound, part),
                          exact if exact < part.end else None, part.start, part.end)  # fmt: skip
