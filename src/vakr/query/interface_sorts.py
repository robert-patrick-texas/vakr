"""The orders of the cross-device interface lists (12.5, E.42 #4, E.59 #7 to #9, API-005).

``ordered`` sorts the interfaces in scope and pages them, and keeps only the
ports of one state when asked. For the orders that the inventory alone
decides it reads current values for the page alone. ``attention`` puts the
watched ports that are down first, so it reads those a person watches, and
then the page. The measured orders, by traffic and by use, and the choice of
one state read every interface in scope first; ``attention_utilization`` is the
order by use with the watched ports that are down above it. A measured order looks at the
higher direction, or at one direction alone, and puts an interface without a
value last: missing is never zero.

Dependencies:
    vakr.query.catalog_index, catalog_scope, interface_order: Names, refs, and the list order.
    vakr.query.interface_links: Which ports a person watches.

Safety:
    Every order ends with the interface's name and UUID, so it is total and
    pages stay stable. Reads are bounded by the row reader (E.29).

Example:
    >>> InterfaceSort.PRIORITY.value, InterfaceSort.UTILIZATION_IN.value
    ('priority', 'utilization_in')
"""

from collections.abc import Callable, Sequence
from enum import StrEnum
from typing import NamedTuple

from vakr.domain.interfaces import Interface
from vakr.logic.link_state import LinkLevel, LinkWord
from vakr.query.catalog_index import CatalogIndex
from vakr.query.catalog_scope import interface_ref, ref_key
from vakr.query.catalog_views import InterfaceListRow
from vakr.query.interface_links import watched
from vakr.query.interface_order import OrderKey, order_key
from vakr.query.views import Reading

type RowReader = Callable[
    [CatalogIndex, Sequence[Interface]], tuple[list[InterfaceListRow], Reading]
]


class InterfaceSort(StrEnum):
    """Orders of the interface lists; the measured ones are largest first, not known last.

    ``attention`` is ``priority`` with the watched ports that are down above it (E.59 #7), and
    ``attention_utilization`` is ``utilization`` with them above it (E.59 #8).
    """

    PRIORITY = "priority"
    ATTENTION = "attention"
    ATTENTION_UTILIZATION = "attention_utilization"
    NAME = "name"
    TRAFFIC = "traffic"
    TRAFFIC_IN = "traffic_in"
    TRAFFIC_OUT = "traffic_out"
    UTILIZATION = "utilization"
    UTILIZATION_IN = "utilization_in"
    UTILIZATION_OUT = "utilization_out"


_MEASURED = {
    InterfaceSort.TRAFFIC: ("in_rate", "out_rate"),
    InterfaceSort.TRAFFIC_IN: ("in_rate",),
    InterfaceSort.TRAFFIC_OUT: ("out_rate",),
    InterfaceSort.UTILIZATION: ("in_util", "out_util"),
    InterfaceSort.UTILIZATION_IN: ("in_util",),
    InterfaceSort.UTILIZATION_OUT: ("out_util",),
    InterfaceSort.ATTENTION_UTILIZATION: ("in_util", "out_util"),
}
"""The readings that each measured order compares; the higher one counts."""

CONCERNS = frozenset({LinkLevel.ERROR, LinkLevel.WARNING, LinkLevel.ATTENTION})
"""The levels of a watched port that is down and carried traffic lately (E.56 #2)."""


class Cut(NamedTuple):
    """Which part of the interfaces in scope a page shows, and in which order.

    Attributes:
        sort: The order.
        offset: First row.
        limit: Page size.
        state: Only the ports in this state; ``None`` for every one (E.59 #7).
    """

    sort: InterfaceSort
    offset: int
    limit: int
    state: LinkWord | None = None


def _priority(index: CatalogIndex, iface: Interface) -> OrderKey:
    """Sort key of the priority order: the one order, with the device's name (E.49 #9).

    Args:
        index: The inventory.
        iface: The interface.

    Returns:
        OrderKey: Smaller sorts first.

    Raises:
        None
    """
    device = index.devices.get(iface.device_id)
    return order_key(iface, device.name if device else "")


def _largest(row: InterfaceListRow, sort: InterfaceSort) -> tuple:
    """Sort key of a measured order: largest first, missing last.

    Args:
        row: A row with current values.
        sort: An order of ``_MEASURED``.

    Returns:
        tuple: Smaller sorts first.

    Raises:
        None
    """
    readings: list[Reading] = [getattr(row.current, name) for name in _MEASURED[sort]]
    values = [float(r.value) for r in readings if isinstance(r.value, int | float)]
    top = max(values) if values else None
    return top is None, -(top or 0.0), ref_key(row.ref)


def _concern(row: InterfaceListRow) -> float:
    """Sort key that puts the watched ports that are down first, the newest traffic first.

    Args:
        row: A row with current values.

    Returns:
        float: Smaller sorts first; 0 for a row that is no concern.

    Raises:
        None
    """
    link = row.current.link
    if link.level not in CONCERNS or link.last_traffic_at is None:
        return 0.0
    return -link.last_traffic_at.timestamp()


def _concerns(
    index: CatalogIndex, by_rank: Sequence[Interface], read: RowReader
) -> list[Interface]:
    """Put the watched ports that are down first, the newest traffic first among them.

    Args:
        index: The inventory.
        by_rank: The interfaces in scope, in the priority order.
        read: Builds rows with current values.

    Returns:
        list[Interface]: Every interface; those that are no concern keep their order.

    Raises:
        None
    """
    rows, _ = read(index, [i for i in by_rank if watched(i)])
    keys = {r.ref.interface_id: _concern(r) for r in rows}
    # The sort is stable, so every other interface keeps its place.
    return sorted(by_rank, key=lambda i: keys.get(i.id, 0.0))


def _of_state(
    index: CatalogIndex, chosen: Sequence[Interface], state: LinkWord, read: RowReader
) -> list[Interface]:
    """Keep the ports in one state.

    Args:
        index: The inventory.
        chosen: Interfaces in scope.
        state: The state to keep.
        read: Builds rows with current values.

    Returns:
        list[Interface]: Those that are in it.

    Raises:
        None
    """
    rows, _ = read(index, chosen)
    found = {r.ref.interface_id for r in rows if r.current.link.word is state}
    return [i for i in chosen if i.id in found]


def ordered(
    index: CatalogIndex, chosen: Sequence[Interface], cut: Cut, read: RowReader
) -> tuple[tuple[InterfaceListRow, ...], int, Reading]:
    """Choose, sort, page, and fill in current values.

    Args:
        index: The inventory.
        chosen: Interfaces in scope.
        cut: The state to keep, the order, and the page.
        read: Builds rows with current values.

    Returns:
        tuple: The page's rows, how many interfaces there are in all, and the telemetry reading.

    Raises:
        None
    """
    if cut.state is not None:
        chosen = _of_state(index, chosen, cut.state, read)
    page = slice(cut.offset, cut.offset + cut.limit)
    if cut.sort in _MEASURED:
        rows, telemetry = read(index, chosen)
        rows.sort(key=lambda r: _largest(r, cut.sort))
        if cut.sort is InterfaceSort.ATTENTION_UTILIZATION:
            rows.sort(key=_concern)  # stable: the rest stay in the order of their use
        return tuple(rows[page]), len(chosen), telemetry
    if cut.sort is InterfaceSort.NAME:
        in_order = sorted(chosen, key=lambda i: ref_key(interface_ref(index, i)))
    else:
        in_order = sorted(chosen, key=lambda i: _priority(index, i))
    if cut.sort is InterfaceSort.ATTENTION:
        in_order = _concerns(index, in_order, read)
    rows, telemetry = read(index, in_order[page])
    return tuple(rows), len(chosen), telemetry
