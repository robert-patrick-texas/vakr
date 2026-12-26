"""Requests of cross-device interface lists (12.5, API-005).

``InterfaceListRequest`` bounds a list request: offset paging, 1 to 500
rows, search text of at most 256 characters (SEC-019). The orders are in
``vakr.query.interface_sorts``, and ``vakr.query.list_reader`` reads the
current values.

Dependencies:
    vakr.query.catalog_index, catalog_scope: Names and filters.
    vakr.query.history_limits: The search-text bound (E.29).

Safety:
    Pure; text and paging are bounded.

Example:
    >>> InterfaceSort.PRIORITY.value, InterfaceSort.UTILIZATION.value
    ('priority', 'utilization')
"""

from dataclasses import dataclass, field

from vakr.domain.checks import require_int
from vakr.domain.errors import ValidationError
from vakr.domain.ids import CollectorId
from vakr.domain.interfaces import Interface
from vakr.domain.paging import DEFAULT_PAGE_LIMIT, MAX_PAGE_LIMIT
from vakr.logic.link_state import LinkWord
from vakr.query.catalog_index import CatalogIndex
from vakr.query.catalog_scope import InterfaceScope
from vakr.query.history_limits import SEARCH_TEXT_MAX
from vakr.query.interface_sorts import InterfaceSort
from vakr.query.views import Reading

OK = Reading("ok", "ok")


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
