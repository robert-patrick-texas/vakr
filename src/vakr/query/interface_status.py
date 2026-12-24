"""What Stage 1 and the last samples say of a page of ports (E.6, E.35, E.56, invariant 1).

An interface that is not up/up gets no traffic samples (E.27 #7), so its
newest sample says "up" long after the link went down. For a whole page at
once, ``read_marks`` reads each port's newest status record and when their
devices last answered SNMP, and ``read_traffic`` the last traffic of the ports
that are not up.
``shown_down`` picks the record that the interface table shows in place of the
sample: an ``inactive`` interface's, newer than the sample and not up/up.
Nothing else is called "not up/up": ``stale`` and ``retired`` come from discovery
and the administrator, not from Stage 1.

Dependencies:
    vakr.ports.telemetry.changes: ``link_marks`` and ``last_traffic``, for a page.
    vakr.domain: Lifecycle, IF-MIB statuses, windows.

Safety:
    Read-only: two bounded reads per view, inside the native retention window.

Example:
    >>> from vakr.domain.enums import IfOperStatus
    >>> int_status(IfOperStatus, 2).name, int_status(IfOperStatus, 99)
    ('DOWN', None)
"""

from collections.abc import Callable, Mapping, Sequence
from datetime import datetime, timedelta
from enum import IntEnum
from typing import cast

from vakr.domain.enums import InterfaceLifecycle
from vakr.domain.errors import StorageError
from vakr.domain.ids import CollectorId, InterfaceId
from vakr.domain.interfaces import Interface
from vakr.domain.series import TimeWindow
from vakr.domain.state import CurrentInterfaceState
from vakr.domain.timestamps import from_epoch_us, to_epoch_us
from vakr.ports.telemetry import TelemetryBackend
from vakr.ports.telemetry.acceptance import StatusMark
from vakr.ports.telemetry.change_marks import LinkMarks
from vakr.ports.telemetry.changes import ChangeBackend

LOOKBACK = timedelta(days=30)
"""Samples and status records are native data, kept 30 days (E.10)."""

NOTHING = LinkMarks({}, {}, {})
"""The marks of a page when the store holds none, or cannot be read."""


def int_status[E: IntEnum](kind: type[E], value: int | None) -> E | None:
    """Return an IF-MIB integer as its enum member, ``None`` when unknown.

    Args:
        kind: ``IfAdminStatus`` or ``IfOperStatus``.
        value: The stored integer.

    Returns:
        E | None: The member, or ``None`` for a missing or unknown value.

    Raises:
        None
    """
    try:
        return None if value is None else kind(value)
    except ValueError:
        return None


def read_marks(
    open_backend: Callable[[], TelemetryBackend] | None, collector: CollectorId | None,
    interfaces: Sequence[Interface], now: datetime,
) -> tuple[LinkMarks, str | None]:  # fmt: skip
    """Read what one collector stored of a page of ports, in one read (E.56 #12).

    Args:
        open_backend: Opens a telemetry view, or ``None`` without a store.
        collector: The collector whose evidence is shown, or ``None``.
        interfaces: The interfaces shown.
        now: The view time (UTC).

    Returns:
        tuple[LinkMarks, str | None]: The marks, and why there are none.

    Raises:
        None
    """
    if open_backend is None or collector is None:
        return NOTHING, "no telemetry database yet" if collector else "no collector yet"
    window = TimeWindow(now - LOOKBACK, now + timedelta(seconds=1))
    devices = list(dict.fromkeys(i.device_id for i in interfaces))
    try:
        changes = cast(ChangeBackend, open_backend()).changes
        return changes.link_marks(collector, [i.id for i in interfaces], devices, window), None
    except StorageError as exc:
        return NOTHING, f"telemetry unreadable: {exc}"  # the rows keep their sampled state


def read_traffic(
    open_backend: Callable[[], TelemetryBackend] | None, collectors: Sequence[CollectorId],
    quiet: Sequence[InterfaceId], since: datetime, now: datetime,
) -> dict[InterfaceId, datetime]:  # fmt: skip
    """Read when ports that are not up last carried traffic, as any collector saw it.

    Args:
        open_backend: Opens a telemetry view, or ``None`` without a store.
        collectors: Every collector: the port is the same one, whoever read it.
        quiet: The ports.
        since: How far back to look: older traffic changes no level (E.56 #2).
        now: The view time (UTC).

    Returns:
        dict[InterfaceId, datetime]: The time of the newest sample with traffic (UTC); a port
        without one, and every port when the store cannot be read, is left out.

    Raises:
        None
    """
    if open_backend is None or not quiet:
        return {}
    window = TimeWindow(since, now + timedelta(seconds=1))
    try:
        found = cast(ChangeBackend, open_backend()).changes.last_traffic(collectors, quiet, window)
    except StorageError:
        return {}
    return {port: from_epoch_us(at) for port, at in found.items()}


def shown_down(
    interface: Interface, marks: Mapping[InterfaceId, StatusMark],
    sample: CurrentInterfaceState | None,
) -> StatusMark | None:  # fmt: skip
    """Return the status record that a row shows in place of its sample, if any (E.6).

    Args:
        interface: The interface.
        marks: Each interface's newest status record.
        sample: Its newest sample from the same collector.

    Returns:
        StatusMark | None: An inactive interface's record that is newer and not up/up.

    Raises:
        None
    """
    mark = marks.get(interface.id)
    if mark is None or mark.up_up or interface.lifecycle is not InterfaceLifecycle.INACTIVE:
        return None
    newer = sample is None or mark.ts_us > to_epoch_us(sample.observed_at)
    return mark if newer else None
