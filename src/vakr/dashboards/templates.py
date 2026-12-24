"""Each standard page as a definition to copy (ADR-041, E.61 #18 and #19).

A person who wants another overview starts from a copy of it, not from an empty page. The
template holds every section of the standard page, so that a copy loses nothing. The
standard page itself never changes. A new section of a standard page needs a kind in
``vakr.domain.dashboard_kinds`` and a line here.

- **Overview:** the counts, the devices in trouble by name, the squares of every device,
  the WAN circuits, the High priority interfaces, the two rankings, the events, the
  collectors and databases, and the lists to browse.
- **Site:** the site's facts, its WAN circuits, the counts, the devices in trouble, and its
  devices as a table with strips, as dots and as squares.
- **Device:** the head with the state, since when and the warnings; the key figures, the ping
  strips, the delay; the interfaces as a table and as graphs, and the Ignored ones by name;
  the numbers and files of the graphs, the facts, the hardware, and the discovery with its
  reviews.

Dependencies:
    vakr.dashboards.service: The draft.
    vakr.domain: The sections.

Safety:
    Definitions only: no value, and no ID but the site's.

Example:
    >>> template(StandardPage.DEVICE).about.value
    'device'
"""

from collections.abc import Collection
from enum import StrEnum

from vakr.dashboards.service import DashboardDraft
from vakr.domain.dashboard_frame import Height, PageAbout, Width
from vakr.domain.dashboard_kinds import SectionKind, Which
from vakr.domain.dashboard_sections import make_section
from vakr.domain.dashboard_widgets import RankingKind, RankingWidget, Widget
from vakr.domain.dashboards import DEFAULT_REFRESH_S, MAX_DASHBOARDS, MAX_NAME_LENGTH
from vakr.domain.device_terms import DeviceTerm, TermBy
from vakr.domain.errors import ValidationError
from vakr.domain.inventory import Site

HALF = Width.HALF


class StandardPage(StrEnum):
    """The standard pages that can be copied."""

    OVERVIEW = "overview"
    SITE = "site"
    DEVICE = "device"


def _overview() -> tuple[Widget, ...]:
    """Return the sections of the overview, both of its views among them.

    Args:
        None

    Returns:
        tuple[Widget, ...]: The sections, in the page's order.

    Raises:
        None
    """
    k = SectionKind
    return (
        make_section(k.COUNTS, "Counts by state"),
        make_section(k.ATTENTION, "Needs attention", limit=100),
        make_section(k.DEVICES, "Devices by site", look="squares"),
        make_section(k.WAN_CIRCUITS, "WAN circuits"),
        make_section(k.HIGH_PRIORITY, "High-priority interfaces"),
        RankingWidget("Top utilization", RankingKind.UTILIZATION, width=HALF),
        RankingWidget("Top errors", RankingKind.ERRORS, width=HALF),
        make_section(k.EVENTS, "Recent events", width=HALF),
        make_section(k.HEALTH, "Collectors, spool, and databases", width=HALF),
        make_section(k.BROWSE, "Browse"),
    )


def _site(site: Site) -> tuple[Widget, ...]:
    """Return the sections of one site's page.

    Args:
        site: The site.

    Returns:
        tuple[Widget, ...]: The sections, each for this site alone.

    Raises:
        None
    """
    k, here = SectionKind, (DeviceTerm(TermBy.SITE, site.id),)
    return (
        make_section(k.SITE_FACTS, "Facts of the site", site_id=site.id),
        make_section(k.WAN_CIRCUITS, "WAN circuits", devices=here, limit=100),
        make_section(k.COUNTS, "Counts by state", devices=here),
        make_section(k.ATTENTION, "Needs attention", devices=here, limit=100),
        make_section(k.DEVICES, "Devices", look="strips", devices=here),
        make_section(k.DEVICES, "Delay", look="dots", devices=here, width=HALF),
        make_section(k.DEVICES, "State", look="squares", devices=here, width=HALF),
    )


def _device() -> tuple[Widget, ...]:
    """Return the sections of the page of one device.

    Args:
        None

    Returns:
        tuple[Widget, ...]: The sections, for any device.

    Raises:
        None
    """
    k = SectionKind
    return (
        make_section(k.HEAD, "Device"),
        make_section(k.KEY_FIGURES, "Key figures"),
        make_section(k.PING_STRIPS, "Ping"),
        make_section(k.DELAY_GRAPH, "Delay", look="range"),
        make_section(k.INTERFACE_TABLE, "Interfaces", which=Which.ALL, limit=500),
        make_section(k.INTERFACE_GRAPHS, "Traffic", which=Which.ALL, height=Height.LOW),
        make_section(k.INTERFACE_TABLE, "Ignored interfaces", which=Which.IGNORED, limit=500),
        make_section(k.GRAPH_NUMBERS, "About these graphs"),
        make_section(k.FACTS, "All facts"),
        make_section(k.HARDWARE, "Hardware"),
        make_section(k.DISCOVERY, "Discovery and identity reviews"),
    )


def template(page: StandardPage, site: Site | None = None, taken: Collection[str] = ()
             ) -> DashboardDraft:  # fmt: skip
    """Return a standard page as the draft of a new custom page.

    Args:
        page: The standard page.
        site: The site, for a site's page.
        taken: The names that other pages have.

    Returns:
        DashboardDraft: Every section of the page, under a name that is free.

    Raises:
        ValidationError: If a site's page has no site, or another page has one.
    """
    if (site is None) == (page is StandardPage.SITE):
        needs = "needs a site" if site is None else "takes no site"
        raise ValidationError(f"the {page.value} page {needs}", field="site")
    if page is StandardPage.DEVICE:
        return DashboardDraft(free_name("Device", taken), "", DEFAULT_REFRESH_S, _device(),
                              PageAbout.DEVICE)  # fmt: skip
    widgets, name = (_site(site), site.name) if site is not None else (_overview(), "Overview")
    return DashboardDraft(free_name(name, taken), "", DEFAULT_REFRESH_S, widgets)


def free_name(name: str, taken: Collection[str]) -> str:
    """Return the name of a copy that no other page has.

    Args:
        name: The name of what is copied.
        taken: The names that other pages have.

    Returns:
        str: Such as ``Overview, copy``, then ``Overview, copy 2``.

    Raises:
        None
    """
    for n in range(1, MAX_DASHBOARDS + 2):  # one more than there can be pages
        tail = ", copy" if n == 1 else f", copy {n}"
        found = name[: MAX_NAME_LENGTH - len(tail)].rstrip() + tail
        if found not in taken:
            break
    return found
