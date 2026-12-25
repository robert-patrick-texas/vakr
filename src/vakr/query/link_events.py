"""The watched ports that went down or came back, from the status records of Stage 1 (E.56 #10).

Two collectors read the same port from the same device, so the first of them to
see a change gives its time, and the other one's record repeats it.

Dependencies:
    vakr.logic.link_state: The words of a port.
    vakr.ports.telemetry.changes: The status records.

Safety:
    Read-only and bounded by the window.

Example:
    >>> link_turns([])
    []
"""

from collections.abc import Iterable, Sequence
from datetime import datetime, timedelta

from vakr.domain.enums import AdminState, IfAdminStatus, IfOperStatus, InterestClass
from vakr.domain.ids import CollectorId, InterfaceId
from vakr.domain.inventory import Device
from vakr.domain.series import TimeWindow
from vakr.domain.timestamps import from_epoch_us, to_epoch_us
from vakr.logic.link_state import LinkWord, word_of
from vakr.ports.telemetry.acceptance import StatusMark
from vakr.ports.telemetry.change_marks import StatusLog
from vakr.ports.telemetry.changes import ChangeQuery
from vakr.query.event_read import EVENT_WINDOW, EventRead, change_of, turn_text
from vakr.query.interface_links import watched
from vakr.query.interface_order import display_name
from vakr.query.interface_status import int_status
from vakr.query.outages import Seen, Turn
from vakr.query.overview_views import EventRow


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

    A collector's first record after its start says what the port is and not when it became
    so: a turn that such a record shows was found, not seen. A turn in a maintenance was
    planned, so it is left out, and so is the return from it. Nothing records the end of a
    maintenance for a port, so one that is still down then gives no turn.

    Args:
        logs: Each collector's records of the port.

    Returns:
        list[tuple[Turn, LinkWord]]: Each turn with the port's state after it. The first
        record of all proves no change.

    Raises:
        None
    """
    marks = [(m.ts_us, _word(m), m) for log in logs for m in (log.before, *log.marks) if m]
    state: bool | None = None
    since: int | None = None
    planned = False
    found: list[tuple[Turn, LinkWord]] = []
    for at, word, mark in sorted(marks, key=lambda m: m[0]):
        if word is LinkWord.UNKNOWN:
            continue
        before, state = state, word is not LinkWord.UP
        if before is None:
            planned = state and mark.planned
        if before is None or state is before:
            continue
        how = Seen.FOUND if mark.baseline else Seen.LIVE
        if state:
            since, planned = None if mark.baseline else at, mark.planned
        if not planned:  # as it went down: a return is told when its outage was
            found.append((Turn(at, state, None if state else since, (), how), word))
    return found


def links_lost(changes: ChangeQuery, collectors: Sequence[CollectorId],
               interface_id: InterfaceId, now: datetime) -> int:  # fmt: skip
    """Count how often a port lost its link in the last 24 hours, for its own page (E.62 #28).

    The rule is that of the events. A port that a person shut did not lose its link, and two
    collectors that saw the same loss count it once.

    Args:
        changes: The store's reads.
        collectors: The collectors.
        interface_id: The port, watched or not.
        now: The time of the view (UTC).

    Returns:
        int: How often.

    Raises:
        StorageError: If the store cannot be read.
    """
    window = TimeWindow(now - EVENT_WINDOW, now + timedelta(seconds=1))
    logs = [changes.status_log(c, [interface_id], window).get(interface_id) for c in collectors]
    start = to_epoch_us(window.start)
    return sum(turn.down and word is LinkWord.DOWN and turn.at_us >= start
               for turn, word in link_turns(log for log in logs if log is not None))  # fmt: skip


def link_events(read: EventRead, changes: ChangeQuery, devices: Sequence[Device]) -> list[EventRow]:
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
            text = turn_text(turn, why)
            rows.append(EventRow("link_state", from_epoch_us(turn.at_us),
                                 f"{names[port.device_id]} {display_name(port)}", port.device_id,
                                 "", text, port.id, change_of(turn)))  # fmt: skip
    return rows
