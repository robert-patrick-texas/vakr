"""View models of the sections that E.61 adds to custom pages (ADR-041, DASH-T06, MPOS-008).

``SectionView`` answers for every kind of ``vakr.domain.dashboard_kinds``: a section's
frame, and what its kind reads. A table's rows are in the answer. A graph or a plot gets
the devices, the interfaces, the sites and the collectors to ask the history and latency
routes for, when it comes into sight. A field that the kind does not use stays empty.

Dependencies:
    vakr.query.catalog_views, delay_views, overview_views, site_views, views: Rows and
    counts of the other pages.

Safety:
    Views carry display names, a person's plain text, and measurements only.

Example:
    >>> SelectionView("every device", 3, 0, 0).total
    3
"""

from dataclasses import dataclass
from datetime import datetime
from typing import Literal

from vakr.domain.ids import CollectorId, DeviceId, SiteId
from vakr.query.catalog_views import InterfaceListRow
from vakr.query.delay_views import CollectorCounts, DelayCounts
from vakr.query.overview_views import DeviceSummary
from vakr.query.site_views import SiteSummary
from vakr.query.views import DeviceRow, StatusView


@dataclass(frozen=True, slots=True)
class DeviceRef:
    """One device by name, to link to and to ask values for.

    Attributes:
        device_id: The device.
        name: Its display name.
        site_id: Its site, if any.
        site: The site's name with its region, if any.
        status: Its state, merged over the positions, where the section draws states:
            ``squares`` and ``strips`` (E.63 #4). ``None`` everywhere else.
        status_since: Since when it is Down, for ``strips``, where the stored readings tell (E.56).
        kind: Its kind, such as ``switch``, for ``strips``; ``None`` where nobody knows it.
        site_name: The site's name alone, for ``strips``.
        region: The path of the site's region, for ``strips``.
    """

    device_id: DeviceId
    name: str
    site_id: SiteId | None
    site: str | None
    status: StatusView | None = None
    status_since: datetime | None = None
    kind: str | None = None
    site_name: str | None = None
    region: str | None = None


@dataclass(frozen=True, slots=True)
class SelectionView:
    """Which devices a section covers now.

    Attributes:
        text: The terms in words, such as ``region Americas, without kind printer``.
        total: Devices covered.
        drawn: Devices to draw on a plot or in a graph of a group: all of them, or one for
            each site; 0 for the other sections.
        more: Devices to draw that come after those in ``devices``.
        devices: The devices to draw, what a person should see first at the start; for
            ``group_delay`` up to 8 in our order, so that a line keeps its place. Empty for a
            table, whose rows name them.
        latency: How many of the covered devices stand out, for a plot of latency: no
            answer, a loss, far from usual, or shaky (E.60). They stand first in
            ``devices`` while all devices are drawn.
        terms: Each term of the section in words, in its order, so that the editor can
            name what a person chose (E.63 #9).
        latency_each: The same counts for all collectors together and for each one alone, where
            two or more give data: a reader can turn the plot to another one (E.63 #14).
        board: The devices by site, as ``/site-summaries`` has all of them, for ``attention``
            drawn as ``names`` and for ``devices`` drawn as ``squares`` (E.63 #31); empty
            for the others.
    """

    text: str
    total: int
    drawn: int
    more: int
    devices: tuple[DeviceRef, ...] = ()
    latency: DelayCounts | None = None
    terms: tuple[str, ...] = ()
    latency_each: tuple[CollectorCounts, ...] = ()
    board: tuple[SiteSummary, ...] = ()


@dataclass(frozen=True, slots=True)
class WorstDevice:
    """The worst chosen device of a site, by name and state.

    Attributes:
        device: The device.
        status: Its status, merged over the positions (MPOS-007).
    """

    device: DeviceRef
    status: StatusView


@dataclass(frozen=True, slots=True)
class SiteGraphView:
    """What one site's graph reads.

    Attributes:
        site_id: The site; ``None`` for the devices that have none.
        site: Its name with its region; ``No site`` for those.
        device: The device that stands for the site, with its state.
        circuits: Up to 4 WAN circuits of the site, for ``ping_wan``.
        circuits_total: How many the site has, for ``ping_wan``.
        devices: How many chosen devices the site has.
        trouble: How many of them need attention.
        worst: The worst of them, which may be another one than ``device``.
    """

    site_id: SiteId | None
    site: str
    device: DeviceRow
    circuits: tuple[InterfaceListRow, ...]
    circuits_total: int
    devices: int
    trouble: int
    worst: WorstDevice


@dataclass(frozen=True, slots=True)
class SiteRef:
    """The site of a ``site_facts`` section.

    Attributes:
        site_id: The site.
        name: Its name with its region; ``None`` when vakr no longer has it.
    """

    site_id: SiteId
    name: str | None


@dataclass(frozen=True, slots=True)
class SectionView:
    """One section of a custom page, worked out.

    Attributes:
        kind: What it shows.
        title: Heading.
        look: How it is drawn.
        width: ``full`` or ``half``.
        height: ``low``, ``middle`` or ``high``.
        collectors: The collectors whose values to draw, each one apart; empty for a kind
            without that choice.
        collector_id: The one collector that each interface is read from, where somebody chose
            it; ``None`` where each has the one that reads its device (E.87 #6).
        notes: What a person should know, such as a chosen collector that gives no data, or
            why the section is empty.
        selection: Which devices it covers, for a kind with ``devices``.
        per_site: ``one``, ``two`` (the best and the worst two) or ``all``, for ``devices``.
        which: The rule that chose the interfaces, for a kind that has one.
        interfaces: Interfaces with current values: a table's rows, or what to graph.
        device_rows: Devices with their state, for ``attention``; the page's device, for
            ``head``.
        total: Rows, interfaces or sites that match; 0 for a kind without a list.
        offset: How many of them come before this answer.
        more: How many come after it; ask for the next page of the section.
        summary: The counts by state, for ``counts``.
        sites: One for each site, the worst first, for ``site_graphs``.
        site: The site, for ``site_facts``.
        text: The text of a note.
    """

    kind: Literal[
        "head", "key_figures", "ping_strips", "delay_graph", "ping_graph", "graph_numbers",
        "facts", "hardware", "discovery", "interface_graphs", "interface_table", "devices",
        "site_graphs", "bands", "attention", "counts", "wan_circuits", "high_priority", "events",
        "health", "browse", "site_facts", "note", "combined", "group_delay",
    ]  # fmt: skip
    title: str
    look: str
    width: Literal["full", "half"]
    height: Literal["low", "middle", "high"]
    collectors: tuple[CollectorId, ...] = ()
    collector_id: CollectorId | None = None
    notes: tuple[str, ...] = ()
    selection: SelectionView | None = None
    per_site: Literal["one", "two", "all"] | None = None
    which: Literal["wan", "wan_sticky", "watched", "all", "ignored", "chosen"] | None = None
    interfaces: tuple[InterfaceListRow, ...] = ()
    device_rows: tuple[DeviceRow, ...] = ()
    total: int = 0
    offset: int = 0
    more: int = 0
    summary: DeviceSummary | None = None
    sites: tuple[SiteGraphView, ...] = ()
    site: SiteRef | None = None
    text: str | None = None
