"""View models of the authenticated overview dashboard (12.2, UI-008, UI-014, UI-015).

The overview gathers the 12.2 widgets in one immutable answer: device
state counts with freshness, high-priority interfaces, WAN circuits, top
utilization and top errors, collector/spool/database health, recent
events, and the quick-filter choices. An event source that does not exist
yet is an ``EventFeed`` with ``available=False`` and the reason, never an
empty list that would read as "nothing happened" (UI-014).

Dependencies:
    vakr.query.views, catalog_views, ranking_views: Reused views.

Safety:
    Names, identifiers, counts, and measurements only.

Example:
    >>> EventFeed("rediscovery", False, "not recorded yet", (), 0).available
    False
"""

from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum

from vakr.domain.ids import DeviceId, InterfaceId
from vakr.query.catalog_views import InterfaceListView
from vakr.query.ranking_views import ErrorRow, RankingView, UtilizationRow
from vakr.query.views import BucketCounts, HealthView


class EventChange(StrEnum):
    """Whether a device or a port went down or came back (E.56)."""

    DOWN = "down"
    UP = "up"


@dataclass(frozen=True, slots=True)
class StateCount:
    """How many devices show one status label (E.2).

    Attributes:
        label: Status text, such as ``Down`` or ``Unknown — collector unavailable``.
        bucket: ``attention``, ``active``, or ``offline``.
        color: Display colour; never shown without the label and icon (12.8).
        icon: Shape that differs per meaning.
        count: Devices with this label.
    """

    label: str
    bucket: str
    color: str
    icon: str
    count: int


@dataclass(frozen=True, slots=True)
class DeviceSummary:
    """Device state counts with freshness (12.2 widget 1, TIME-005).

    Attributes:
        total: Devices counted (retired ones excluded).
        counts: Per bucket.
        by_status: Per status label, most severe first.
        fresh: Devices whose newest evidence is fresh (E.3).
        stale: Devices whose newest evidence is stale.
        never: Devices with no evidence at all.
        truncated: True when more devices exist than one overview reads (E.29).
    """

    total: int
    counts: BucketCounts
    by_status: tuple[StateCount, ...]
    fresh: int
    stale: int
    never: int
    truncated: bool


@dataclass(frozen=True, slots=True)
class EventRow:
    """One recent event.

    Attributes:
        kind: ``device_state``, ``link_state``, ``restart``, ``rediscovery``,
            ``identity_review``, or ``telemetry_loss``.
        at: When it happened or was detected (UTC).
        subject: What it concerns, such as a device name or a spool.
        device_id: The device, when the event concerns one.
        position: The position that saw it, when known.
        text: Operator words.
        interface_id: The interface, for ``link_state`` (E.56).
        change: ``down`` or ``up``, for ``device_state`` and ``link_state`` (E.56).
    """

    kind: str
    at: datetime
    subject: str
    device_id: DeviceId | None
    position: str
    text: str
    interface_id: InterfaceId | None = None
    change: EventChange | None = None


@dataclass(frozen=True, slots=True)
class EventFeed:
    """Recent events of one kind, or why they cannot be shown (12.2 widget 7).

    Attributes:
        kind: The event kind.
        available: False when no store records this kind of event yet.
        reason: Why not, or what the feed covers.
        rows: Newest first, at most ``EVENTS_SHOWN``.
        total: Events found before the cap.
    """

    kind: str
    available: bool
    reason: str | None
    rows: tuple[EventRow, ...]
    total: int


@dataclass(frozen=True, slots=True)
class FilterOptions:
    """Quick-filter choices (12.2 widget 8, UI-009).

    Attributes:
        carriers: Carrier names on interfaces, in natural order.
        sites: ``(site UUID, text)`` pairs; the text has the region, as in
            ``Dallas (Americas > Central)``, because two sites may share a name.
        regions: ``(region UUID, path)`` pairs.
        tags: ``(tag UUID, name)`` pairs.
        groups: ``(group UUID, name)`` pairs.
        wan_circuits: How many interfaces are WAN circuits.
    """

    carriers: tuple[str, ...]
    sites: tuple[tuple[str, str], ...]
    regions: tuple[tuple[str, str], ...]
    tags: tuple[tuple[str, str], ...]
    groups: tuple[tuple[str, str], ...]
    wan_circuits: int


@dataclass(frozen=True, slots=True)
class OverviewView:
    """The authenticated overview (12.2).

    Attributes:
        devices: Device state summary with freshness.
        health: Metadata, telemetry, and per-collector health (spool fill included).
        high_priority: High priority interfaces with current values.
        wan: WAN circuits with carrier, circuit, capacity, and state.
        top_utilization: Top utilization for the selected window.
        top_errors: Top errors for the selected window.
        events: Device-state, link-state, restart, rediscovery, identity-review, and
            telemetry-loss feeds.
        filters: Quick-filter choices.
        generated_at: When the view was computed (UTC).
    """

    devices: DeviceSummary
    health: HealthView
    high_priority: InterfaceListView
    wan: InterfaceListView
    top_utilization: RankingView[UtilizationRow]
    top_errors: RankingView[ErrorRow]
    events: tuple[EventFeed, ...]
    filters: FilterOptions
    generated_at: datetime
