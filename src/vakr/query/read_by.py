"""Whose current values a list, a ranking or a page shows of each device (MPOS-008, E.87).

One collector's figures stand for the whole answer: that of the person who asked, else
this node's own. Where that one does not read a device, and nobody asked for it, the rows
of that device come from the first collector that does (``reads_from``), and say so.
Without a choice there is no such device, and ``groups`` gives one group: the reads are
then those of an answer from one collector.

Dependencies:
    vakr.query.catalog_index, reads_from: The inventory, and the rule.

Safety:
    Pure. A device that nobody reads by SNMP has no collector and no value, never 0.

Example:
    >>> ReadBy(None, {}).groups([])
    [(None, [])]
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field

from vakr.domain.catalog import Collector
from vakr.domain.ids import CollectorId, DeviceId
from vakr.domain.interfaces import Interface
from vakr.query.catalog_index import CatalogIndex
from vakr.query.history_context import pick_collector
from vakr.query.reads_from import reads_from

NOBODY = "no collector reads this device by SNMP"
"""Why the ports of a device have no values when each collector only pings it, or is Off."""


@dataclass(frozen=True, slots=True)
class ReadBy:
    """Which collector's figures an answer shows.

    Attributes:
        usual: The collector of the answer; ``None`` when there is none.
        others: The devices that it does not read, each with the collector that does, or
            ``None`` where nobody does. Empty when a person asked for one collector.
    """

    usual: Collector | None
    others: Mapping[DeviceId, Collector | None] = field(default_factory=dict)

    def of(self, device: DeviceId) -> Collector | None:
        """Return the collector whose figures of a device count.

        Args:
            device: The device.

        Returns:
            Collector | None: The collector; ``None`` where nobody reads it.

        Raises:
            None
        """
        return self.others.get(device, self.usual)

    def mark(self, device: DeviceId) -> tuple[str | None, CollectorId | None]:
        """Name the collector of a device that the collector of the answer does not read.

        Args:
            device: The device.

        Returns:
            tuple[str | None, CollectorId | None]: Its position and its ID; ``None`` for a device
            of the answer's own collector, and for one that nobody reads.

        Raises:
            None
        """
        other = self.others.get(device)
        return (other.position, other.id) if other else (None, None)

    def lacking(self, device: DeviceId) -> str:
        """Say whose samples a window lacks.

        Args:
            device: The device of a port without any.

        Returns:
            str: Operator words.

        Raises:
            None
        """
        collector = self.of(device)
        return f"no samples from {collector.position} in the window" if collector else NOBODY

    def groups(
        self, interfaces: Sequence[Interface]
    ) -> list[tuple[Collector | None, Sequence[Interface]]]:
        """Group ports by the collector to read them from.

        Args:
            interfaces: The ports.

        Returns:
            list[tuple[Collector | None, Sequence[Interface]]]: The groups, each in the order
            given; at least one, and only one where no device needs another collector.

        Raises:
            None
        """
        if not self.others:
            return [(self.usual, interfaces)]
        found: dict[CollectorId | None, tuple[Collector | None, list[Interface]]] = {}
        for i in interfaces:
            collector = self.of(i.device_id)
            found.setdefault(collector.id if collector else None, (collector, []))[1].append(i)
        return list(found.values()) or [(self.usual, interfaces)]


def read_by(index: CatalogIndex, asked: CollectorId | None, local: str) -> ReadBy:
    """Choose the collector of an answer, and find the devices that need another one.

    Args:
        index: The inventory.
        asked: The collector that a person asked for, if any: then every row is from it.
        local: This node's own collector, by name.

    Returns:
        ReadBy: The choice. The device records alone are looked at, and only those with a
        choice are judged.

    Raises:
        None
    """
    usual = pick_collector(index.collectors, asked, local)
    if asked is not None or usual is None:
        return ReadBy(usual)
    by_id = {c.id: c for c in index.collectors}
    others: dict[DeviceId, Collector | None] = {}
    for device in index.devices.values():
        if not device.collector_choices:
            continue
        reader = reads_from(device, index.collectors, usual.id)
        if reader != usual.id:
            others[device.id] = None if reader is None else by_id[reader]
    return ReadBy(usual, others)
