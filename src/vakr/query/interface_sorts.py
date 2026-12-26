"""The orders of the cross-device interface lists (12.5, E.42 #4, E.59 #7 to #9, API-005).

``ordered`` sorts the interfaces in scope and pages them, and keeps only the
ports of one state when asked. For the orders that the inventory alone
decides it reads current values for the page alone. ``attention`` puts the
watched ports that are down first, so it reads those a person watches, and
then what the page still lacks. The measured orders, by traffic and by use,
and the choice of one state read every interface in scope;
but only their samples: rows and states are for the page (E.64). Of many ports, an order by
traffic or by use reads the two rates alone, and the samples of its page (E.66).
``attention_utilization`` is the order by use under the circuits that are down
and those whose device gives no answer. A measured order looks at the higher
direction, or at one direction alone, and puts an interface without a value
last: missing is never zero.

Dependencies:
    vakr.query.catalog_index, catalog_scope, interface_order: Names, refs, and the list order.
    vakr.query.interface_links: Which ports a person watches, and which device is silent.
    vakr.query.interface_reads: The rows that a request has read so far.

Safety:
    Every order ends with the interface's name and UUID, so it is total and
    pages stay stable. Reads are bounded by the row reader (E.29).

Example:
    >>> InterfaceSort.PRIORITY.value, InterfaceSort.UTILIZATION_IN.value
    ('priority', 'utilization_in')
"""

from collections.abc import Sequence
from enum import StrEnum
from typing import NamedTuple

from vakr.domain.interfaces import Interface
from vakr.logic.link_state import LinkLevel, LinkWord
from vakr.ports.telemetry.query import PortRates
from vakr.query.catalog_index import CatalogIndex
from vakr.query.catalog_scope import place_key
from vakr.query.catalog_views import InterfaceListRow
from vakr.query.detail_views import LinkView
from vakr.query.interface_capacity import capacity_of, use_percent
from vakr.query.interface_links import silent, watched
from vakr.query.interface_order import OrderKey, order_key
from vakr.query.interface_reads import RowReader, RowsRead
from vakr.query.port_samples import rates_in
from vakr.query.views import Reading


class InterfaceSort(StrEnum):
    """Orders of the interface lists; the measured ones are largest first, not known last.

    ``attention`` is ``priority`` with the watched ports that are down above it (E.59 #7), and
    ``attention_utilization`` is ``utilization`` with them, and with the ports of a device
    that gives no answer, above it (E.59 #8).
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
    InterfaceSort.TRAFFIC: (False, True, True),
    InterfaceSort.TRAFFIC_IN: (False, True, False),
    InterfaceSort.TRAFFIC_OUT: (False, False, True),
    InterfaceSort.UTILIZATION: (True, True, True),
    InterfaceSort.UTILIZATION_IN: (True, True, False),
    InterfaceSort.UTILIZATION_OUT: (True, False, True),
    InterfaceSort.ATTENTION_UTILIZATION: (True, True, True),
}
"""What each measured order compares: the use, not the rate; inbound; outbound."""

CONCERNS = frozenset({LinkLevel.ERROR, LinkLevel.WARNING, LinkLevel.ATTENTION})
"""The levels of a watched port that is down and carried traffic lately (E.56 #2)."""
FEW_PORTS = 2_000
"""Ports in scope up to which one read of whole samples costs no more than two reads (E.66 #4)."""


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


class Listed(NamedTuple):
    """One page of a list.

    Attributes:
        rows: Its rows, in order.
        total: How many interfaces there are on all pages.
        telemetry: ``ok``, or why current values are missing.
        unknown: With ``Cut.state``, how many interfaces in scope read ``Unknown``:
            any of them may be in that state. Else ``None``.
    """

    rows: tuple[InterfaceListRow, ...]
    total: int
    telemetry: Reading
    unknown: int | None


def priority_key(index: CatalogIndex, iface: Interface) -> OrderKey:
    """Sort key of the priority order: the one order, with the device's name (E.49 #9).

    Args:
        index: The inventory.
        iface: The interface.

    Returns:
        OrderKey: Smaller sorts first.

    Raises:
        None
    """
    key = index.order.get(iface.id)
    if key is None:  # natural names cost the most of an order, so each is worked out once
        device = index.devices.get(iface.device_id)
        key = index.order[iface.id] = order_key(iface, device.name if device else "")
    return key


def _largest(index: CatalogIndex, iface: Interface, rates: PortRates, sort: InterfaceSort) -> tuple:
    """Sort key of a measured order: largest first, missing last.

    It compares the numbers that the row shows (``interface_rows``), without building the row.

    Args:
        index: The inventory.
        iface: The interface.
        rates: The rates of its newest sample; ``None`` for each that is missing.
        sort: An order of ``_MEASURED``.

    Returns:
        tuple: Smaller sorts first.

    Raises:
        None
    """
    use, *directions = _MEASURED[sort]
    values: tuple[float | None, ...] = rates
    if use:
        cap = capacity_of(iface)
        caps = (cap.inbound, cap.outbound) if cap else (None, None)
        values = tuple(use_percent(bps, c) for bps, c in zip(rates, caps, strict=True))
    top = max((v for v, on in zip(values, directions, strict=True) if on and v is not None),
              default=None)  # fmt: skip
    return top is None, -(top or 0.0), place_key(index, iface)


def _concern(link: LinkView) -> float:
    """Sort key that puts the watched ports that are down first, the newest traffic first.

    Args:
        link: The state of a port.

    Returns:
        float: Smaller sorts first; 0 for a port that is no concern.

    Raises:
        None
    """
    if link.level not in CONCERNS or link.last_traffic_at is None:
        return 0.0
    return -link.last_traffic_at.timestamp()


def _lost_first(link: LinkView) -> tuple[int, float]:
    """Sort key of WAN circuits: down, then no answer from the device, then the rest (E.59 #8).

    Args:
        link: The state of a circuit.

    Returns:
        tuple: Smaller sorts first; in the first two groups the newest traffic is first.

    Raises:
        None
    """
    down = _concern(link)
    if down < 0:
        return 0, down
    if not silent(link):
        return 2, 0.0
    return 1, -link.last_traffic_at.timestamp() if link.last_traffic_at else 0.0


def _in_order(
    index: CatalogIndex, chosen: Sequence[Interface], cut: Cut, rows: RowsRead
) -> list[Interface]:
    """Sort the interfaces of a list.

    Args:
        index: The inventory.
        chosen: The interfaces.
        cut: The order, and the page that will be shown.
        rows: Reads the current values that the order needs.

    Returns:
        list[Interface]: Every one of them.

    Raises:
        None
    """
    sort, end = cut.sort, cut.offset + cut.limit
    if sort is InterfaceSort.NAME:
        return sorted(chosen, key=lambda i: place_key(index, i))
    if sort in _MEASURED:
        if sort is InterfaceSort.ATTENTION_UTILIZATION or len(chosen) <= FEW_PORTS:
            rates = {i: rates_in(sample) for i, sample in rows.samples(chosen).items()}
        else:
            rates = rows.rates(chosen)
        none = rates_in(None)
        in_order = sorted(chosen, key=lambda i: _largest(index, i, rates.get(i.id, none), sort))
        if sort is InterfaceSort.ATTENTION_UTILIZATION:
            links = rows.links(chosen)
            in_order.sort(key=lambda i: _lost_first(links[i.id]))  # stable: the rest by use
        return in_order
    in_order = sorted(chosen, key=lambda i: priority_key(index, i))
    if sort is InterfaceSort.ATTENTION:
        # The page holds watched ports, and ports among its first ones now: one read has both.
        links = rows.links([i for n, i in enumerate(in_order) if n < end or watched(i)])
        # Stable: the rest keep their place.
        in_order.sort(key=lambda i: _concern(links[i.id]) if watched(i) else 0.0)
    return in_order


def ordered(index: CatalogIndex, chosen: Sequence[Interface], cut: Cut, read: RowReader) -> Listed:
    """Choose, sort, page, and fill in current values.

    Args:
        index: The inventory.
        chosen: Interfaces in scope.
        cut: The state to keep, the order, and the page.
        read: Builds rows with current values.

    Returns:
        Listed: The page.

    Raises:
        None
    """
    rows, unknown = RowsRead(index, read), None
    if cut.state is not None:
        words = {i: link.word for i, link in rows.links(chosen).items()}
        unknown = sum(word is LinkWord.UNKNOWN for word in words.values())
        chosen = [i for i in chosen if words[i.id] is cut.state]
    shown = slice(cut.offset, cut.offset + cut.limit)
    in_order = _in_order(index, chosen, cut, rows)
    before = rows.telemetry() if cut.sort in _MEASURED else None
    page = rows.of(in_order[shown])
    if before is not None and rows.telemetry() != before:
        # The page met trouble that the rates did not show, such as a lost table of polls. An
        # order by values that the list cannot show would mislead, so whole samples decide.
        page = rows.of(_in_order(index, chosen, cut, rows)[shown])
    return Listed(tuple(page), len(chosen), rows.telemetry(), unknown)
