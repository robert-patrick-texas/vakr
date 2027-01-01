"""The collectors that a device's entry turns off, or leaves to ping only (MPOS-009, E.88).

A file, a CSV row and an edit name collectors in the lists ``collectors_off``,
``collectors_ping_only`` and ``collectors_on``. A collector that no list names
has its start mode (``Collector.starts``, MPOS-013), which is On unless a
person set another. ``read_names`` is the one place that gives it: for a new
device, and for one of the file at each apply. It turns each text into the
exact name of a collector, too, so that two words for one collector are no
change. ``choices_of`` turns the names into
the choices that a device stores, each with its time. A record of a
collector that is not expected to poll (``Collector.enabled``) is left out on
the way in and on the way out, and a choice for it stays as it is stored.
What a file says of a collector that vakr does not know waits, and the device
keeps the choices that it has until then.

Dependencies:
    vakr.domain: The finder of a collector, and the choices of a device.

Safety:
    Pure: the caller reads the collectors, once for all its devices.

Example:
    >>> read_names(DeviceEntry("devices[0]", "edge1", "192.0.2.1"), (), None).problems
    ()
"""

from collections.abc import Sequence
from dataclasses import dataclass, replace
from datetime import datetime

from vakr.domain.catalog import Collector
from vakr.domain.collector_choice import CollectorChoice, CollectorMode, chosen
from vakr.domain.collector_finder import find_collector
from vakr.domain.errors import ValidationError
from vakr.domain.inventory import Device
from vakr.inventory.errors import InventoryError, Issue
from vakr.inventory.model import DeviceEntry
from vakr.inventory.snapshot import StoredDevice

OFF, PING_ONLY, ON = "collectors_off", "collectors_ping_only", "collectors_on"
COLLECTOR_LISTS = (OFF, PING_ONLY, ON)
"""The lists of an entry; they are also the fields of an edit."""

_SAYS_NOTHING = DeviceEntry("device", "", "")

OFF_EVERYWHERE = "Off at every collector; use Disabled to stop polling"
STARTS_OFF = "{} starts Off, so nobody would poll it; `collectors_on` turns a collector on"


def off_everywhere(device: Device, collectors: Sequence[Collector]) -> bool:
    """Tell whether no collector polls a device, by what people chose.

    Args:
        device: The device.
        collectors: The collectors that are expected to poll.

    Returns:
        bool: True also where there are none.

    Raises:
        None
    """
    return all(device.mode_at(c.id) is CollectorMode.OFF for c in collectors)


@dataclass(frozen=True, slots=True)
class ReadEntry:
    """An entry whose lists were read against the collectors that vakr knows.

    Attributes:
        entry: The entry, with the exact names of the collectors, sorted. Each collector that is
            not On for the device is in one of the two first lists.
        problems: Why the entry can't be applied.
        unknown: Each text that names no collector, or several; the entry leaves it out.
        stopped: The collectors whose start mode, Off, leaves the device with no collector.
    """

    entry: DeviceEntry
    problems: tuple[Issue, ...] = ()
    unknown: tuple[Issue, ...] = ()
    stopped: tuple[str, ...] = ()


def read_names(
    entry: DeviceEntry, collectors: Sequence[Collector], stored: StoredDevice | None,
    *, row: bool = False,
) -> ReadEntry:  # fmt: skip
    """Read the lists of an entry, and give each collector that none names its start mode.

    Args:
        entry: The entry.
        collectors: The collectors that are expected to poll.
        stored: The device as it is stored, if it is. While a text names no collector, each
            collector that the entry does not name keeps its choice.
        row: The entry is a row of an import, which changes only what it gives: a list that it
            leaves out keeps its names, less those that the other list takes.

    Returns:
        ReadEntry: The entry with exact names, and what is wrong.

    Raises:
        None
    """
    given = entry.given.intersection(COLLECTOR_LISTS)
    if row and stored and not given:
        return ReadEntry(entry)  # the row says nothing of a collector, so the choices stay
    some = any(getattr(entry, key) for key in COLLECTOR_LISTS)
    if not (some or (row and stored) or any(c.starts is not CollectorMode.ON for c in collectors)):
        return ReadEntry(entry)
    names, unknown = _named(entry, collectors)
    if stored is not None and (row or unknown):
        _keep(names, stored, COLLECTOR_LISTS if not row else
              [key for key in COLLECTOR_LISTS if key not in given])  # fmt: skip
    problems = _twice(entry, names)
    said = set(names[OFF])
    _start(names, collectors)
    nobody = bool(collectors) and names[OFF] >= {c.name for c in collectors}
    stopped = tuple(sorted(names[OFF] - said)) if nobody else ()
    if stopped:
        problems.append(Issue(f"{entry.at}.{ON}", STARTS_OFF.format(" and ".join(stopped))))
    elif nobody:
        # A mistyped name keeps a stored Off, so it may be what is wrong. An import names it itself.
        problems += [Issue(f"{entry.at}.{OFF}", OFF_EVERYWHERE), *(() if row else unknown)]
    read = replace(
        entry, collectors_off=tuple(sorted(names[OFF])),
        collectors_ping_only=tuple(sorted(names[PING_ONLY])),
        collectors_on=tuple(sorted(names[ON])),
        given=entry.given.union(COLLECTOR_LISTS) if row and stored else entry.given,
    )  # fmt: skip
    return ReadEntry(read, tuple(problems), tuple(unknown), stopped)


def _named(
    entry: DeviceEntry, collectors: Sequence[Collector]
) -> tuple[dict[str, set[str]], list[Issue]]:
    """Find the collector that each text of the lists names.

    Args:
        entry: The entry.
        collectors: The collectors that are expected to poll.

    Returns:
        tuple[dict[str, set[str]], list[Issue]]: The exact names by list, and each text that
        names no collector, or several.

    Raises:
        None
    """
    names: dict[str, set[str]] = {key: set() for key in COLLECTOR_LISTS}
    unknown: list[Issue] = []
    for key in COLLECTOR_LISTS:
        for text in getattr(entry, key):
            try:
                names[key].add(find_collector(text, collectors).name)
            except ValidationError as exc:
                unknown.append(Issue(f"{entry.at}.{key}", str(exc)))
    return names, unknown


def _twice(entry: DeviceEntry, names: dict[str, set[str]]) -> list[Issue]:
    """Refuse a collector that two lists name.

    Args:
        entry: The entry.
        names: The names of the lists.

    Returns:
        list[Issue]: One for each such pair of lists.

    Raises:
        None
    """
    return [Issue(f"{entry.at}.{key}", f"{', '.join(sorted(both))}: in {other} too")
            for key, other in ((PING_ONLY, OFF), (ON, OFF), (ON, PING_ONLY))
            if (both := names[key] & names[other])]  # fmt: skip


def _start(names: dict[str, set[str]], collectors: Sequence[Collector]) -> None:
    """Give each collector that no list names its start mode (MPOS-013).

    Args:
        names: The names of the lists; changed in place.
        collectors: The collectors that are expected to poll.

    Returns:
        None

    Raises:
        None
    """
    named = names[OFF] | names[PING_ONLY] | names[ON]
    for c in collectors:
        if c.starts is not CollectorMode.ON and c.name not in named:
            names[OFF if c.starts is CollectorMode.OFF else PING_ONLY].add(c.name)


def _keep(names: dict[str, set[str]], stored: StoredDevice, keys: Sequence[str]) -> None:
    """Keep the stored choice of each collector that an entry does not name.

    Args:
        names: The names of the lists as the entry has them; changed in place.
        stored: The stored device.
        keys: The lists that keep theirs.

    Returns:
        None

    Raises:
        None
    """
    named = names[OFF] | names[PING_ONLY] | names[ON]
    for key in keys:
        names[key] |= set(getattr(stored, key)) - named


def with_mode(
    stored: StoredDevice, name: str, mode: CollectorMode, collectors: Sequence[Collector]
) -> dict[str, list[str]]:
    """Return a device's two lists with one collector's mode changed, and every other as it was.

    Args:
        stored: The device.
        name: The collector's exact name.
        mode: Its new mode.
        collectors: The collectors that are expected to poll.

    Returns:
        dict[str, list[str]]: Both lists, each sorted.

    Raises:
        InventoryError: If the device would be Off at every collector.
    """
    lists = {OFF: set(stored.collectors_off), PING_ONLY: set(stored.collectors_ping_only)}
    for key, held in ((OFF, CollectorMode.OFF), (PING_ONLY, CollectorMode.PING)):
        lists[key] -= {name}
        if mode is held:
            lists[key] |= {name}
    if lists[OFF] >= {c.name for c in collectors}:
        raise InventoryError("device", [Issue(OFF, OFF_EVERYWHERE)])
    return {key: sorted(names) for key, names in lists.items()}


def choices_of(
    held: tuple[CollectorChoice, ...], entry: DeviceEntry, collectors: Sequence[Collector],
    at: datetime,
) -> tuple[CollectorChoice, ...]:  # fmt: skip
    """Return the choices that a device stores, as its entry names them.

    Args:
        held: The choices that the device has.
        entry: The entry with exact names (``read_names``).
        collectors: The collectors that are expected to poll.
        at: When the change is made (UTC).

    Returns:
        tuple[CollectorChoice, ...]: The choices; a mode that holds already keeps its time.

    Raises:
        None
    """
    for c in collectors:
        mode = CollectorMode.ON
        if c.name in entry.collectors_off:
            mode = CollectorMode.OFF
        elif c.name in entry.collectors_ping_only:
            mode = CollectorMode.PING
        held = chosen(held, c.id, mode, at)
    return held


def start_choices(collectors: Sequence[Collector], at: datetime) -> tuple[CollectorChoice, ...]:
    """Return what a new device stores that says nothing of any collector (MPOS-013).

    Args:
        collectors: The collectors that are expected to poll.
        at: When the device is added (UTC).

    Returns:
        tuple[CollectorChoice, ...]: The start mode of each collector that does not start On.

    Raises:
        None
    """
    return choices_of((), read_names(_SAYS_NOTHING, collectors, None).entry, collectors, at)
