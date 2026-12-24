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
from typing import cast

from vakr.domain.enums import AdminState
from vakr.domain.errors import StorageError
from vakr.domain.inventory import Device
from vakr.domain.timestamps import from_epoch_us, to_epoch_us
from vakr.ports.telemetry.changes import ChangeBackend, ChangeQuery
from vakr.query.event_read import US, EventRead, back_text, change_of
from vakr.query.history_limits import EVENTS_SHOWN
from vakr.query.link_events import link_events
from vakr.query.outages import turns
from vakr.query.overview_views import EventFeed, EventRow
from vakr.query.reach_sources import ReachSources
from vakr.query.snapshot import TelemetrySnapshot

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
        return _unread(f"telemetry unavailable: {exc}")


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
    asked = sources.lossy(devices, read.window)
    rule, default = read.settings.freshness, read.settings.default_interval_s
    runs = sources.runs(asked, read.window, int(rule.threshold_s(default) * US))
    longest = sources.intervals(asked, read.window)
    rows = []
    for d in asked:
        hold = int(rule.threshold_s(longest.get(d.id) or d.poll_interval_s or default) * US)
        seen = runs.get(d.id, [])
        for turn in turns([found for _, found in seen], hold, to_epoch_us(read.now)):
            where = " or ".join(dict.fromkeys(seen[n][0] for n in turn.knew))
            text = f"went down: no answer to {where}" if turn.down else back_text(turn)
            rows.append(EventRow("device_state", from_epoch_us(turn.at_us), d.name, d.id, "", text,
                                 None, change_of(turn)))  # fmt: skip
    return rows
