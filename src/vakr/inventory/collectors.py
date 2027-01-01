"""The collectors that a device's entry turns off, or leaves to ping only (MPOS-009, E.88).

A file, a CSV row and an edit name collectors in two lists:
``collectors_off`` and ``collectors_ping_only``. A collector in neither is On.
``read_names`` turns each text into the exact name of a collector, so that two
words for one collector are no change. ``choices_of`` turns the names into
the choices that a device stores, each with its time. A record of a
collector that is not expected to poll (``Collector.enabled``) is left out on
the way in and on the way out, and a choice for it stays as it is stored.

Dependencies:
    vakr.domain: The finder of a collector, and the choices of a device.

Safety:
    Pure, apart from the read of the collectors in ``choices_of``.

Example:
    >>> read_names(DeviceEntry("devices[0]", "edge1", "192.0.2.1"), ()).problems
    ()
"""

from collections.abc import Sequence
from dataclasses import dataclass, replace
from datetime import datetime

from vakr.domain.catalog import Collector
from vakr.domain.collector_choice import CollectorChoice, CollectorMode, chosen
from vakr.domain.collector_finder import find_collector
from vakr.domain.errors import ValidationError
from vakr.inventory.errors import InventoryError, Issue
from vakr.inventory.model import DeviceEntry
from vakr.inventory.reads import expected_collectors
from vakr.inventory.snapshot import StoredDevice
from vakr.ports.metadata import MetadataUnitOfWork

OFF, PING_ONLY = "collectors_off", "collectors_ping_only"
COLLECTOR_LISTS = (OFF, PING_ONLY)
"""The two lists of an entry; they are also the fields of an edit."""

OFF_EVERYWHERE = "Off at every collector; use Disabled to stop polling"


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
    entry: DeviceEntry, collectors: Sequence[Collector], held: StoredDevice | None = None
) -> ReadEntry:
    """Read both lists of an entry.

    Args:
        entry: The entry.
        collectors: The collectors that are expected to poll.
        held: The stored device, for a row that changes only what it gives: a list that the
            row leaves out keeps its names, less those that the other list takes.

    Returns:
        ReadEntry: The entry with exact names, and what is wrong.

    Raises:
        None
    """
    given = entry.given.intersection(COLLECTOR_LISTS)
    if not (entry.collectors_off or entry.collectors_ping_only or (held and given)):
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
    if held is not None:
        for key, other in (COLLECTOR_LISTS, COLLECTOR_LISTS[::-1]):
            if key not in given:
                names[key] = set(getattr(held, key)) - names[other]
    problems = []
    if both := sorted(names[OFF] & names[PING_ONLY]):
        problems.append(Issue(f"{entry.at}.{PING_ONLY}", f"{', '.join(both)}: in {OFF} too"))
    if collectors and names[OFF] >= {c.name for c in collectors}:
        problems.append(Issue(f"{entry.at}.{OFF}", OFF_EVERYWHERE))
    read = replace(
        entry, collectors_off=tuple(sorted(names[OFF])),
        collectors_ping_only=tuple(sorted(names[PING_ONLY])),
        given=entry.given.union(COLLECTOR_LISTS) if held is not None else entry.given,
    )  # fmt: skip
    return ReadEntry(read, tuple(problems), tuple(unknown))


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
    uow: MetadataUnitOfWork, held: tuple[CollectorChoice, ...], entry: DeviceEntry, at: datetime
) -> tuple[CollectorChoice, ...]:
    """Return the choices that a device stores, as its entry names them.

    Args:
        uow: The open unit of work; it is read only where a choice is or was made.
        held: The choices that the device has.
        entry: The entry with exact names (``read_names``).
        at: When the change is made (UTC).

    Returns:
        tuple[CollectorChoice, ...]: The choices; a mode that holds already keeps its time.

    Raises:
        StorageError: If the store fails.
    """
    if not (held or entry.collectors_off or entry.collectors_ping_only):
        return held
    for c in expected_collectors(uow):
        mode = CollectorMode.ON
        if c.name in entry.collectors_off:
            mode = CollectorMode.OFF
        elif c.name in entry.collectors_ping_only:
            mode = CollectorMode.PING
        held = chosen(held, c.id, mode, at)
    return held
