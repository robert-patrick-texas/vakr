"""Since when a device is Down (E.56 #11, MPOS-007).

A row that says "Down" is worth twice as much with the time beside it. The
moment follows from the stored results: every collector that calls the device
Down has a newest answer and a first loss after it, and the device was down
from the last of those losses. A collector that never got an answer proves no
moment. Every other status gives no time: whether a device was "OK" without a
break is not something that the store can say in one read.

Dependencies:
    vakr.query.reach_sources: Which results count.
    vakr.ports.telemetry.changes: The newest answer and the first loss.

Safety:
    Read-only: one read for each collector, for the devices of the page that are Down.

Example:
    >>> with_since(None, [], {}, (), datetime(2026, 1, 1), QuerySettings())
    ()
"""

from collections.abc import Callable, Mapping, Sequence
from dataclasses import replace
from datetime import datetime, timedelta
from typing import cast

from vakr.domain.catalog import Collector
from vakr.domain.errors import StorageError
from vakr.domain.ids import CollectorId, DeviceId
from vakr.domain.inventory import Device
from vakr.domain.series import TimeWindow
from vakr.domain.timestamps import from_epoch_us
from vakr.ports.telemetry import TelemetryBackend
from vakr.ports.telemetry.changes import ChangeBackend
from vakr.query.interface_status import LOOKBACK
from vakr.query.reach_sources import ReachSources
from vakr.query.settings import QuerySettings
from vakr.query.views import DeviceRow

DOWN_ROW = 4
"""The row of E.2 that says "Down"."""


def with_since(
    telemetry: Callable[[], TelemetryBackend] | None, rows: Sequence[DeviceRow],
    devices: Mapping[DeviceId, Device], collectors: Sequence[Collector], now: datetime,
    settings: QuerySettings,
) -> tuple[DeviceRow, ...]:  # fmt: skip
    """Give each row of a page that is Down the time since when.

    Args:
        telemetry: Opens a telemetry view, or ``None`` without a store.
        rows: The rows of the page.
        devices: Their devices.
        collectors: The collectors.
        now: The time of the view (UTC).
        settings: The default strategy.

    Returns:
        tuple[DeviceRow, ...]: The rows; one whose time is not known keeps ``None``.

    Raises:
        None
    """
    down = [devices[r.device_id] for r in rows if r.status.row == DOWN_ROW]
    if telemetry is None or not down:
        return tuple(rows)
    try:
        lost = _lost(telemetry(), down, collectors, now, settings)
    except StorageError:
        return tuple(rows)  # the view reports the trouble; a time that was not read is not known
    return tuple(replace(r, status_since=_since(r, lost)) if r.status.row == DOWN_ROW else r
                 for r in rows)  # fmt: skip


def _lost(
    backend: TelemetryBackend, devices: Sequence[Device], collectors: Sequence[Collector],
    now: datetime, settings: QuerySettings,
) -> dict[tuple[DeviceId, CollectorId], int]:  # fmt: skip
    """Return when each collector lost each device.

    Args:
        backend: An open telemetry view.
        devices: Devices that are down.
        collectors: The collectors.
        now: The time of the view.
        settings: The default strategy.

    Returns:
        dict[tuple[DeviceId, CollectorId], int]: Epoch microseconds of the first loss after
        an answer; for a device that is asked in two ways, the later one.

    Raises:
        StorageError: If the store cannot be read.
    """
    window = TimeWindow(now - LOOKBACK, now + timedelta(seconds=1))
    sources = ReachSources(cast(ChangeBackend, backend).changes, collectors, settings)
    found: dict[tuple[DeviceId, CollectorId], int] = {}
    for collector, kind, ids in sources.asked(devices):
        for device, mark in sources.changes.losses(kind, collector.id, ids, window).items():
            if mark.answered_us is not None and mark.lost_us is not None:
                key = (device, collector.id)
                found[key] = max(found.get(key, mark.lost_us), mark.lost_us)
    return found


def _since(row: DeviceRow, lost: Mapping[tuple[DeviceId, CollectorId], int]) -> datetime | None:
    """Return since when a device is Down, as its collectors saw it.

    Args:
        row: Its row.
        lost: When each collector lost it.

    Returns:
        datetime | None: The last of the losses of the collectors that call it Down.

    Raises:
        None
    """
    times = [lost.get((row.device_id, p.collector_id)) for p in row.positions
             if p.status.row == DOWN_ROW]  # fmt: skip
    known = [t for t in times if t is not None]
    return from_epoch_us(max(known)) if known else None
