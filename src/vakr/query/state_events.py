"""The overview's feeds of devices and ports that went down or came back (12.2 widget 7, E.56).

Both are derived from what is stored, so the past day is there at once after
an update. A device's turns come from its ping and SNMP results, merged over
the collectors (``outages``). A port's come from the status records of Stage 1:
two collectors read the same port from the same device, so the first of them
to see a change gives its time, and the other one's record repeats it.

A device in maintenance, disabled or retired gives no event, and neither do
its ports. A port that nobody watches gives none either (E.56 #3).

Dependencies:
    vakr.query.outages, reach_sources: The turns of a device.
    vakr.logic.link_state: The words of a port.
    vakr.ports.telemetry.changes: The status records.

Safety:
    Read-only and bounded by the window; telemetry that cannot be read makes the
    feeds unavailable with the reason, never empty.

Example:
    >>> EVENT_WINDOW
    datetime.timedelta(days=1)
"""

from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import cast

from vakr.domain.enums import AdminState, IfAdminStatus, IfOperStatus, InterestClass
from vakr.domain.errors import StorageError
from vakr.domain.interfaces import Interface
from vakr.domain.inventory import Device
from vakr.domain.series import TimeWindow
from vakr.domain.timestamps import from_epoch_us, to_epoch_us
from vakr.logic.link_state import LinkWord, word_of
from vakr.ports.telemetry import TelemetryBackend
from vakr.ports.telemetry.acceptance import StatusMark
from vakr.ports.telemetry.change_marks import StatusLog
from vakr.ports.telemetry.changes import ChangeBackend, ChangeQuery
from vakr.query.history_limits import EVENTS_SHOWN
from vakr.query.interface_links import watched
from vakr.query.interface_order import display_name
from vakr.query.interface_status import int_status
from vakr.query.outages import Turn, turns
from vakr.query.overview_views import EventChange, EventFeed, EventRow
from vakr.query.reach_sources import ReachSources
from vakr.query.settings import QuerySettings
from vakr.query.snapshot import Inventory, TelemetrySnapshot
from vakr.query.text import age_text

EVENT_WINDOW = timedelta(hours=24)
"""How far back the two feeds look (E.56)."""

_US = 1_000_000
_WATCHED_STATES = frozenset({AdminState.ENABLED, AdminState.PING})


@dataclass(frozen=True, slots=True)
class EventRead:
    """What the two feeds are read from.

    Attributes:
        telemetry: Opens a telemetry view, or ``None`` without a store.
        inventory: The devices and the collectors.
        interfaces: Every interface.
        settings: The freshness rule and the defaults.
        now: The time of the view (UTC).
    """

    telemetry: Callable[[], TelemetryBackend] | None
    inventory: Inventory
    interfaces: Sequence[Interface]
    settings: QuerySettings
    now: datetime

    @property
    def window(self) -> TimeWindow:
        """The time that the feeds cover.

        Args:
            None

        Returns:
            TimeWindow: The last ``EVENT_WINDOW``.

        Raises:
            None
        """
        return TimeWindow(self.now - EVENT_WINDOW, self.now + timedelta(seconds=1))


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
                _feed("link_state", _link_events(read, changes, devices)))  # fmt: skip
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


def _back(turn: Turn) -> str:
    """Word a return, with how long it was gone.

    Args:
        turn: The turn.

    Returns:
        str: Such as ``"came back after 12 min"``.

    Raises:
        None
    """
    if turn.since_us is None:
        return "came back"
    return f"came back after {age_text((turn.at_us - turn.since_us) / _US)}"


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
    runs = sources.runs(asked, read.window, int(rule.threshold_s(default) * _US))
    longest = sources.intervals(asked, read.window)
    rows = []
    for d in asked:
        hold = int(rule.threshold_s(longest.get(d.id) or d.poll_interval_s or default) * _US)
        seen = runs.get(d.id, [])
        for turn in turns([found for _, found in seen], hold, to_epoch_us(read.now)):
            where = " or ".join(dict.fromkeys(seen[n][0] for n in turn.knew))
            text = f"went down: no answer to {where}" if turn.down else _back(turn)
            rows.append(EventRow("device_state", from_epoch_us(turn.at_us), d.name, d.id, "", text,
                                 None, _change(turn)))  # fmt: skip
    return rows


def _change(turn: Turn) -> EventChange:
    """Name the direction of a turn.

    Args:
        turn: The turn.

    Returns:
        EventChange: ``DOWN`` or ``UP``.

    Raises:
        None
    """
    return EventChange.DOWN if turn.down else EventChange.UP


def _word(mark: StatusMark) -> LinkWord:
    """Word the state that a status record holds.

    Args:
        mark: The record.

    Returns:
        LinkWord: The word.

    Raises:
        None
    """
    return word_of(int_status(IfAdminStatus, mark.admin_status),
                   int_status(IfOperStatus, mark.oper_status))  # fmt: skip


def link_turns(logs: Iterable[StatusLog]) -> list[tuple[Turn, LinkWord]]:
    """Merge the records of every collector into the turns of one port.

    Args:
        logs: Each collector's records of the port.

    Returns:
        list[tuple[Turn, LinkWord]]: Each turn with the port's state after it. A record
        that nothing came before proves no change, for it may be a collector's first.

    Raises:
        None
    """
    marks = [(m.ts_us, _word(m)) for log in logs for m in (log.before, *log.marks) if m]
    state: bool | None = None
    went_down: int | None = None
    found = []
    for at, word in sorted(marks):
        if word is LinkWord.UNKNOWN:
            continue
        down = word is not LinkWord.UP
        if state is not None and down is not state:
            found.append((Turn(at, down, None if down else went_down), word))
            went_down = at if down else None
        state = down
    return found


def _link_events(
    read: EventRead, changes: ChangeQuery, devices: Sequence[Device]
) -> list[EventRow]:
    """List the watched ports that went down or came back.

    Args:
        read: What to read from.
        changes: The store's reads.
        devices: The devices that are watched now.

    Returns:
        list[EventRow]: The events, in no order.

    Raises:
        StorageError: If the store cannot be read.
    """
    names = {d.id: d.name for d in devices if d.admin_state is AdminState.ENABLED}
    ports = {i.id: i for i in read.interfaces if i.device_id in names and watched(i)
             and i.interest is not InterestClass.IGNORED}  # fmt: skip
    logs = [changes.status_log(c.id, list(ports), read.window) for c in read.inventory.collectors]
    start = to_epoch_us(read.window.start)
    rows = []
    for key in {k for log in logs for k, records in log.items() if records.marks}:
        port = ports[key]
        for turn, word in link_turns(log[key] for log in logs if key in log):
            if turn.at_us < start:
                continue
            why = "a person shut it" if word is LinkWord.ADMIN_DOWN else "it lost its link"
            text = f"went down: {why}" if turn.down else _back(turn)
            rows.append(EventRow("link_state", from_epoch_us(turn.at_us),
                                 f"{names[port.device_id]} {display_name(port)}", port.device_id,
                                 "", text, port.id, _change(turn)))  # fmt: skip
    return rows
