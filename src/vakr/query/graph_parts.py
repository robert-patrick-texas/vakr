"""Who read one interface over a window, and the part of the window of each (E.87 #4, #5).

A graph, a volume and a strip of states come from one collector: the one that a person asked
for, else the one that reads the device. Over the time of a change they come from both: what
the first has ends at the change, and that of the other begins there. Two lines are never
joined (MPOS-008), and each collector is looked for only while it counted. So a collector that
was turned off leaves no false gap. One that had the device, lost it and got it back has two parts.

A person often turns a collector off because it never reached the device. Then it has no line,
and the other one has the whole window. So has one that was off for a while in which the other
one read nothing.

Dependencies:
    vakr.query.reads_from: Who read a device, and when.

Safety:
    Pure but for the reader that the caller gives: it is called once for each part, and once
    more at most. A choice keeps a bounded number of changes (``MODES_BEFORE``).

Example:
    >>> from datetime import UTC, datetime
    >>> noon, one, two = (datetime(2026, 1, 1, h, tzinfo=UTC) for h in (12, 13, 14))
    >>> parts = [("east", TimeWindow(noon, one)), ("west", TimeWindow(one, two))]
    >>> _over_changes(parts, lambda who, part: (who, part.start.hour), lambda r: r[0] == "west")
    [('west', 12)]
"""

import itertools
from collections.abc import Callable, Sequence
from datetime import datetime

from vakr.domain.catalog import Collector
from vakr.domain.ids import CollectorId
from vakr.domain.series import TimeWindow
from vakr.query.history_context import Subject, choose_collectors
from vakr.query.read_by import NOBODY
from vakr.query.reads_from import counted_part, own_collector, reads_from, stretches


def _over_changes[T](
    parts: Sequence[tuple[Collector, TimeWindow]],
    read: Callable[[Collector, TimeWindow], T], has: Callable[[T], bool],
) -> list[T]:  # fmt: skip
    """Read each part, and give the time of a collector without a reading to the one after it.

    Where the one before it is that same collector, the two parts of that one are one again: a
    person who turned a collector off by mistake, and on again, changed nothing that was measured.

    Args:
        parts: The collectors with their parts of the window, earliest first.
        read: Reads one part.
        has: Tells whether a part has a reading.

    Returns:
        list[T]: What each collector has, the newest part first.

    Raises:
        StorageError: If the store cannot be read.
    """
    found: list[tuple[Collector, datetime, T]] = []
    start = parts[0][1].start
    for (collector, part), (after, _) in itertools.pairwise(parts):
        one = read(collector, TimeWindow(start, part.end))
        if has(one):
            found, start = [(collector, start, one), *found], part.end
        elif found and found[0][0] == after:
            (_, start, _), *found = found
    collector, part = parts[-1]
    return [read(collector, TimeWindow(start, part.end)), *(one for _, _, one in found)]


def parts_of(
    subject: Subject, asked: CollectorId | None, local: str, window: TimeWindow
) -> list[tuple[Collector, TimeWindow]]:
    """Say which collector to read an interface from, and for which part of a window.

    Args:
        subject: The interface's inventory.
        asked: The collector that a person asked for, if any.
        local: This node's own collector, by name; unknown, every collector is read.
        window: The window.

    Returns:
        list[tuple[Collector, TimeWindow]]: The parts, earliest first. Where the node's own
        collector is not known, each collector has the whole window; ``read_parts`` ends that of
        one that was retired in it.

    Raises:
        None
    """
    own, every = own_collector(subject.collectors, local), subject.counted_in(window)
    alone = not subject.device.collector_choices and every is subject.collectors
    if asked is not None or own is None or alone:
        return [(c, window) for c in choose_collectors(every, asked, local, every=False)]
    by_id = {c.id: c for c in every}
    return [(by_id[c], part) for c, part in stretches(subject.device, every, own, window)]


def read_parts[T](
    subject: Subject, asked: CollectorId | None, local: str, window: TimeWindow,
    read: Callable[[Collector, TimeWindow], T], has: Callable[[T], bool],
) -> list[T]:  # fmt: skip
    """Read one interface over a window, each part from the collector that counted then.

    Args:
        subject: The interface's inventory.
        asked: The collector that a person asked for, if any.
        local: This node's own collector, by name; unknown, every collector is read.
        window: The window.
        read: Reads one collector over one part.
        has: Tells whether that gave a reading.

    Returns:
        list[T]: What was read, the newest part first; empty when there is no such collector,
        or nobody reads the device.

    Raises:
        StorageError: If the store cannot be read.
    """
    parts = parts_of(subject, asked, local, window)
    if all(part == window for _, part in parts):  # one collector, or each beside the other
        found = [read(c, counted_part(c, part)) for c, part in parts]
    else:
        found = _over_changes(parts, read, has)
    own = own_collector(subject.collectors, local)
    now = reads_from(subject.device, subject.collectors, own, asked)
    other = next((c for c in subject.collectors if c.id == now), None)
    if other is None or other in [c for c, _ in parts] or any(map(has, found)):
        return found
    # The window ends before the change, and the one that read it then has nothing.
    return [read(other, window)]


def why_none(subject: Subject, asked: CollectorId | None) -> str:
    """Say why a window has nobody to read an interface from.

    Args:
        subject: The interface's inventory.
        asked: The collector that a person asked for, if any.

    Returns:
        str: Operator words.

    Raises:
        None
    """
    return NOBODY if subject.collectors and asked is None else "no such collector"
