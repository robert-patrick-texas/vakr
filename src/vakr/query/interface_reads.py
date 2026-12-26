"""The rows that one list request has read, so that it reads no interface twice (12.5, E.59 #7).

An order that looks at current values reads many interfaces before it knows
which ones the page shows. What it read is kept, the page reads only what is
still missing, and a row is built only when it is shown. An order by a measured
value compares the samples alone, and reads the states of its page (E.64). What
the reads say of the telemetry is kept too: a list that is empty
because nothing could be read must say so, and not look as if every port were
well (UI-014, invariant 2). An order by traffic or by use of many ports reads their
rates alone (E.66).

Dependencies:
    vakr.query.catalog_index, catalog_views, views: The inventory, the rows, readings.

Safety:
    Bounded by the interfaces in scope (E.29). Lives for one request.

Example:
    >>> RowsRead(None, lambda index, interfaces: ([], Reading("ok", "ok"))).telemetry().value
    'ok'
"""

from collections.abc import Mapping, Sequence
from typing import Protocol

from vakr.domain.ids import InterfaceId
from vakr.domain.interfaces import Interface
from vakr.domain.state import CurrentInterfaceState
from vakr.ports.telemetry.query import PortRates
from vakr.query.catalog_index import CatalogIndex
from vakr.query.catalog_views import InterfaceListRow
from vakr.query.detail_views import LinkView
from vakr.query.views import Reading


class PortsRead(Protocol):
    """What one read holds of some ports; the states are worked out when they are asked for."""

    @property
    def samples(self) -> Mapping[InterfaceId, CurrentInterfaceState]:
        """The newest samples, by ID.

        Args:
            None

        Returns:
            Mapping[InterfaceId, CurrentInterfaceState]: A port without a sample is left out.

        Raises:
            None
        """
        ...

    @property
    def links(self) -> Mapping[InterfaceId, LinkView]:
        """The state of each port now, by ID.

        Args:
            None

        Returns:
            Mapping[InterfaceId, LinkView]: One for each port that was read.

        Raises:
            None
        """
        ...

    def row(self, interface: Interface) -> InterfaceListRow:
        """Build the row of one of the ports.

        Args:
            interface: The port.

        Returns:
            InterfaceListRow: Its row.

        Raises:
            KeyError: If the port was not read.
        """
        ...


class RowReader(Protocol):
    """Reads the ports of one list."""

    def __call__(
        self, index: CatalogIndex, interfaces: Sequence[Interface], /
    ) -> tuple[PortsRead, Reading]:
        """Read ports with their current values.

        Args:
            index: The inventory.
            interfaces: The ports, in output order.

        Returns:
            tuple: What was read of them, and ``ok`` or why values are missing.

        Raises:
            None
        """
        ...

    def rates(
        self, interfaces: Sequence[Interface], /
    ) -> tuple[Mapping[InterfaceId, PortRates], Reading]:
        """Read the rates of the newest samples of ports, and nothing else of them (E.66).

        Args:
            interfaces: The ports.

        Returns:
            tuple: The rates by ID, and ``ok`` or why some are missing.

        Raises:
            None
        """
        ...


class RowsRead:
    """The ports that one request has read, so that it reads none of them twice."""

    def __init__(self, index: CatalogIndex, read: RowReader) -> None:
        """Start with no port.

        Args:
            index: The inventory.
            read: Reads ports with their current values.

        Returns:
            None

        Raises:
            None
        """
        self._index, self._read = index, read
        self._ports: dict[InterfaceId, PortsRead] = {}
        self._rows: dict[InterfaceId, InterfaceListRow] = {}
        self._telemetry: Reading | None = None

    def links(self, interfaces: Sequence[Interface]) -> dict[InterfaceId, LinkView]:
        """Return the states of ports, and read those that are still missing.

        Args:
            interfaces: The ports.

        Returns:
            dict[InterfaceId, LinkView]: By ID.

        Raises:
            None
        """
        missing = [i for i in interfaces if i.id not in self._ports]
        if missing:
            self._ports |= dict.fromkeys((i.id for i in missing), self._fetch(missing))
        return {i.id: self._ports[i.id].links[i.id] for i in interfaces}

    def samples(self, interfaces: Sequence[Interface]) -> dict[InterfaceId, CurrentInterfaceState]:
        """Return the newest samples of ports, without the states that only a row shows (E.64).

        Args:
            interfaces: The ports.

        Returns:
            dict[InterfaceId, CurrentInterfaceState]: By ID; one without a sample is left out.

        Raises:
            None
        """
        found: dict[InterfaceId, CurrentInterfaceState] = {}
        missing = [i for i in interfaces if i.id not in self._ports]
        for ports in {id(p): p for p in self._ports.values()}.values():
            found.update(ports.samples)
        if missing:
            found.update(self._fetch(missing).samples)
        return found

    def rates(self, interfaces: Sequence[Interface]) -> Mapping[InterfaceId, PortRates]:
        """Return the rates of the newest samples of ports, without the rest of them (E.66).

        Args:
            interfaces: The ports.

        Returns:
            Mapping[InterfaceId, PortRates]: By ID; one that could not be read is left out.

        Raises:
            None
        """
        rates, telemetry = self._read.rates(interfaces)
        self._note(telemetry)
        return rates

    def _note(self, telemetry: Reading) -> None:
        """Keep what a read says of the telemetry.

        Args:
            telemetry: ``ok``, or why values are missing.

        Returns:
            None

        Raises:
            None
        """
        # Trouble that one read met stays: a later read that needed nothing is no cure.
        if self._telemetry is None or self._telemetry.value == "ok":
            self._telemetry = telemetry

    def _fetch(self, interfaces: Sequence[Interface]) -> PortsRead:
        """Read ports, and keep what the read says of the telemetry.

        Args:
            interfaces: The ports.

        Returns:
            PortsRead: What was read.

        Raises:
            None
        """
        ports, telemetry = self._read(self._index, interfaces)
        self._note(telemetry)
        return ports

    def of(self, interfaces: Sequence[Interface]) -> list[InterfaceListRow]:
        """Return rows, and read the ports that are still missing.

        Args:
            interfaces: The interfaces, in output order.

        Returns:
            list[InterfaceListRow]: Their rows, in the same order.

        Raises:
            None
        """
        self.links(interfaces)
        for i in interfaces:
            if i.id not in self._rows:
                self._rows[i.id] = self._ports[i.id].row(i)
        return [self._rows[i.id] for i in interfaces]

    def telemetry(self) -> Reading:
        """Say whether current values could be read.

        Args:
            None

        Returns:
            Reading: What the reads said; with no read so far, what an empty one says.

        Raises:
            None
        """
        return self._telemetry or self._read(self._index, ())[1]
