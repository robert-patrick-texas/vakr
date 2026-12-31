"""Interface state timelines from samples and status records (12.5, E.19 gaps, E.78 #3).

Every interface sample carries ``ifAdminStatus`` and ``ifOperStatus`` as
read in that poll. ``segments`` merges consecutive samples with the same
pair into one segment that lasts until the next different sample. A step
longer than ``GAP_FACTOR`` (1.5) times the effective poll interval ends
the segment one interval after its last sample and opens a segment without
samples (``admin``/``oper`` ``None``, ``samples`` 0), so an outage is
never drawn as "up". A port that is not up gets no samples (SNMP-006). Its
status records say so (E.35): "down" holds from its record until the next one,
and no longer. Rollups keep no status, so the timeline covers only
native data, and at most the last 7 days of a request (E.28).

Dependencies:
    vakr.domain: Interface observations and windows.
    vakr.ports.telemetry: Raw reads, and the status records (``changes``).
    vakr.query.history_limits, latency_views, snapshot: Bounds, views, paging.

Safety:
    ``segments`` is pure; unknown status stays ``None``. Reads are bounded.

Example:
    >>> from datetime import UTC, datetime
    >>> w = TimeWindow(datetime(2026, 1, 1, tzinfo=UTC), datetime(2026, 1, 1, 1, tzinfo=UTC))
    >>> [(s.oper, s.samples) for s in segments([], w, 60)]
    [(None, 0)]
"""

from collections.abc import Sequence
from dataclasses import replace
from datetime import datetime, timedelta
from typing import NamedTuple, cast

from vakr.domain.catalog import Collector
from vakr.domain.enums import IfAdminStatus, IfOperStatus, ObservationType
from vakr.domain.ids import InterfaceId
from vakr.domain.observations import InterfaceObservation
from vakr.domain.series import TimeWindow
from vakr.domain.timestamps import from_epoch_us
from vakr.ports.telemetry import TelemetryBackend
from vakr.ports.telemetry.change_marks import StatusLog
from vakr.ports.telemetry.changes import ChangeBackend
from vakr.query.history_limits import GAP_FACTOR, TIMELINE_MAX_OBSERVATIONS
from vakr.query.interface_status import int_status
from vakr.query.latency_views import StateSegment, TimelineView
from vakr.query.snapshot import pages


def status_word(value: IfAdminStatus | IfOperStatus | None) -> str | None:
    """Return the IF-MIB status as a word, such as ``lower-layer-down``.

    Args:
        value: The status, if read.

    Returns:
        str | None: The word, or ``None`` when not read.

    Raises:
        None
    """
    return None if value is None else value.name.lower().replace("_", "-")


def _blank(start: datetime, end: datetime) -> list[StateSegment]:
    """Return a segment without samples, or nothing when it would be empty.

    Args:
        start: Start.
        end: End.

    Returns:
        list[StateSegment]: Zero or one segment.

    Raises:
        None
    """
    return [StateSegment(start, end, None, None, 0)] if end > start else []


class _Read(NamedTuple):
    """One reading of a port's state. Immutable.

    Attributes:
        at: When it was read (UTC).
        key: The words of admin and oper.
        samples: 1 for a sample, 0 for a status record.
        holds: It says that the port was not up, so it holds until the next reading.
    """

    at: datetime
    key: tuple[str | None, str | None]
    samples: int
    holds: bool


def _records(log: StatusLog | None, start: datetime) -> list[_Read]:
    """Turn the status records of a port into readings.

    A port that is not up gets no samples (SNMP-006), so its record holds until the next one. A
    record that says "up" holds no longer than a sample does.

    Args:
        log: The records, if there are any.
        start: Start of the window.

    Returns:
        list[_Read]: The records in time order. The one before the window stands at its start,
        and only where the port was not up.

    Raises:
        None
    """
    if log is None:
        return []
    before = [log.before] if log.before is not None and not log.before.up_up else []
    return [
        _Read(
            max(from_epoch_us(m.ts_us), start),
            (status_word(int_status(IfAdminStatus, m.admin_status)),
             status_word(int_status(IfOperStatus, m.oper_status))),
            0,
            not m.up_up,
        )
        for m in (*before, *log.marks)
    ]  # fmt: skip


def segments(
    samples: Sequence[InterfaceObservation], window: TimeWindow, interval_s: float,
    log: StatusLog | None = None,
) -> tuple[StateSegment, ...]:  # fmt: skip
    """Merge samples and status records into status segments covering the window.

    Args:
        samples: Interface samples in time order.
        window: The window.
        interval_s: Effective poll interval in seconds.
        log: The port's status records.

    Returns:
        tuple[StateSegment, ...]: Contiguous segments from window start to end.

    Raises:
        None
    """
    limit, step = timedelta(seconds=GAP_FACTOR * interval_s), timedelta(seconds=interval_s)
    taken = [_Read(o.timestamp, (status_word(o.admin_status), status_word(o.oper_status)), 1, False)
             for o in samples]  # fmt: skip
    # Stage 1 writes the record of a poll before Stage 2 takes the sample of the same poll.
    reads = sorted([*_records(log, window.start), *taken], key=lambda r: (r.at, r.samples))
    if not reads:
        return tuple(_blank(window.start, window.end))
    last, count = reads[0], 0
    out = _blank(window.start, last.at) if last.at - window.start > limit else []
    start = last.at if out else window.start
    for r in reads:
        if r.at - last.at > limit and not last.holds:
            out.append(StateSegment(start, last.at + step, *last.key, count))
            out += _blank(last.at + step, r.at)
            start, count = r.at, 0
        elif r.key != last.key:
            out.append(StateSegment(start, r.at, *last.key, count))
            start, count = r.at, 0
        last, count = r, count + r.samples
    lasts = last.holds or window.end - last.at <= limit
    end = window.end if lasts else min(last.at + step, window.end)
    out.append(StateSegment(start, end, *last.key, count))
    out += _blank(end, window.end)
    return tuple(s for s in out if s.end > s.start)


def read_timeline(
    backend: TelemetryBackend,
    base: TimelineView,
    collector: Collector,
    window: TimeWindow,
    interval_s: float,
) -> TimelineView:
    """Read one position's samples and status records, and fill a view.

    At most ``TIMELINE_MAX_OBSERVATIONS`` samples are read. The records of a port are few: one
    for each change.

    Args:
        backend: The telemetry view.
        base: The view to fill in (its ``interface_id`` names the interface).
        collector: The position.
        window: The window, at most 7 days.
        interval_s: The position's effective poll interval.

    Returns:
        TimelineView: The filled, available view.

    Raises:
        StorageError: If the store cannot be read.
    """
    found, more = pages(
        lambda p: backend.query.read_raw(
            ObservationType.INTERFACE, base.interface_id, window, p, collector_id=collector.id
        ),
        TIMELINE_MAX_OBSERVATIONS,
    )
    samples = [o for o in found if isinstance(o, InterfaceObservation)]
    port = InterfaceId(base.interface_id)
    log = cast(ChangeBackend, backend).changes.status_log(collector.id, [port], window).get(port)
    return replace(
        base,
        collector_id=collector.id,
        position=collector.position,
        segments=segments(samples, window, interval_s, log),
        truncated=more,
        available=True,
        reason=None,
    )
