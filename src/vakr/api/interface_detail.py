"""One interface's identity, metadata, and current values, for ``GET /interfaces/{uuid}`` (12.5).

The query services list interfaces; none answers for a single one. This
reads the interface record through the metadata port, counts how often the port
lost its link, and finds its list
row (current rates, utilization, age from one position) through
``CatalogQueries.interface_list``, narrowed by the interface's own name so
the search touches a handful of rows, at most ``MAX_SCAN`` (E.29: the
largest device has 2,000 interfaces).

Dependencies:
    vakr.query: The catalog service and its request types.
    vakr.ports.metadata: The interface record.

Safety:
    Blocking: call from a worker thread. Read-only and bounded.

Example:
    >>> MAX_SCAN
    2000
"""

from dataclasses import dataclass
from datetime import datetime

from vakr.api.context import ApiContext
from vakr.api.schemas import InterfaceOut
from vakr.domain.circuits import mbps_number
from vakr.domain.enums import InterestClass
from vakr.domain.ids import CollectorId, InterfaceId
from vakr.domain.interfaces import Interface
from vakr.domain.paging import MAX_PAGE_LIMIT
from vakr.query import InterfaceListRequest, InterfaceScope, InterfaceSort
from vakr.query.catalog import CatalogQueries
from vakr.query.catalog_views import InterfaceListRow, InterfaceListView
from vakr.query.history_limits import SEARCH_TEXT_MAX
from vakr.query.reads_from import reads_from
from vakr.query.views import Reading

MAX_SCAN = 2000
"""Rows read at most to find one interface's current values (E.29)."""


@dataclass(frozen=True, slots=True)
class InterfaceDetail:
    """``GET /api/v1/interfaces/{uuid}``: identity plus current values from one position.

    Attributes:
        interface: Identity and metadata.
        current: The list row with current values, or ``None`` when not found in the index.
        position: Position whose values are shown; empty when nobody reads the device by SNMP.
        telemetry: ``ok``, or why current values are unavailable.
        generated_at: When the answer was computed.
        links_lost: How often the port lost its link in the last 24 hours, seen from any
            position; ``None`` when nobody can tell (E.62 #28).
    """

    interface: InterfaceOut
    current: InterfaceListRow | None
    position: str
    telemetry: Reading
    generated_at: datetime
    links_lost: int | None = None


def interface_out(iface: Interface) -> InterfaceOut:
    """Copy an interface record into its API shape (allowlist).

    Args:
        iface: The record.

    Returns:
        InterfaceOut: The shape.

    Raises:
        None
    """
    a = iface.annotation
    return InterfaceOut(
        id=iface.id, device_id=iface.device_id, if_index=iface.if_index, if_name=iface.if_name,
        if_descr=iface.if_descr, if_alias=iface.if_alias, if_type=iface.if_type, mac=iface.mac,
        if_speed=iface.if_speed, if_high_speed=iface.if_high_speed, addresses=iface.addresses,
        lifecycle=iface.lifecycle.value, managed_by=iface.managed_by.kind.value,
        interest=iface.interest, sticky=a.sticky, is_wan_circuit=a.is_wan_circuit,
        circuit_hid=a.circuit_hid, carrier=a.carrier, carrier_hid=a.carrier_hid,
        carrier_circuit_id=a.carrier_circuit_id,
        enterprise_circuit_id=a.enterprise_circuit_id, circuit_type=a.circuit_type,
        port_mbps=mbps_number(a.port_bps), down_mbps=mbps_number(a.down_bps),
        up_mbps=mbps_number(a.up_bps),
        capacity_override_bps=a.capacity_override_bps, display_rank=a.display_rank,
        comment=iface.comment, created_at=iface.created_at, updated_at=iface.updated_at,
    )  # fmt: skip


def _find_row(
    catalog: CatalogQueries, iface: Interface, collector: CollectorId | None
) -> tuple[InterfaceListRow | None, InterfaceListView]:
    """Page through the interface's device, narrowed by its name, until its row appears.

    Args:
        catalog: The lists, on the one inventory of this answer.
        iface: The interface.
        collector: Position whose values to show.

    Returns:
        tuple: The row (``None`` when the index does not hold it) and the last view read.

    Raises:
        StorageError: If the metadata store cannot be read.
    """
    needle = (iface.if_name or iface.if_descr)[:SEARCH_TEXT_MAX]
    # A list shows an Ignored interface only when asked, and its own page still needs its row.
    ignored = InterestClass.IGNORED if iface.interest is InterestClass.IGNORED else None
    scope = InterfaceScope(device_id=iface.device_id, include_retired=True, interest=ignored)
    offset = 0
    while True:
        request = InterfaceListRequest(needle, scope, InterfaceSort.NAME, offset,
                                       MAX_PAGE_LIMIT, collector)  # fmt: skip
        view = catalog.interface_list(request)
        row = next((r for r in view.rows if r.ref.interface_id == iface.id), None)
        if row is not None or view.next_offset is None or view.next_offset >= MAX_SCAN:
            return row, view
        offset = view.next_offset


def _position(
    catalog: CatalogQueries, iface: Interface, view: InterfaceListView, asked: CollectorId | None
) -> str:
    """Name the collector whose values an interface's page shows (E.83 #4).

    Args:
        catalog: The lists, on the one inventory of this answer.
        iface: The interface.
        view: The list that held its row; its collector is the usual one.
        asked: The collector that a person asked for, if any.

    Returns:
        str: The position; empty when no collector reads the device by SNMP.

    Raises:
        StorageError: If the metadata store cannot be read.
    """
    index = catalog.inventory()
    device = index.devices.get(iface.device_id)
    if device is None:  # not in the bounded index, so it has no row either
        return view.position
    reader = reads_from(device, index.collectors, view.collector_id, asked)
    return next((c.position for c in index.collectors if c.id == reader), "")


def interface_detail(
    context: ApiContext, interface_id: InterfaceId, collector: CollectorId | None
) -> InterfaceDetail | None:
    """Return one interface's detail (blocking).

    Args:
        context: The services.
        interface_id: The interface.
        collector: Position whose current values to show; the default position when ``None``.

    Returns:
        InterfaceDetail | None: ``None`` for an unknown interface.

    Raises:
        StorageError: If the metadata store cannot be read.
    """
    with context.metadata() as uow:
        iface = uow.interfaces.get(interface_id)
    if iface is None:
        return None
    catalog = context.overview.catalog.for_one_answer()
    row, view = _find_row(catalog, iface, collector)
    position = _position(catalog, iface, view, collector)
    return InterfaceDetail(interface_out(iface), row, position, view.telemetry,
                           view.generated_at, context.history.links_lost(interface_id))  # fmt: skip
