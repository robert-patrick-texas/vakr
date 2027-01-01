"""Device-list requests: search, bucket filter, sort, and paging (TUI-003, 12.3, E.29).

A request names an order, and ``vakr.query.device_order`` has the orders: the 7.7
order by default, our order, name, site, and age.

Search is a case-insensitive substring match over name, poll address,
site, tags, collector position, and status label, so ``/down`` finds the
red devices and ``/dal`` finds a site. The state filter keeps the devices
that one figure of the overview counts, such as those that are down. The 12.3 freshness filter keeps
devices whose newest evidence is fresh, stale, or that were never
observed; the collector filter keeps devices that collector (position)
has evidence for. Two filters are about more than one collector (MPOS-009,
E.88): the devices that one collector alone reaches now, and those that are not On at
each one.

Dependencies:
    vakr.logic.natural: Names in natural order.
    vakr.query.views: The rows being listed.

Safety:
    Bounded: a page is at most E.19's 500 rows; search text is at most 256
    characters and is never interpreted as a pattern.

Example:
    >>> DeviceListRequest().sort.value, DeviceListRequest().limit
    ('status', 100)
"""

from collections.abc import Iterable
from dataclasses import dataclass
from enum import StrEnum

from vakr.domain.checks import require_int
from vakr.domain.collector_choice import CollectorMode
from vakr.domain.enums import StatusBucket, StatusColor
from vakr.domain.errors import ValidationError
from vakr.domain.ids import CollectorId
from vakr.domain.inventory import Device
from vakr.domain.paging import DEFAULT_PAGE_LIMIT, MAX_PAGE_LIMIT
from vakr.logic.natural import natural_key
from vakr.query.views import BucketCounts, DeviceRow, StatusView

MAX_SEARCH_LENGTH = 256
_NO_ANSWER = 4
_ANSWERS = range(5, 11)
"""Rows of E.2: the device gave this position no answer, or it gave one."""


class DeviceSort(StrEnum):
    """Device-list orders (TUI-003)."""

    STATUS = "status"
    NAME = "name"
    SITE = "site"
    AGE = "age"
    OURS = "ours"


class StateFilter(StrEnum):
    """The device list's filter by state: the figures of the overview (E.62 #7).

    Each device is in one of them, so a figure and the list that it opens have the same count.
    """

    DOWN = "down"
    DEGRADED = "degraded"
    UNKNOWN = "unknown"
    MAINTENANCE = "maintenance"
    OK = "ok"
    NOT_POLLED = "not_polled"


class FreshnessFilter(StrEnum):
    """The device list's freshness filter (12.3): E.3 freshness, or never observed."""

    FRESH = "fresh"
    STALE = "stale"
    NEVER = "never"


@dataclass(frozen=True, slots=True)
class DeviceListRequest:
    """What part of the device list to show.

    Attributes:
        search: Case-insensitive substring; empty matches everything.
        buckets: Only these buckets; empty means all.
        sort: Order of the list.
        offset: Index of the first row to return.
        limit: Rows per page, 1 to 500 (E.19).
        include_retired: Also list ``RETIRED`` devices (hidden by default, 7.5).
        freshness: Only devices whose newest evidence is in these classes; empty means all.
        collector: Only devices this collector (position) has evidence for.
        states: Only devices in these states; empty means all.
        reached_by_one: Only devices that one collector reaches now and another one does not.
        not_on_everywhere: Only devices with a collector that is Off or only pings.
    """

    search: str = ""
    buckets: frozenset[StatusBucket] = frozenset()
    sort: DeviceSort = DeviceSort.STATUS
    offset: int = 0
    limit: int = DEFAULT_PAGE_LIMIT
    include_retired: bool = False
    freshness: frozenset[FreshnessFilter] = frozenset()
    collector: CollectorId | None = None
    states: frozenset[StateFilter] = frozenset()
    reached_by_one: bool = False
    not_on_everywhere: bool = False

    def __post_init__(self) -> None:
        """Validate the request.

        Args:
            None

        Returns:
            None

        Raises:
            ValidationError: If the page bounds or search length are out of range.
        """
        require_int(self.offset, "offset", minimum=0)
        require_int(self.limit, "limit", minimum=1, maximum=MAX_PAGE_LIMIT)
        if len(self.search) > MAX_SEARCH_LENGTH:
            raise ValidationError(
                f"search text is limited to {MAX_SEARCH_LENGTH} characters", field="search"
            )


def state_of(status: StatusView) -> StateFilter:
    """Tell which figure of the overview counts a device (E.62 #7).

    Args:
        status: The device's status as shown.

    Returns:
        StateFilter: ``unknown`` for every reason why nobody can judge the device, and
        ``not_polled`` for what is offline and not in maintenance.

    Raises:
        None
    """
    if status.color is StatusColor.RED:
        return StateFilter.DOWN
    if status.color is StatusColor.GREEN:
        return StateFilter.OK
    label = status.label.removeprefix("Ping: ")
    if label.startswith("Unknown"):
        return StateFilter.UNKNOWN
    if label.startswith("Maintenance"):
        return StateFilter.MAINTENANCE  # its collection goes on (E.2 row 2)
    offline = status.bucket is StatusBucket.OFFLINE
    return StateFilter.NOT_POLLED if offline else StateFilter.DEGRADED


def freshness_of(row: DeviceRow) -> FreshnessFilter:
    """Classify a row's newest evidence for the freshness filter.

    Args:
        row: A device row.

    Returns:
        FreshnessFilter: ``fresh`` or ``stale`` (E.3), or ``never`` without evidence.

    Raises:
        None
    """
    value = row.freshness.value
    return FreshnessFilter(value) if value in ("fresh", "stale") else FreshnessFilter.NEVER


def reached_by_one(row: DeviceRow) -> bool:
    """Tell whether one collector alone reaches a device now (E.88).

    Another one must have asked it and got no answer. A collector that is Off asks nothing, and
    one that is stopped or has old readings says nothing, so neither counts.

    Args:
        row: A device row.

    Returns:
        bool: True when one collector reaches it and at least one does not.

    Raises:
        None
    """
    rows = [p.status.row for p in row.positions if p.mode is not CollectorMode.OFF]
    return _NO_ANSWER in rows and sum(r in _ANSWERS for r in rows) == 1


def matches(row: DeviceRow, request: DeviceListRequest) -> bool:
    """Tell whether a row passes the request's filters and its search.

    Args:
        row: A device row.
        request: The request.

    Returns:
        bool: True when the row should be listed.

    Raises:
        None
    """
    if (
        (request.buckets and row.status.bucket not in request.buckets)
        or (request.states and state_of(row.status) not in request.states)
        or (request.freshness and freshness_of(row) not in request.freshness)
        or (request.reached_by_one and not reached_by_one(row))
        or (request.not_on_everywhere and all(p.mode is CollectorMode.ON for p in row.positions))
    ):
        return False
    # Every position has a verdict; only one with evidence (an age) has seen the device.
    if request.collector is not None and not any(
        p.collector_id == request.collector and p.age.value is not None for p in row.positions
    ):
        return False
    needle = request.search.strip().casefold()
    if not needle:
        return True
    haystack = (
        row.name,
        row.address,
        row.site.text,
        row.collector.text,
        row.status.label,
        *row.tags,
    )
    return any(needle in text.casefold() for text in haystack)


def bucket_counts(rows: Iterable[DeviceRow]) -> BucketCounts:
    """Count rows per bucket.

    Args:
        rows: Device rows.

    Returns:
        BucketCounts: Attention, Active, and Offline counts.

    Raises:
        None
    """
    tally = dict.fromkeys(StatusBucket, 0)
    for row in rows:
        tally[row.status.bucket] += 1
    return BucketCounts(
        tally[StatusBucket.ATTENTION], tally[StatusBucket.ACTIVE], tally[StatusBucket.OFFLINE]
    )


def operators(devices: Iterable[Device]) -> tuple[str, ...]:
    """List the operators that run some devices, as the filter's choices (META-016).

    Args:
        devices: The devices.

    Returns:
        tuple[str, ...]: Each label once, in natural order.

    Raises:
        None
    """
    found = {label for d in devices if (label := d.from_source.operator)}
    return tuple(sorted(found, key=natural_key))
