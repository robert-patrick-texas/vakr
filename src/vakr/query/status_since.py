"""Since when a device is Down (E.56 #11, MPOS-007).

A row that says "Down" is worth twice as much with the time beside it. The
moment follows from the stored results: every collector that calls the device
Down has a newest answer and a first loss after it, and the device was down
from the last of those losses. A loss in a maintenance counts too: the device
was just as down. A loss that came long after the answer, because the collector
was stopped, proves no moment, and neither does a collector that never got an
answer: then the time is not known. Every other status gives no time: whether
a device was "OK" without a break is not something that the store can say in
one read.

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
from vakr.ports.telemetry.change_marks import LossMark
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
    return tuple(replace(r, status_since=_since(r, lost, settings)) if r.status.row == DOWN_ROW
                 else r for r in rows)  # fmt: skip


def _lost(
    backend: TelemetryBackend, devices: Sequence[Device], collectors: Sequence[Collector],
    now: datetime, settings: QuerySettings,
) -> dict[tuple[DeviceId, CollectorId], list[LossMark]]:  # fmt: skip
    """Return how each collector lost each device.

    Args:
        backend: An open telemetry view.
        devices: Devices that are down.
        collectors: The collectors.
        now: The time of the view.
        settings: The default strategy.

    Returns:
        dict[tuple[DeviceId, CollectorId], list[LossMark]]: The newest answer and the first
        loss after it, one mark for each way in which the device is asked.

    Raises:
        StorageError: If the store cannot be read.
    """
    window = TimeWindow(now - LOOKBACK, now + timedelta(seconds=1))
    sources = ReachSources(cast(ChangeBackend, backend).changes, collectors, settings)
    found: dict[tuple[DeviceId, CollectorId], list[LossMark]] = {}
    for collector, kind, ids in sources.asked(devices):
        for device, mark in sources.changes.losses(kind, collector.id, ids, window).items():
            found.setdefault((device, collector.id), []).append(mark)
    return found


def _since(
    row: DeviceRow, lost: Mapping[tuple[DeviceId, CollectorId], Sequence[LossMark]],
    settings: QuerySettings,
) -> datetime | None:  # fmt: skip
    """Return since when a device is Down, as its collectors saw it.

    Args:
        row: Its row.
        lost: How each collector lost it.
        settings: The freshness rule, and the default interval.

    Returns:
        datetime | None: The last loss that a collector saw happen; ``None`` when none did, or
        when another collector still got an answer after it and was then stopped.

    Raises:
        None
    """
    interval = row.interval.value
    asked_s = float(interval) if isinstance(interval, int | float) else settings.default_interval_s
    hold_us = settings.freshness.threshold_s(asked_s) * 1_000_000
    pairs = [(m.answered_us, m.lost_us) for p in row.positions if p.status.row == DOWN_ROW
             for m in lost.get((row.device_id, p.collector_id), ())]  # fmt: skip
    seen = [gone for up, gone in pairs
            if up is not None and gone is not None and gone - up <= hold_us]  # fmt: skip
    if not seen or any(up is not None and up > max(seen) for up, _ in pairs):
        return None
    return from_epoch_us(max(seen))
