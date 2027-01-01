"""The name of a collector that a person retires, and the one it gets back (MPOS-012, E.89).

A collector that is gone for good keeps its record, because every observation names its ID. Its
name must be free for the node that is built in its place. So the retired record takes a name of
its own, with the day, and its position stays.

Dependencies:
    vakr.domain.catalog: The record.

Safety:
    Pure. ``scheduler.collector_name`` allows neither a space nor a bracket, so no collector in
    use can have the name of a retired one.

Example:
    >>> from datetime import UTC, date, datetime
    >>> from vakr.domain.ids import CollectorId, new_id
    >>> from vakr.domain.ownership import API_MANAGED
    >>> west = Collector(new_id(CollectorId), "west", "west", API_MANAGED)
    >>> gone = retired(west, datetime(2027, 1, 1, 9, tzinfo=UTC), date(2027, 1, 1), ())
    >>> gone.name, name_before(gone), restored(gone) == west
    ('west (retired 2027-01-01)', 'west', True)
"""

import itertools
from collections.abc import Collection
from dataclasses import replace
from datetime import date, datetime

from vakr.domain.catalog import Collector

_MARK = " (retired "


def retired(collector: Collector, at: datetime, day: date, taken: Collection[str]) -> Collector:
    """Return a collector as it is once it is retired.

    Args:
        collector: The collector, in use.
        at: When it is retired (UTC).
        day: The day to put in its name, in the time zone that people read.
        taken: The names of every collector: a second one of a name on a day gets a number.

    Returns:
        Collector: The record, with a name that no other one has.

    Raises:
        None
    """
    base = f"{collector.name}{_MARK}{day.isoformat()}"
    names = itertools.chain((f"{base})",), (f"{base}, {n})" for n in itertools.count(2)))
    name = next(n for n in names if n not in taken)
    return replace(collector, name=name, enabled=False, retired_at=at)


def is_retired_name(name: str) -> bool:
    """Tell whether a name is one that only a retired collector gets.

    Args:
        name: The name.

    Returns:
        bool: True for such a name.

    Raises:
        None
    """
    return _MARK in name


def name_before(collector: Collector) -> str:
    """Return the name that a collector had before it was retired.

    Args:
        collector: The collector.

    Returns:
        str: The name; that of a collector in use is its own.

    Raises:
        None
    """
    if collector.retired_at is None:
        return collector.name
    return collector.name.rpartition(_MARK)[0] or collector.name


def restored(collector: Collector) -> Collector:
    """Return a retired collector as it is once it is in use again, under its old name.

    Args:
        collector: The retired collector.

    Returns:
        Collector: The record.

    Raises:
        None
    """
    return replace(collector, name=name_before(collector), enabled=True, retired_at=None)
