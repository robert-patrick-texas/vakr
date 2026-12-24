"""The octets of several interfaces, each collector apart (E.60 #13, #14, MPOS-008).

Dependencies:
    vakr.ports.telemetry.volumes: The store's counts.
    vakr.query.history_context: Which collectors to show, as for a traffic graph.

Safety:
    A direction of which nothing was measured has no octets, never 0 (invariant 1).

Example:
    >>> VOLUME_NOTE.partition(" ")[0]
    'Octets'
"""

from collections import defaultdict
from collections.abc import Mapping

from vakr.domain.catalog import Collector
from vakr.domain.ids import CollectorId, InterfaceId
from vakr.domain.series import TimeWindow
from vakr.ports.telemetry.volumes import SideCount, VolumeCount, VolumeQuery
from vakr.query.history_context import Subject, choose_collectors
from vakr.query.volume_views import VolumePosition, VolumeSide, VolumeView

VOLUME_NOTE = (
    "Octets are counted between two samples of one collector. The time that no such pair covers "
    "is not measured, and nothing is added for it."
)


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
    """Count the octets of several interfaces at every collector shown.

    Args:
        port: The store's counts.
        subjects: The interfaces that exist, in the order asked.
        window: The window.
        only: Only this collector, if given.
        local: This node's collector name; it is shown alone by default, as for a graph.

    Returns:
        tuple[VolumeView, ...]: One entry for each interface.

    Raises:
        StorageError: If the store cannot be read.
    """
    shown = {i: choose_collectors(s.collectors, only, local, every=False)
             for i, s in subjects.items()}  # fmt: skip
    asked: dict[CollectorId, list[InterfaceId]] = defaultdict(list)
    for i, collectors in shown.items():
        for c in collectors:
            asked[c.id].append(i)
    counted = {c: port.volumes(c, ids, window) for c, ids in asked.items()}
    cut = port.exact_from()
    exact = window.start if cut is None or cut <= window.start else cut
    known = exact if exact < window.end else None

    def position(c: Collector, count: VolumeCount) -> VolumePosition:
        """Return what one collector counted.

        Args:
            c: The collector.
            count: Its counts.

        Returns:
            VolumePosition: The entry.

        Raises:
            None
        """
        return VolumePosition(c.id, c.position, side(count.inbound, window),
                              side(count.outbound, window), known)  # fmt: skip

    return tuple(VolumeView(i, subjects[i].name,
                            tuple(position(c, counted[c.id][i]) for c in collectors))
                 for i, collectors in shown.items())  # fmt: skip
