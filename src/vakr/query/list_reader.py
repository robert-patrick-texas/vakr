"""Current values of a cross-device interface list, from one position (12.5, E.59 #7, E.66).

``list_rows`` returns the reader of one request. It reads the newest samples of many ports in
one read and builds rows with ``interface_page.PortPage``, so the global list says
exactly what the device screen says about an interface. An order by traffic or by use reads
the rates alone.

Dependencies:
    vakr.query.port_samples, interface_page, catalog_scope: The reads, the rows, refs.
    vakr.query.interface_reads: What a list asks of a reader.

Safety:
    Bounded per device (E.29); a telemetry problem leaves every value "—"
    with the reason and is reported once in the view's ``telemetry``.

Example:
    >>> _reading(None).value, _reading("no telemetry database yet").value
    ('ok', 'unavailable')
"""

from collections.abc import Callable, Mapping, Sequence
from datetime import datetime
from functools import cached_property, partial

from vakr.domain.catalog import Collector
from vakr.domain.ids import InterfaceId
from vakr.domain.interfaces import Interface
from vakr.domain.state import CurrentInterfaceState
from vakr.ports.telemetry import TelemetryBackend
from vakr.ports.telemetry.query import PortRates
from vakr.query.catalog_index import CatalogIndex
from vakr.query.catalog_order import OK
from vakr.query.catalog_scope import interface_ref
from vakr.query.catalog_views import InterfaceListRow
from vakr.query.detail_views import LinkView
from vakr.query.interface_page import PageRead, PortPage
from vakr.query.interface_reads import RowReader
from vakr.query.port_samples import SeenPorts
from vakr.query.settings import QuerySettings
from vakr.query.views import Reading

_NO_COLLECTOR = "no collector has been registered yet"


class _Ports:
    """The ports of one read, with the names that a list of many devices shows."""

    def __init__(self, index: CatalogIndex, samples: Mapping[InterfaceId, CurrentInterfaceState],
                 page: Callable[[], PortPage]) -> None:  # fmt: skip
        """Bind the read.

        Args:
            index: The inventory.
            samples: The newest samples.
            page: Reads what the states and the rows need beside them; called once at most.

        Returns:
            None

        Raises:
            None
        """
        self._index, self.samples, self._open = index, samples, page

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
                                i.if_index, i.annotation.display_rank)  # fmt: skip


class _Reader:
    """The ``RowReader`` of one request: one position's current values."""

    def __init__(
        self, telemetry: Callable[[], TelemetryBackend] | None, collector: Collector | None,
        now: datetime, settings: QuerySettings, seen: SeenPorts,
    ) -> None:  # fmt: skip
        """Bind the request; see ``list_rows``.

        Args:
            telemetry: Opens a telemetry view, or ``None``.
            collector: The position, or ``None`` when none exists.
            now: Reference time (UTC).
            settings: Bounds.
            seen: What the request, or the answer that it is part of, has read already.

        Returns:
            None

        Raises:
            None
        """
        self._telemetry, self._collector, self._now = telemetry, collector, now
        self._settings, self._seen = settings, seen
        self._states: dict[InterfaceId, CurrentInterfaceState] = {}

    def __call__(
        self, index: CatalogIndex, interfaces: Sequence[Interface]
    ) -> tuple[_Ports, Reading]:
        """Read the current values of some interfaces.

        Args:
            index: The inventory.
            interfaces: The interfaces, in output order.

        Returns:
            tuple: What was read of them, and ``ok`` or why values are missing.

        Raises:
            None
        """
        collector, states, problem = self._collector, self._states, _NO_COLLECTOR
        if collector is not None:
            most = self._settings.limits.max_device_interfaces
            found, problem = self._seen.read(
                self._telemetry, interfaces, collector.id, self._now, most
            )
            states.update(found)
        page = PageRead(self._telemetry, collector, self._now, self._settings, problem,
                        index.collectors)  # fmt: skip
        ports = _Ports(index, states,
                       partial(PortPage, page, interfaces, index.devices, states))  # fmt: skip
        return ports, _reading(problem)

    def rates(
        self, interfaces: Sequence[Interface]
    ) -> tuple[Mapping[InterfaceId, PortRates], Reading]:
        """Read the rates of the newest samples of some interfaces (E.66).

        Args:
            interfaces: The interfaces.

        Returns:
            tuple: The rates by ID, and ``ok`` or why some are missing.

        Raises:
            None
        """
        if self._collector is None:
            return {}, _reading(_NO_COLLECTOR)
        most = self._settings.limits.max_device_interfaces
        rates, problem = self._seen.rates(
            self._telemetry, interfaces, self._collector.id, self._now, most
        )
        return rates, _reading(problem)


def _reading(problem: str | None) -> Reading:
    """Say whether current values could be read.

    Args:
        problem: Why some are missing, if they are.

    Returns:
        Reading: ``ok``, or the reason.

    Raises:
        None
    """
    return OK if problem is None else Reading(f"unavailable: {problem}", "unavailable", problem)


def list_rows(
    telemetry: Callable[[], TelemetryBackend] | None,
    collector: Collector | None,
    now: datetime,
    settings: QuerySettings,
    seen: SeenPorts | None = None,
) -> RowReader:
    """Return a reader of list rows with one position's current values, for one request.

    Args:
        telemetry: Opens a telemetry view, or ``None``.
        collector: The position, or ``None`` when none exists.
        now: Reference time (UTC).
        settings: Bounds.
        seen: What one answer has read already, so that its lists read each port once.

    Returns:
        RowReader: Builds rows for given interfaces, plus the telemetry reading.

    Raises:
        None
    """
    # A request that reads again keeps what it has (E.59 #7), and the lists of one answer
    # share it (E.61 #13).
    known = SeenPorts() if seen is None else seen
    return _Reader(telemetry, collector, now, settings, known)
