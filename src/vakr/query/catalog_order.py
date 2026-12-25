"""Requests and current values of cross-device interface lists (12.5, API-005).

``InterfaceListRequest`` bounds a list request: offset paging, 1 to 500
rows, search text of at most 256 characters (SEC-019). The orders are in
``vakr.query.interface_sorts``.
``list_rows`` reads one position's current samples in one read and
builds rows with ``interface_page.PortPage``, so the global list says
exactly what the device screen says about an interface.

Dependencies:
    vakr.query.detail, interface_page, catalog_scope: State reads, rows, refs.
    vakr.query.history_limits: The search-text bound (E.29).

Safety:
    Bounded per device (E.29); a telemetry problem leaves every value "—"
    with the reason and is reported once in the view's ``telemetry``.

Example:
    >>> InterfaceSort.PRIORITY.value, InterfaceSort.UTILIZATION.value
    ('priority', 'utilization')
"""

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import datetime
from functools import cached_property, partial

from vakr.domain.catalog import Collector
from vakr.domain.checks import require_int
from vakr.domain.errors import ValidationError
from vakr.domain.ids import CollectorId, InterfaceId
from vakr.domain.interfaces import Interface
from vakr.domain.paging import DEFAULT_PAGE_LIMIT, MAX_PAGE_LIMIT
from vakr.domain.state import CurrentInterfaceState
from vakr.logic.link_state import LinkWord
from vakr.ports.telemetry import TelemetryBackend
from vakr.query.catalog_index import CatalogIndex
from vakr.query.catalog_scope import InterfaceScope, interface_ref
from vakr.query.catalog_views import InterfaceListRow
from vakr.query.detail_views import LinkView
from vakr.query.history_limits import SEARCH_TEXT_MAX
from vakr.query.interface_page import PageRead, PortPage
from vakr.query.interface_reads import RowReader
from vakr.query.interface_sorts import InterfaceSort
from vakr.query.port_samples import SeenPorts
from vakr.query.settings import QuerySettings
from vakr.query.views import Reading

OK = Reading("ok", "ok")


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
    states: dict[InterfaceId, CurrentInterfaceState] = {}

    def read(index: CatalogIndex, interfaces: Sequence[Interface]) -> tuple[_Ports, Reading]:
        """Read the current values of some interfaces.

        Args:
            index: The inventory.
            interfaces: The interfaces, in output order.

        Returns:
            tuple: What was read of them, and ``ok`` or why values are missing.

        Raises:
            None
        """
        problem = None if collector else "no collector has been registered yet"
        if collector is not None:
            most = settings.limits.max_device_interfaces
            found, problem = known.read(telemetry, interfaces, collector.id, now, most)
            states.update(found)
        page = PageRead(telemetry, collector, now, settings, problem, index.collectors)
        ports = _Ports(index, states,
                       partial(PortPage, page, interfaces, index.devices, states))  # fmt: skip
        return ports, OK if problem is None else Reading(
            f"unavailable: {problem}", "unavailable", problem
        )

    return read


@dataclass(frozen=True, slots=True)
class InterfaceListRequest:
    """What part of the global interface list to show (12.5, API-005).

    Attributes:
        search: Case-insensitive substring of device, interface, alias,
            description, carrier, circuit, or site; empty matches all.
        scope: Filters (device, site, tag, group, carrier, WAN, interest, lifecycle).
        sort: Order.
        offset: Index of the first row.
        limit: Rows per page, 1 to 500.
        collector_id: Position whose current values to show.
        state: Only the ports in this state, from that position (E.59 #7).
    """

    search: str = ""
    scope: InterfaceScope = field(default_factory=InterfaceScope)
    sort: InterfaceSort = InterfaceSort.PRIORITY
    offset: int = 0
    limit: int = DEFAULT_PAGE_LIMIT
    collector_id: CollectorId | None = None
    state: LinkWord | None = None

    def __post_init__(self) -> None:
        """Validate the request.

        Args:
            None

        Returns:
            None

        Raises:
            ValidationError: If paging, sort, or search text is out of bounds.
        """
        require_int(self.offset, "offset", minimum=0)
        require_int(self.limit, "limit", minimum=1, maximum=MAX_PAGE_LIMIT)
        check_text(self.search)
        if not isinstance(self.sort, InterfaceSort):
            raise ValidationError("unknown sort", field="sort")


def check_text(text: str) -> None:
    """Refuse search text longer than the E.29 bound (SEC-019).

    Args:
        text: The text.

    Returns:
        None

    Raises:
        ValidationError: If it is longer than 256 characters or not text.
    """
    if not isinstance(text, str) or len(text) > SEARCH_TEXT_MAX:
        raise ValidationError(
            f"search text is limited to {SEARCH_TEXT_MAX} characters", field="search"
        )


def matches_text(index: CatalogIndex, iface: Interface, needle: str) -> bool:
    """Tell whether an interface matches list search text.

    Args:
        index: The inventory.
        iface: The interface.
        needle: Case-folded text; empty matches everything.

    Returns:
        bool: True on a match.

    Raises:
        None
    """
    if not needle:
        return True
    device = index.devices.get(iface.device_id)
    site = index.site_of(iface)
    a = iface.annotation
    texts = (
        device.name if device else "",
        iface.if_name,
        iface.if_alias,
        iface.if_descr,
        a.carrier or "",
        a.carrier_circuit_id or "",
        a.enterprise_circuit_id or "",
        site.name if site else "",
    )
    return any(needle in t.casefold() for t in texts)
