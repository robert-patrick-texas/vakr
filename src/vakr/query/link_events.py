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

from vakr.domain.enums import AdminState, IfAdminStatus, IfOperStatus, InterestClass
from vakr.domain.inventory import Device
from vakr.domain.timestamps import from_epoch_us, to_epoch_us
from vakr.logic.link_state import LinkWord, word_of
from vakr.ports.telemetry.acceptance import StatusMark
from vakr.ports.telemetry.change_marks import StatusLog
from vakr.ports.telemetry.changes import ChangeQuery
from vakr.query.event_read import EventRead, back_text, change_of
from vakr.query.interface_links import watched
from vakr.query.interface_order import display_name
from vakr.query.interface_status import int_status
from vakr.query.outages import Turn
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
            text = f"went down: {why}" if turn.down else back_text(turn)
            rows.append(EventRow("link_state", from_epoch_us(turn.at_us),
                                 f"{names[port.device_id]} {display_name(port)}", port.device_id,
                                 "", text, port.id, change_of(turn)))  # fmt: skip
    return rows
