"""Judge one device at every position, and merge what they say (E.2, MPOS-007).

A list row, the device page and the report to an inventory source all need the
same answer: what each collector makes of a device, and the one status that
follows. Telemetry that can't be read is named as the reason for an unknown
status, and never makes a device look down (13.4).

A collector that a person set to Off for a device has no part in its state from
that moment on, and one of Ping only has the verdict of its pings (MPOS-009, E.86).

Dependencies:
    vakr.query.evidence: The judgement of one collector, and the merge.
    vakr.query.seen: What one collector sees.
    vakr.query.snapshot: The current state that was read.

Safety:
    Pure: callers pass ``now``.

Example:
    >>> every_position.__name__
    'every_position'
"""

from collections.abc import Sequence
from dataclasses import dataclass, replace
from datetime import datetime, timedelta

from vakr.domain.catalog import Collector
from vakr.domain.collector_choice import CollectorMode
from vakr.domain.enums import AdminState
from vakr.domain.errors import DomainError
from vakr.domain.ids import CollectorId
from vakr.domain.inventory import Device
from vakr.domain.quality import Quality
from vakr.logic.status import CompositeStatus, DeviceStatus, PositionStatus
from vakr.logic.status_table import ROW_SEVERITY
from vakr.query.evidence import Judgement, collector_state, combine, judge
from vakr.query.seen import Seen, in_position_order, nobody
from vakr.query.settings import QuerySettings
from vakr.query.snapshot import TelemetrySnapshot

SETTLES = timedelta(minutes=2)
"""How long a change of a device takes to reach every collector (E.43 #31): a peer reads the
inventory every minute, a collector looks every 5 s, and a poll may be under way."""
_NO_READING = frozenset({1, 2, 3})
"""Rows of E.2 that say nothing of what a position saw: stopped, in maintenance, unknown."""
TELEMETRY_UNAVAILABLE = "Unknown — telemetry unavailable"
TELEMETRY_REFUSES = "Unknown — telemetry refusing writes"
"""Row 3's label while the telemetry database refuses the collector's writes (E.50)."""


@dataclass(frozen=True, slots=True)
class Sight:
    """What vakr sees of one device.

    Attributes:
        device: The device.
        found: The status of every position, merged.
        observed_at: When the newest reading that counted was made; ``None`` without one.
    """

    device: Device
    found: CompositeStatus
    observed_at: datetime | None


@dataclass(frozen=True, slots=True)
class Sights:
    """What vakr sees of every device.

    Attributes:
        devices: Each device that is not retired.
        problem: Why vakr can't read what it saw, so that no device has a reading.
    """

    devices: tuple[Sight, ...]
    problem: str | None = None


class TooManyDevicesError(DomainError):
    """vakr holds more devices than one list reads, so it can't speak for all of them."""


def settled(snap: TelemetrySnapshot, devices: Sequence[Device]) -> TelemetrySnapshot:
    """Leave out each reading that may be of what a device was before its last change.

    A device keeps its ID when it gets new hardware or another address. What was seen of the
    old one says nothing of the new one.

    Args:
        snap: The current state.
        devices: The devices as they are now.

    Returns:
        TelemetrySnapshot: The same, with the readings that are newer than the change.

    Raises:
        None
    """
    since = {device.id: device.updated_at + SETTLES for device in devices}
    fresh = {key: state for key, state in snap.states.items()
             if key[1] in since and state.observed_at >= since[key[1]]}  # fmt: skip
    return replace(snap, states=fresh)


def newest(seen: Sequence[Seen]) -> datetime | None:
    """Find the newest reading that says something of the device (E.43).

    Args:
        seen: Every position's judgement.

    Returns:
        datetime | None: Its time; ``None`` when no position has a fresh one.

    Raises:
        None
    """
    return max((x.judgement.state.observed_at for x in seen if x.judgement.state is not None
                and x.judgement.status.row not in _NO_READING), default=None)  # fmt: skip


def every_position(
    device: Device,
    collectors: Sequence[Collector],
    snap: TelemetrySnapshot,
    settings: QuerySettings,
    now: datetime,
) -> tuple[list[Seen], CompositeStatus]:
    """Judge a device at every position.

    Args:
        device: The device.
        collectors: The positions.
        snap: Their current state, or why it can't be read.
        settings: Defaults for strategy, interval, and thresholds.
        now: Reference time (UTC).

    Returns:
        tuple: The judgement of every position that is not Off for the device and does not wait
        for its first report, in position order, at least one; and the merged status.

    Raises:
        None
    """
    seen = []
    for c in collectors:
        if (mode := device.mode_at(c.id)) is CollectorMode.OFF or c.id in snap.waiting:
            continue
        key = (c.id, device.id)
        reported = collector_state(snap.health.get(c.id), now, settings)
        j = judge(device, snap.states.get(key), reported, snap.resets.get(key), settings, now, mode)
        seen.append(Seen(c, _relabel(j, snap, c.id), mode))
    if not seen:  # no collector: what is known without evidence, such as the device's own state
        seen.append(Seen(None, _relabel(judge(device, None, None, None, settings, now), snap)))
    seen = in_position_order(seen)
    positions = [
        PositionStatus(x.collector.position, x.judgement.status, _only_pinged(device, x))
        for x in seen if x.collector
    ]  # fmt: skip
    found = combine(positions, seen[0].judgement.status)  # its own status only without a position
    if not positions and collectors and found.status.row == 3:  # the list must say what is wrong
        why = f"Unknown — {nobody(device, collectors)}"
        found = replace(found, status=replace(found.status, label=why))
    if not snap.available:
        found = replace(found, status=telemetry_unavailable(found.status))
    return seen, found


def _only_pinged(device: Device, seen: Seen) -> bool:
    """Tell whether a collector knows nothing of a device's SNMP by choice (E.86 #3).

    Args:
        device: The device.
        seen: What the collector sees of it.

    Returns:
        bool: True for Ping only, and for a collector set to On whose newest poll was still one
        of Ping only. False for a device in the Ping state, whose label says so already.

    Raises:
        None
    """
    if not device.collector_choices or device.admin_state is AdminState.PING:
        return False
    poll = seen.judgement.state.poll if seen.judgement.state is not None else None
    return seen.mode is CollectorMode.PING or (poll is not None and Quality.PING in poll.quality)


def _relabel(j: Judgement, snap: TelemetrySnapshot, collector: CollectorId | None = None
             ) -> Judgement:  # fmt: skip
    """Name storage trouble in a judgement's status: one rule for every view (13.4, E.50).

    Args:
        j: A judgement.
        snap: The telemetry snapshot.
        collector: The position's collector; ``None`` for the fallback.

    Returns:
        Judgement: Unchanged when telemetry was read and takes the collector's writes.

    Raises:
        None
    """
    if not snap.available:
        return replace(j, status=telemetry_unavailable(j.status))
    if collector in snap.refused:
        return replace(j, status=telemetry_refuses(j.status))
    return j


def telemetry_unavailable(status: DeviceStatus) -> DeviceStatus:
    """Name storage trouble as the reason for an Unknown status (13.4, invariant 3).

    Args:
        status: The status computed without telemetry.

    Returns:
        DeviceStatus: Rows 1-2 unchanged; anything else "Unknown — telemetry unavailable".

    Raises:
        None
    """
    if status.row in (1, 2):
        return status
    return DeviceStatus(status.bucket, status.color, TELEMETRY_UNAVAILABLE, 3, ROW_SEVERITY[3])


def telemetry_refuses(status: DeviceStatus) -> DeviceStatus:
    """Name the refused writes as the reason for an Unknown status (invariant 3, E.50).

    While the database refuses writes, no new reading and no health report of the
    collector is stored, so an Unknown would name a stale reading or the collector.

    Args:
        status: The status computed from what is stored.

    Returns:
        DeviceStatus: Row 3 relabelled "Unknown — telemetry refusing writes"; any other
        row unchanged, because a reading still fresh stays true.

    Raises:
        None
    """
    if status.row != 3:
        return status
    return replace(status, label=TELEMETRY_REFUSES)
