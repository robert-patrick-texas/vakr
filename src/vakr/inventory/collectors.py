"""The collectors that a device's entry turns off, or leaves to ping only (MPOS-009, E.88).

A file, a CSV row and an edit name collectors in two lists:
``collectors_off`` and ``collectors_ping_only``. A collector in neither is On.
``read_names`` turns each text into the exact name of a collector, so that two
words for one collector are no change. ``choices_of`` turns the names into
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

OFF, PING_ONLY = "collectors_off", "collectors_ping_only"
COLLECTOR_LISTS = (OFF, PING_ONLY)
"""The two lists of an entry; they are also the fields of an edit."""

OFF_EVERYWHERE = "Off at every collector; use Disabled to stop polling"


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
    """An entry whose two lists were read against the collectors that vakr knows.

    Attributes:
        entry: The entry, with the exact names of the collectors, sorted.
        problems: Why the entry can't be applied.
        unknown: Each text that names no collector, or several; the entry leaves it out.
    """

    entry: DeviceEntry
    problems: tuple[Issue, ...] = ()
    unknown: tuple[Issue, ...] = ()


def read_names(
    entry: DeviceEntry, collectors: Sequence[Collector], stored: StoredDevice | None,
    *, row: bool = False,
) -> ReadEntry:  # fmt: skip
    """Read both lists of an entry.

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
    if not (entry.collectors_off or entry.collectors_ping_only or (row and stored and given)):
        return ReadEntry(entry)
    names: dict[str, set[str]] = {}
    unknown: list[Issue] = []
    for key in COLLECTOR_LISTS:
        names[key] = set()
        for text in getattr(entry, key):
            try:
                names[key].add(find_collector(text, collectors).name)
            except ValidationError as exc:
                unknown.append(Issue(f"{entry.at}.{key}", str(exc)))
    if stored is not None and (row or unknown):
        _keep(names, stored, COLLECTOR_LISTS if not row else
              [key for key in COLLECTOR_LISTS if key not in given])  # fmt: skip
    problems = []
    if both := sorted(names[OFF] & names[PING_ONLY]):
        problems.append(Issue(f"{entry.at}.{PING_ONLY}", f"{', '.join(both)}: in {OFF} too"))
    if collectors and names[OFF] >= {c.name for c in collectors}:
        # A mistyped name keeps a stored Off, so it may be what is wrong. An import names it itself.
        problems += [Issue(f"{entry.at}.{OFF}", OFF_EVERYWHERE), *(() if row else unknown)]
    read = replace(
        entry, collectors_off=tuple(sorted(names[OFF])),
        collectors_ping_only=tuple(sorted(names[PING_ONLY])),
        given=entry.given.union(COLLECTOR_LISTS) if row and stored else entry.given,
    )  # fmt: skip
    return ReadEntry(read, tuple(problems), tuple(unknown))


def _keep(names: dict[str, set[str]], stored: StoredDevice, keys: Sequence[str]) -> None:
    """Keep the stored choice of each collector that an entry does not name.

    Args:
        names: The names of both lists as the entry has them; changed in place.
        stored: The stored device.
        keys: The lists that keep theirs.

    Returns:
        None

    Raises:
        None
    """
    named = names[OFF] | names[PING_ONLY]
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
