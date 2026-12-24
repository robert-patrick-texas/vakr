"""View models of the sites at a glance: counts by state and by kind, and the trouble (E.60 #15).

An overview of 86 sites and 2,600 devices can't list every device. It
needs, for each site, how many devices are in which state, the same for each
kind of device, and the names of those in trouble, the worst first.

Dependencies:
    vakr.query.overview_views, views: The counts and the status as shown.

Safety:
    Bounded: at most ``TROUBLE_SHOWN`` names for each site, with the whole count beside them.

Example:
    >>> TROUBLE_SHOWN
    12
"""

from dataclasses import dataclass
from datetime import datetime

from vakr.domain.ids import DeviceId, SiteId
from vakr.query.overview_views import StateCount
from vakr.query.views import BucketCounts, HealthView, StatusView

TROUBLE_SHOWN = 12
"""Devices in trouble that one site lists by name (E.60 #16)."""


@dataclass(frozen=True, slots=True)
class KindCount:
    """The devices of one kind at a site.

    Attributes:
        kind: The type from the model catalog, such as ``switch``; ``Kind not known``
            where vakr has none.
        known: False for ``Kind not known``.
        devices: How many the site has.
        trouble: How many of them are in trouble (the Attention bucket).
        states: Per status label, most severe first.
    """

    kind: str
    known: bool
    devices: int
    trouble: int
    states: tuple[StateCount, ...]


@dataclass(frozen=True, slots=True)
class TroubleRow:
    """One device in trouble.

    Attributes:
        device_id: The device.
        name: Its display name.
        kind: Its kind, as in ``KindCount``.
        status: The status, merged over the positions (MPOS-007).
        status_since: Since when it is Down, where the stored readings tell (E.56).
        key_device: A key device of its site.
        place: Its number in our order of the site's devices, if any.
    """

    device_id: DeviceId
    name: str
    kind: str
    status: StatusView
    status_since: datetime | None
    key_device: bool
    place: int | None


@dataclass(frozen=True, slots=True)
class SiteSummary:
    """One site at a glance.

    Attributes:
        site_id: The site; ``None`` for the devices that have none.
        name: Its name; ``No site`` for those.
        code: Its short code, if any.
        region: The path of its region, if any.
        devices: Its devices, retired ones left out.
        counts: Per bucket: Attention, Active, Offline.
        states: Per status label, most severe first.
        kinds: Per kind: the kinds with trouble first, then by name.
        trouble: The devices in trouble, in the order of the device list; at most
            ``TROUBLE_SHOWN``.
        trouble_total: Every device in trouble.
    """

    site_id: SiteId | None
    name: str
    code: str | None
    region: str | None
    devices: int
    counts: BucketCounts
    states: tuple[StateCount, ...]
    kinds: tuple[KindCount, ...]
    trouble: tuple[TroubleRow, ...]
    trouble_total: int


@dataclass(frozen=True, slots=True)
class SiteBoardView:
    """Every site at a glance, from one read of the stores.

    Attributes:
        sites: The sites in use, by region and name; a site without devices is there
            with zeros, and the devices without a site come last.
        devices: Every device counted.
        counts: Per bucket, over every site.
        health: Storage and collector health, as above every list.
        truncated: True when more devices exist than one view reads (E.29).
        generated_at: When the view was computed (UTC).
    """

    sites: tuple[SiteSummary, ...]
    devices: int
    counts: BucketCounts
    health: HealthView
    truncated: bool
    generated_at: datetime
