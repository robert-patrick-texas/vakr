"""The orders of the cross-device interface lists (12.5, E.42 #4, E.59 #8 and #9, API-005).

``ordered`` sorts the interfaces in scope and pages them. For the orders
that the inventory alone decides it reads current values for the page
alone; for the measured orders, by traffic and by use, it reads them for
every interface first. A measured order looks at the higher direction, or
at one direction alone, and puts an interface without a value last:
missing is never zero.

Dependencies:
    vakr.query.catalog_index, catalog_scope, interface_order: Names, refs, and the list order.

Safety:
    Every order ends with the interface's name and UUID, so it is total and
    pages stay stable. Reads are bounded by the row reader (E.29).

Example:
    >>> InterfaceSort.PRIORITY.value, InterfaceSort.UTILIZATION_IN.value
    ('priority', 'utilization_in')
"""

from collections.abc import Callable, Sequence
from enum import StrEnum

from vakr.domain.interfaces import Interface
from vakr.query.catalog_index import CatalogIndex
from vakr.query.catalog_scope import interface_ref, ref_key
from vakr.query.catalog_views import InterfaceListRow
from vakr.query.interface_order import OrderKey, order_key
from vakr.query.views import Reading

type RowReader = Callable[
    [CatalogIndex, Sequence[Interface]], tuple[list[InterfaceListRow], Reading]
]


class InterfaceSort(StrEnum):
    """Orders of the interface lists; the measured ones are largest first, not known last."""

    PRIORITY = "priority"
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
}
"""The readings that each measured order compares; the higher one counts."""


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


def ordered(
    index: CatalogIndex,
    chosen: Sequence[Interface],
    sort: InterfaceSort,
    offset: int,
    limit: int,
    read: RowReader,
) -> tuple[tuple[InterfaceListRow, ...], Reading]:
    """Sort, page, and fill in current values.

    Args:
        index: The inventory.
        chosen: Interfaces in scope.
        sort: The order.
        offset: First row.
        limit: Page size.
        read: Builds rows with current values.

    Returns:
        tuple: The page's rows, and the telemetry reading.

    Raises:
        None
    """
    if sort not in _MEASURED:
        if sort is InterfaceSort.PRIORITY:
            page = sorted(chosen, key=lambda i: _priority(index, i))[offset : offset + limit]
        else:
            page = sorted(chosen, key=lambda i: ref_key(interface_ref(index, i)))
            page = page[offset : offset + limit]
        rows, telemetry = read(index, page)
        return tuple(rows), telemetry
    rows, telemetry = read(index, chosen)
    rows.sort(key=lambda r: _largest(r, sort))
    return tuple(rows[offset : offset + limit]), telemetry
