"""The rows that one list request has read, so that it reads no interface twice (12.5, E.59 #7).

An order that looks at current values reads many interfaces before it knows
which ones the page shows. What it read is kept, the page reads only what is
still missing, and a row is built only when it is shown or its values are
compared. What the reads say of the telemetry is kept too: a list that is empty
because nothing could be read must say so, and not look as if every port were
well (UI-014, invariant 2).

Dependencies:
    vakr.query.catalog_index, catalog_views, views: The inventory, the rows, readings.

Safety:
    Bounded by the interfaces in scope (E.29). Lives for one request.

Example:
    >>> RowsRead(None, lambda index, interfaces: ([], Reading("ok", "ok"))).telemetry().value
    'ok'
"""

from collections.abc import Callable, Mapping, Sequence
from typing import Protocol

from vakr.domain.ids import InterfaceId
from vakr.domain.interfaces import Interface
from vakr.query.catalog_index import CatalogIndex
from vakr.query.catalog_views import InterfaceListRow
from vakr.query.detail_views import LinkView
from vakr.query.views import Reading


class PortsRead(Protocol):
    """What one read holds of some ports."""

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


type RowReader = Callable[[CatalogIndex, Sequence[Interface]], tuple[PortsRead, Reading]]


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
            ports, telemetry = self._read(self._index, missing)
            self._ports |= dict.fromkeys((i.id for i in missing), ports)
            # Trouble that one read met stays: a later read that needed nothing is no cure.
            if self._telemetry is None or self._telemetry.value == "ok":
                self._telemetry = telemetry
        return {i.id: self._ports[i.id].links[i.id] for i in interfaces}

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
