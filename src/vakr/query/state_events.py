"""The overview's feeds of devices and ports that went down or came back (12.2 widget 7, E.56).

Both are derived from what is stored, so the past day is there at once after
an update. A device's turns come from its ping and SNMP results, merged over
the collectors (``outages``). A port's come from the status records of Stage 1
(``link_events``).

A device in maintenance, disabled or retired gives no event, and neither do
its ports. A port that nobody watches gives none either (E.56 #3).

Dependencies:
    vakr.query.outages, reach_sources: The turns of a device.
    vakr.query.link_events: The events of the ports.

Safety:
    Read-only and bounded by the window; telemetry that cannot be read makes the
    feeds unavailable with the reason, never empty.

Example:
    >>> [f.available for f in _unread("no telemetry database yet")]
    [False, False]
"""

from collections.abc import Sequence
from datetime import timedelta
from typing import cast

from vakr.domain.enums import AdminState
from vakr.domain.errors import StorageError
from vakr.domain.inventory import Device
from vakr.domain.series import TimeWindow
from vakr.domain.timestamps import from_epoch_us, to_epoch_us
from vakr.ports.telemetry.changes import ChangeBackend, ChangeQuery
from vakr.query.event_read import US, EventRead, change_of, turn_text
from vakr.query.history_context import telemetry_trouble
from vakr.query.history_limits import EVENTS_SHOWN
from vakr.query.link_events import link_events
from vakr.query.outages import turns
from vakr.query.overview_views import EventFeed, EventRow
from vakr.query.reach_sources import ReachSources
from vakr.query.snapshot import TelemetrySnapshot

LONGEST_HOLD = timedelta(hours=3)
"""More than the longest threshold: 2.5 times the longest poll interval, 1 h (E.3, E.18)."""

_WATCHED_STATES = frozenset({AdminState.ENABLED, AdminState.PING})


def state_feeds(read: EventRead, snap: TelemetrySnapshot) -> tuple[EventFeed, EventFeed]:
    """Return the feed of the devices and the feed of the watched ports.

    Args:
        read: What to read from.
        snap: The status snapshot, which says why telemetry can't be read.

    Returns:
        tuple[EventFeed, EventFeed]: The feeds; unavailable when telemetry is unreadable.

    Raises:
        None
    """
    if read.telemetry is None or not snap.available:
        return _unread(f"telemetry unavailable: {snap.detail}")
    devices = [d for d in read.inventory.devices
               if d.admin_state in _WATCHED_STATES and not d.in_maintenance]  # fmt: skip
    try:
        changes = cast(ChangeBackend, read.telemetry()).changes
        return (_feed("device_state", _device_events(read, changes, devices)),
                _feed("link_state", link_events(read, changes, devices)))  # fmt: skip
    except StorageError as exc:
        return _unread(telemetry_trouble(exc))


def _unread(reason: str) -> tuple[EventFeed, EventFeed]:
    """Return both feeds as not available.

    Args:
        reason: Why.

    Returns:
        tuple[EventFeed, EventFeed]: The feeds.

    Raises:
        None
    """
    return (EventFeed("device_state", False, reason, (), 0),
            EventFeed("link_state", False, reason, (), 0))  # fmt: skip


def _feed(kind: str, rows: list[EventRow]) -> EventFeed:
    """Return one feed, newest first, capped at ``EVENTS_SHOWN``.

    Args:
        kind: The event kind.
        rows: Its events, in any order.

    Returns:
        EventFeed: The feed.

    Raises:
        None
    """
    rows.sort(key=lambda r: (r.at, r.subject), reverse=True)
    return EventFeed(kind, True, "in the last 24 h", tuple(rows[:EVENTS_SHOWN]), len(rows))


def _device_events(
    read: EventRead, changes: ChangeQuery, devices: Sequence[Device]
) -> list[EventRow]:
    """List the devices that went down or came back (MPOS-007).

    Args:
        read: What to read from.
        changes: The store's reads.
        devices: The devices that are watched now.

    Returns:
        list[EventRow]: The events, in no order.

    Raises:
        StorageError: If the store cannot be read.
    """
    sources = ReachSources(changes, read.inventory.collectors, read.settings)
    early = TimeWindow(read.window.start - LONGEST_HOLD, read.window.end)
    asked = sources.lossy(devices, early)
    longest = sources.intervals(asked, early)
    rule, default = read.settings.freshness, read.settings.default_interval_s
    holds = {d.id: rule.threshold_s(longest.get(d.id) or d.poll_interval_s or default)
             for d in asked}  # fmt: skip
    # One threshold before the window every source has spoken, so its state at the start is known.
    before = timedelta(seconds=max(holds.values(), default=0.0))
    window = TimeWindow(read.window.start - before, read.window.end)
    holds_us = {device: int(hold * US) for device, hold in holds.items()}
    runs = sources.runs(asked, window, int(rule.threshold_s(default) * US), holds_us)
    start = to_epoch_us(read.window.start)
    rows = []
    for d in asked:
        seen = runs.get(d.id, [])
        for turn in turns([r for _, r in seen], holds_us[d.id], to_epoch_us(read.now)):
            if turn.at_us < start:
                continue
            where = " or ".join(dict.fromkeys(seen[n][0] for n in turn.knew))
            text = turn_text(turn, f"no answer to {where}")
            rows.append(EventRow("device_state", from_epoch_us(turn.at_us), d.name, d.id, "", text,
                                 None, change_of(turn)))  # fmt: skip
    return rows
