"""The ports that a list has read, with their states and rows (12.5, E.64, E.87 #2).

``ReadPorts`` are the ports that one collector gave. ``MixedPorts`` puts those of several
collectors together, each port from one of them. Both are a ``PortsRead``.

Dependencies:
    vakr.query.interface_page, catalog_scope: The states and the rows, and the names.

Safety:
    Read-only. The states are read once, when a list first asks for them.

Example:
    >>> MixedPorts([]).links
    {}
"""

from collections.abc import Callable, Mapping, Sequence
from functools import cached_property

from vakr.domain.ids import InterfaceId
from vakr.domain.interfaces import Interface
from vakr.domain.state import CurrentInterfaceState
from vakr.query.catalog_index import CatalogIndex
from vakr.query.catalog_scope import interface_ref
from vakr.query.catalog_views import InterfaceListRow
from vakr.query.detail_views import LinkView
from vakr.query.interface_page import PortPage


class ReadPorts:
    """The ports of one read, with the names that a list of many devices shows."""

    def __init__(self, index: CatalogIndex, samples: Mapping[InterfaceId, CurrentInterfaceState],
                 page: Callable[[], PortPage], position: str | None = None) -> None:  # fmt: skip
        """Bind the read.

        Args:
            index: The inventory.
            samples: The newest samples.
            page: Reads what the states and the rows need beside them; called once at most.
            position: The collector that gave them, where it is not that of the answer.

        Returns:
            None

        Raises:
            None
        """
        self._index, self.samples, self._open = index, samples, page
        self._position = position

    @cached_property
    def _page(self) -> PortPage:
        """The states of the ports, read when first asked for.

        Args:
            None

        Returns:
            PortPage: The states.

        Raises:
            None
        """
        return self._open()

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
        return self._page.links

    def row(self, interface: Interface) -> InterfaceListRow:
        """Build the row of one port.

        Args:
            interface: One of the ports that were read.

        Returns:
            InterfaceListRow: Its row.

        Raises:
            KeyError: If the port was not read.
        """
        i = interface
        return InterfaceListRow(interface_ref(self._index, i), self._page.row(i), i.addresses,
                                i.if_index, i.annotation.display_rank, self._position)  # fmt: skip


class MixedPorts:
    """The ports of one read that came from two collectors or more, each port from one (E.87 #2)."""

    def __init__(self, parts: Sequence[tuple[ReadPorts, Sequence[Interface]]]) -> None:
        """Bind the parts.

        Args:
            parts: What each collector gave, with its ports.

        Returns:
            None

        Raises:
            None
        """
        self._parts = [ports for ports, _ in parts]
        self._of = {i.id: ports for ports, mine in parts for i in mine}

    @property
    def samples(self) -> Mapping[InterfaceId, CurrentInterfaceState]:
        """The newest samples, by ID.

        Args:
            None

        Returns:
            Mapping[InterfaceId, CurrentInterfaceState]: A port without one is left out.

        Raises:
            None
        """
        return {i: sample for ports in self._parts for i, sample in ports.samples.items()}

    @cached_property
    def links(self) -> Mapping[InterfaceId, LinkView]:
        """The state of each port now, by ID.

        Args:
            None

        Returns:
            Mapping[InterfaceId, LinkView]: One for each port that was read.

        Raises:
            None
        """
        return {i: link for ports in self._parts for i, link in ports.links.items()}

    def row(self, interface: Interface) -> InterfaceListRow:
        """Build the row of one port.

        Args:
            interface: One of the ports that were read.

        Returns:
            InterfaceListRow: Its row.

        Raises:
            KeyError: If the port was not read.
        """
        return self._of[interface.id].row(interface)
