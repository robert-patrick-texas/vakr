"""Query parameters shared by the list, history, and ranking endpoints (API-005, API-006, SEC-019).

Every parameter is bounded where it is declared, so FastAPI refuses an
oversized page, cursor, search text, or point count with the 422 envelope
before any service runs. The services check the same bounds again
(``ValidationError``), which covers combinations: a custom range shorter
than a minute, longer than 400 days, ending in the future, or without a
timezone is refused, never silently widened (API-T04).

Dependencies:
    fastapi: ``Query`` declarations.
    vakr.query: Request types, scopes, and enums.

Safety:
    Search text is a plain substring of at most 256 characters, never a
    pattern (SEC-019).

Example:
    >>> graph_request(range_=None, start=None, end=None).max_points
    1200
"""

from dataclasses import replace
from datetime import datetime
from typing import Annotated, NamedTuple
from uuid import UUID

from fastapi import Depends, Query

from vakr.api.paging import DEFAULT_PAGE_LIMIT, MAX_CURSOR_LENGTH, MAX_PAGE_LIMIT
from vakr.domain.circuits import MAX_ENTERPRISE_CIRCUIT_ID
from vakr.domain.enums import AdminState, InterestClass, InterfaceLifecycle
from vakr.domain.ids import CollectorId, GroupId, RegionId, SiteId, TagId
from vakr.domain.series import MAX_SERIES_POINTS
from vakr.query import (
    DeviceScope,
    GraphRequest,
    InterfaceScope,
    RangePreset,
    SourceChoice,
    TimeRange,
)
from vakr.query.history_limits import SEARCH_TEXT_MAX

Limit = Annotated[int, Query(ge=1, le=MAX_PAGE_LIMIT, description="Page size, 1 to 500.")]
Cursor = Annotated[
    str | None,
    Query(max_length=MAX_CURSOR_LENGTH, description="`page.next_cursor` of the previous page."),
]
Search = Annotated[
    str, Query(max_length=SEARCH_TEXT_MAX, description="Case-insensitive substring.")
]
Region = Annotated[
    UUID | None, Query(description="Region UUID; every region inside it counts too.")
]
Interest = Annotated[
    InterestClass | None, Query(description="Only this tier; primary finds high too.")
]
Collector = Annotated[UUID | None, Query(description="Show this collector's (position's) values.")]
DEFAULT_LIMIT = DEFAULT_PAGE_LIMIT


def collector_id(value: UUID | None) -> CollectorId | None:
    """Type a collector parameter.

    Args:
        value: The UUID, if given.

    Returns:
        CollectorId | None: The typed ID.

    Raises:
        None
    """
    return CollectorId(value) if value is not None else None


def graph_request(
    range_: Annotated[
        RangePreset | None, Query(alias="range", description="Preset; 24h by default.")
    ] = None,
    start: Annotated[datetime | None, Query(description="Custom start, ISO 8601.")] = None,
    end: Annotated[datetime | None, Query(description="Custom end, ISO 8601.")] = None,
    source: Annotated[SourceChoice, Query(description="auto (10.6), native, or rollup.")] = (
        SourceChoice.AUTO
    ),
    max_points: Annotated[int, Query(ge=1, le=MAX_SERIES_POINTS)] = MAX_SERIES_POINTS,
    collector: Collector = None,
) -> GraphRequest:
    """Build a graph request from query parameters (API-006).

    Args:
        range_: A preset (``range=7d``); ignored when ``start`` and ``end`` are given.
        start: Custom range start.
        end: Custom range end.
        source: Tier choice.
        max_points: Points per series, 1 to 1,200.
        collector: Only this position's series.

    Returns:
        GraphRequest: The validated request.

    Raises:
        ValidationError: If ``max_points`` or ``source`` is out of range.
    """
    return GraphRequest(
        range=TimeRange(range_, start, end),
        source=source,
        collector_id=collector_id(collector),
        max_points=max_points,
    )


class CircuitFilter(NamedTuple):
    """The circuit filters that the device and interface lists share (E.41)."""

    carrier: str | None
    enterprise_circuit_id: str | None
    circuit_hid: UUID | None = None


NO_CIRCUIT_FILTER = CircuitFilter(None, None)


def circuit_filter(
    carrier: Annotated[str | None, Query(max_length=SEARCH_TEXT_MAX)] = None,
    enterprise_circuit_id: Annotated[
        str | None,
        Query(max_length=MAX_ENTERPRISE_CIRCUIT_ID,
              description="The enterprise's own circuit ID, compared whole."),
    ] = None,
    circuit_hid: Annotated[UUID | None, Query(description="The circuit's key in hirdir.")] = None,
) -> CircuitFilter:  # fmt: skip
    """Read the circuit filters.

    Args:
        carrier: Only circuits of this carrier.
        enterprise_circuit_id: Only circuits with this ID.
        circuit_hid: Only the circuit with this key (META-016).

    Returns:
        CircuitFilter: The filters; empty text does not filter.

    Raises:
        None
    """
    return CircuitFilter(carrier or None, enterprise_circuit_id or None, circuit_hid)


type Circuit = Annotated[CircuitFilter, Depends(circuit_filter)]
type Operator = Annotated[
    str | None,
    Query(max_length=SEARCH_TEXT_MAX, description="An operator's label in hirdir, whole."),
]


class Place(NamedTuple):
    """The ``site``, ``region`` and ``operator`` parameters; a match meets each given one.

    Attributes:
        site_id: Only this site.
        region_id: Only this region and the regions inside it.
        operator: Only devices that this operator runs (META-016).
    """

    site_id: SiteId | None
    region_id: RegionId | None
    operator: str | None = None


def place(
    site: Annotated[UUID | None, Query(description="Site UUID.")] = None, region: Region = None,
    operator: Operator = None,
) -> Place:  # fmt: skip
    """Build the filter by place and operator from query parameters (UI-009, META-014).

    Args:
        site: Only what is at this site.
        region: Only what is in this region or in a region inside it.
        operator: Only what this operator runs.

    Returns:
        Place: The typed filter.

    Raises:
        None
    """
    return Place(SiteId(site) if site else None, RegionId(region) if region else None,
                 operator or None)  # fmt: skip


def interface_scope(
    place: Annotated[Place, Depends(place)],
    tag: Annotated[UUID | None, Query(description="Tag UUID.")] = None,
    group: Annotated[UUID | None, Query(description="Group UUID.")] = None,
    circuit: Circuit = NO_CIRCUIT_FILTER,
    wan: Annotated[bool, Query(description="Only WAN circuits.")] = False,
    interest: Interest = None,
    lifecycle: InterfaceLifecycle | None = None,
    include_retired: bool = False,
) -> InterfaceScope:
    """Build an interface scope from query parameters (12.5, UI-009).

    Args:
        place: Only interfaces at this site, in this region, of this operator.
        tag: Only interfaces with this tag, or on a device with it.
        group: Only interfaces of devices in this group.
        circuit: Only circuits of this carrier, and with this ID or key.
        wan: Only WAN circuits.
        interest: Only this tier; ``primary`` finds High priority too (E.42 #5).
        lifecycle: Only this lifecycle state.
        include_retired: Include retired interfaces and devices.

    Returns:
        InterfaceScope: The scope.

    Raises:
        None
    """
    return InterfaceScope(
        site_id=place.site_id,
        region_id=place.region_id,
        tag_id=TagId(tag) if tag else None,
        group_id=GroupId(group) if group else None,
        carrier=circuit.carrier,
        enterprise_circuit_id=circuit.enterprise_circuit_id,
        wan_only=wan,
        interest=interest,
        lifecycle=lifecycle,
        include_retired=include_retired,
        circuit_hid=circuit.circuit_hid,
        operator=place.operator,
    )


def interface_list_scope(
    scope: Annotated[InterfaceScope, Depends(interface_scope)],
    unclassified: Annotated[bool, Query(description="Only not yet classified (META-013).")] = False,
) -> InterfaceScope:
    """Build the interface list's scope: the shared filters plus "not yet classified".

    Args:
        scope: The shared interface filters.
        unclassified: Only interfaces with no annotation, vakr tag, or keyword tag.

    Returns:
        InterfaceScope: The scope.

    Raises:
        None
    """
    return replace(scope, unclassified=unclassified)


def device_scope(
    place: Annotated[Place, Depends(place)],
    tag: Annotated[UUID | None, Query(description="Tag UUID.")] = None,
    group: Annotated[UUID | None, Query(description="Group UUID.")] = None,
    circuit: Circuit = NO_CIRCUIT_FILTER,
    admin_state: AdminState | None = None,
    hid: Annotated[UUID | None, Query(description="The device's key in hirdir.")] = None,
    model: Annotated[UUID | None, Query(description="The recognized model's catalog entry")] = None,
) -> DeviceScope | None:
    """Build a device scope (UI-009), or ``None`` when no filter is given.

    Args:
        place: Only devices at this site, in this region, of this operator.
        tag: Only devices with this tag.
        group: Only devices in this group.
        circuit: Only devices with an interface of this carrier, and with this enterprise
            circuit ID; with both, the same interface has both.
        admin_state: Only devices in this admin state.
        hid: Only the device with this key (META-016).
        model: Only devices whose recognized model is this catalog entry (E.49 #2).

    Returns:
        DeviceScope | None: The scope, or ``None`` for the plain device list.

    Raises:
        None
    """
    if not (any(place) or tag or group or any(circuit) or admin_state or hid or model):
        return None
    return DeviceScope(
        site_id=place.site_id,
        region_id=place.region_id,
        tag_id=TagId(tag) if tag else None,
        group_id=GroupId(group) if group else None,
        carrier=circuit.carrier,
        enterprise_circuit_id=circuit.enterprise_circuit_id,
        admin_state=admin_state,
        hid=hid,
        operator=place.operator,
        circuit_hid=circuit.circuit_hid,
        model=model,
    )
