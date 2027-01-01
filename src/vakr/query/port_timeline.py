"""The state of one port over a window, as one strip (12.5, E.87 #5).

It comes from the collector that reads the device. Over the time of a change it comes from
both, each in its part of the window.

Dependencies:
    vakr.query.timeline, graph_parts: The segments of one collector, and who read when.

Safety:
    Read-only and bounded (at most 7 days). Trouble with the store is told, never raised.

Example:
    >>> TIMELINE_NOTE.partition(" ")[0]
    'Status'
"""

from collections.abc import Callable, Sequence
from dataclasses import replace
from datetime import datetime

from vakr.domain.catalog import Collector
from vakr.domain.errors import StorageError
from vakr.domain.ids import CollectorId
from vakr.domain.series import TimeWindow
from vakr.ports.telemetry import TelemetryBackend
from vakr.query.graph_parts import read_parts, why_none
from vakr.query.history_context import Subject, interval_of, pick_collector
from vakr.query.history_views import WindowView
from vakr.query.latency_views import TimelineView
from vakr.query.settings import QuerySettings
from vakr.query.timeline import joined, read_timeline

TIMELINE_NOTE = "Status comes from native samples and status records; rollups keep neither."


def port_timeline(
    opened: Callable[[], TelemetryBackend], subject: Subject, asked: CollectorId | None,
    shown: WindowView, settings: QuerySettings, now: datetime,
) -> TimelineView:  # fmt: skip
    """Return the ``admin/oper`` states of a port.

    Args:
        opened: Opens the telemetry view.
        subject: The port with its device (``interface`` is set).
        asked: The collector that a person asked for, if any.
        shown: The window, at most 7 days, with its zone.
        settings: Defaults.
        now: Reference time (UTC).

    Returns:
        TimelineView: The states, or why there are none.

    Raises:
        None
    """
    assert subject.interface is not None  # noqa: S101 - the caller looked
    base = TimelineView(subject.interface.id, subject.name, shown, None, "", (), False, False,
                        "no collector", now, (TIMELINE_NOTE,))  # fmt: skip
    usual = pick_collector(subject.collectors, asked, settings.local_collector)
    if usual is None:
        return base
    try:
        backend = opened()

        def read(collector: Collector, part: TimeWindow) -> TimelineView:
            """Read what one collector saw in a part of the window.

            Args:
                collector: The collector.
                part: The part.

            Returns:
                TimelineView: The view of that part.

            Raises:
                StorageError: If the store cannot be read.
            """
            interval = interval_of(backend, subject.device, collector, settings, now)
            return read_timeline(backend, base, subject, collector, part, interval)

        parts = read_parts(subject, asked, usual.name, TimeWindow(shown.start, shown.end), read,
                           lambda t: any(s.samples for s in t.segments))  # fmt: skip
    except StorageError as exc:
        return replace(base, collector_id=usual.id, position=usual.position,
                       reason=f"telemetry unavailable: {exc}")  # fmt: skip
    return joined_timeline(parts) if parts else replace(base, reason=why_none(subject, asked))


def joined_timeline(parts: Sequence[TimelineView]) -> TimelineView:
    """Put the states that two collectors saw one after the other in one strip (E.87 #5).

    The state is that of the port, so the strip goes on over the change, and a note names both.

    Args:
        parts: What each one saw in its part of the window, the newest first; at least one.

    Returns:
        TimelineView: The newest one's view, with the segments of all.

    Raises:
        None
    """
    newest = parts[0]
    if len(parts) == 1:
        return newest
    names = ", then ".join(p.position for p in reversed(parts))
    return replace(
        newest,
        segments=joined([p.segments for p in reversed(parts)]),
        truncated=any(p.truncated for p in parts),
        notes=(*newest.notes, f"The collector was changed in this time: {names}."),
    )
