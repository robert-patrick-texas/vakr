"""Which collector's figures a person sees of a device: the one rule (ADR-042, E.83).

With two collectors a device may be read by one of them alone. Every graph,
list, ranking and page then shows the figures of the collector that reads
it, on both nodes. They all ask this rule, so no two pages disagree.

Dependencies:
    vakr.domain: The device with its choices, and the collectors.

Safety:
    Pure. It uses what a person chose, never what was seen last: the other
    node hears of a choice up to a minute late and polls on until then.

Example:
    >>> reads_from.__name__
    'reads_from'
"""

import itertools
from collections.abc import Callable, Sequence
from datetime import datetime
from functools import partial

from vakr.domain.catalog import Collector
from vakr.domain.collector_choice import CollectorChoice, CollectorMode
from vakr.domain.ids import CollectorId
from vakr.domain.inventory import Device
from vakr.domain.series import TimeWindow

_BY_SNMP = frozenset({CollectorMode.ON})
_BY_PING = frozenset({CollectorMode.ON, CollectorMode.PING})


def own_collector(collectors: Sequence[Collector], local: str) -> CollectorId | None:
    """Return the ID of this node's own collector.

    Args:
        collectors: Every collector.
        local: Its name (``QuerySettings.local_collector``); empty when it is not known.

    Returns:
        CollectorId | None: The ID; ``None`` when no collector has the name, and never another
        collector's ID in its place.

    Raises:
        None
    """
    return next((c.id for c in collectors if c.name == local), None)


def reads_from(
    device: Device,
    collectors: Sequence[Collector],
    own: CollectorId | None,
    asked: CollectorId | None = None,
    *,
    ping: bool = False,
) -> CollectorId | None:
    """Return the collector whose figures of a device count.

    It is the one that the person asked for. Else it is this node's own, where that one reads
    the device. Else it is the first one that does. A collector that is not expected to poll
    (``Collector.enabled``) is passed over there: it would give no figures.

    Args:
        device: The device.
        collectors: Every collector, in position order (``catalog_index.read_collectors``).
        own: This node's own collector (``own_collector``); ``None`` when it is not known.
        asked: The collector that the person asked for, whatever was chosen for it: what it
            read before stays readable.
        ping: The figures are those of a ping, so a collector that only pings counts too.

    Returns:
        CollectorId | None: The collector; ``None`` when none reads the device.

    Raises:
        None
    """
    if asked is not None:
        return asked
    return _first(device.mode_at, collectors, own, _BY_PING if ping else _BY_SNMP)


def is_off(device: Device, collector: CollectorId, window: TimeWindow) -> bool:
    """Tell whether a collector asked nothing of a device in a whole window.

    Args:
        device: The device.
        collector: The collector.
        window: The window, which may lie before the newest choice.

    Returns:
        bool: True for one that was Off all the time of it, whatever it is now.

    Raises:
        None
    """
    choice = device.choice_at(collector)
    return choice is not None and all(
        choice.mode_then(at) is CollectorMode.OFF for at in _edges([choice], window)[:-1]
    )


def _first(
    mode: Callable[[CollectorId], CollectorMode], collectors: Sequence[Collector],
    own: CollectorId | None, reading: frozenset[CollectorMode],
) -> CollectorId | None:  # fmt: skip
    """Return this node's own collector where it reads, else the first one that does.

    Args:
        mode: The mode of a collector.
        collectors: Every collector, in position order.
        own: This node's own collector, if known.
        reading: The modes that give the figures.

    Returns:
        CollectorId | None: The collector; ``None`` when none reads.

    Raises:
        None
    """
    if own is not None and mode(own) in reading:
        return own
    return next((c.id for c in collectors if c.enabled and mode(c.id) in reading), None)


def _mode_then(device: Device, collector: CollectorId, at: datetime) -> CollectorMode:
    """Return what a collector was at a time.

    Args:
        device: The device.
        collector: The collector.
        at: The time (UTC).

    Returns:
        CollectorMode: The mode.

    Raises:
        None
    """
    choice = device.choice_at(collector)
    return CollectorMode.ON if choice is None else choice.mode_then(at)


def _edges(choices: Sequence[CollectorChoice], window: TimeWindow) -> list[datetime]:
    """Cut a window where one of some choices changed.

    Args:
        choices: The choices.
        window: The window.

    Returns:
        list[datetime]: Its start, each change inside it, and its end.

    Raises:
        None
    """
    changes = {at for c in choices for _, at in c.modes if window.start < at < window.end}
    return [window.start, *sorted(changes), window.end]


def stretches(
    device: Device, collectors: Sequence[Collector], own: CollectorId | None, window: TimeWindow
) -> list[tuple[CollectorId, TimeWindow]]:
    """Say whose SNMP figures of a device counted in each part of a window (E.87 #4).

    Args:
        device: The device.
        collectors: Every collector, in position order.
        own: This node's own collector, if known.
        window: The window.

    Returns:
        list[tuple[CollectorId, TimeWindow]]: The parts, earliest first; one alone without a
        change inside the window. A collector has two parts where another one read the device
        between them. A time in which nobody read it is in no part, except between two parts of
        one collector: they are one part, and the time is a gap in it.

    Raises:
        None
    """
    found: list[tuple[CollectorId, TimeWindow]] = []
    for start, end in itertools.pairwise(_edges(device.collector_choices, window)):
        reader = _first(partial(_mode_then, device, at=start), collectors, own, _BY_SNMP)
        if reader is None:
            continue
        joins = found and found[-1][0] == reader
        first = found.pop()[1].start if joins else start
        found.append((reader, TimeWindow(first, end)))
    return found
