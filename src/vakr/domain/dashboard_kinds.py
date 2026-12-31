"""The kinds of section that a custom page can hold, in one table (ADR-041, E.61, DASH-010).

``SPECS`` says for each kind how it can be drawn, whether it needs a page for one device,
which choices it takes, and how many rows or graphs it may ask for. The record, the JSON
codec, the page's budget and the API's schemas all follow this table, so a new kind is one
line here and one schema.

Dependencies:
    dataclasses, enum: A frozen record and closed vocabularies.
    vakr.domain.dashboard_frame: The look of a section with one drawing.

Safety:
    Constants only.

Example:
    >>> SPECS[SectionKind.DELAY_GRAPH].looks, SPECS[SectionKind.DELAY_GRAPH].one_device
    (('line', 'range', 'color'), True)
"""

from dataclasses import dataclass
from enum import StrEnum

from vakr.domain.dashboard_frame import STANDARD

MAX_SITE_CIRCUITS = 4
"""WAN circuits that one graph for each site names (Appendix E.61)."""
MAX_GROUP = 8
"""Devices in one graph of a group's delay; the next ones are the section's next part."""


class SectionKind(StrEnum):
    """The kinds of section that widget schemas 4 and 5 add."""

    HEAD = "head"
    KEY_FIGURES = "key_figures"
    PING_STRIPS = "ping_strips"
    DELAY_GRAPH = "delay_graph"
    PING_GRAPH = "ping_graph"
    GRAPH_NUMBERS = "graph_numbers"
    FACTS = "facts"
    HARDWARE = "hardware"
    DISCOVERY = "discovery"
    INTERFACE_GRAPHS = "interface_graphs"
    INTERFACE_TABLE = "interface_table"
    DEVICES = "devices"
    SITE_GRAPHS = "site_graphs"
    BANDS = "bands"
    COMBINED = "combined"
    GROUP_DELAY = "group_delay"
    ATTENTION = "attention"
    COUNTS = "counts"
    WAN_CIRCUITS = "wan_circuits"
    HIGH_PRIORITY = "high_priority"
    EVENTS = "events"
    HEALTH = "health"
    BROWSE = "browse"
    SITE_FACTS = "site_facts"
    NOTE = "note"


class Which(StrEnum):
    """Which interfaces of its devices a section shows."""

    WAN = "wan"
    WAN_STICKY = "wan_sticky"
    WATCHED = "watched"  # High priority, Primary, WAN and sticky (E.56 #3)
    ALL = "all"  # every one that vakr polls: an Ignored one has no values (E.45 #18)
    IGNORED = "ignored"  # by name alone, in a table: vakr does not poll them
    CHOSEN = "chosen"


class PerSite(StrEnum):
    """How many devices stand for a site: one, the best and worst two, or all (E.60 #8)."""

    ONE = "one"
    TWO = "two"
    ALL = "all"


@dataclass(frozen=True, slots=True)
class SectionSpec:
    """What one kind of section can be.

    Attributes:
        looks: Its drawings; the first is the default.
        has: The choices it takes, by field name.
        limit: Its default number of rows, graphs or sites, and the most; 0 for none.
        one_device: Only a page for any device can hold it.
        graphs: Graphs that it draws for each unit of ``limit``, or in all without one.
        rows: Whether ``limit`` counts table rows that the page's answer carries.
        chosen: The fewest and the most interfaces of a kind that takes only those chosen one
            by one, without a rule; 0 for the others.
    """

    looks: tuple[str, ...] = (STANDARD,)
    has: frozenset[str] = frozenset()
    limit: tuple[int, int] = (0, 0)
    one_device: bool = False
    graphs: int = 0
    rows: bool = False
    chosen: tuple[int, int] = (0, 0)


_PLOTS = ("radar", "usual", "delay_loss", "map", "bars", "columns", "dots", "squares", "strips")
_ROWS = frozenset({"devices", "limit"})
_WHO = frozenset({"collector"})
_INTERFACES = frozenset({"devices", "which", "interfaces", "limit"})
SPECS: dict[SectionKind, SectionSpec] = {
    SectionKind.HEAD: SectionSpec(one_device=True),
    SectionKind.KEY_FIGURES: SectionSpec(one_device=True),
    SectionKind.PING_STRIPS: SectionSpec(has=_WHO, one_device=True, graphs=1),
    SectionKind.DELAY_GRAPH: SectionSpec(("line", "range", "color"), _WHO, one_device=True,
                                         graphs=1),
    SectionKind.PING_GRAPH: SectionSpec(has=_WHO, one_device=True, graphs=1),
    SectionKind.GRAPH_NUMBERS: SectionSpec(has=_WHO, one_device=True),
    SectionKind.FACTS: SectionSpec(one_device=True),
    SectionKind.HARDWARE: SectionSpec(one_device=True),
    SectionKind.DISCOVERY: SectionSpec(one_device=True),
    SectionKind.INTERFACE_GRAPHS: SectionSpec(("traffic", "use", "packets", "errors", "state"),
                                              _INTERFACES | _WHO, (12, 24), graphs=1),
    SectionKind.INTERFACE_TABLE: SectionSpec(has=_INTERFACES, limit=(100, 500), rows=True),
    SectionKind.DEVICES: SectionSpec(_PLOTS, _WHO | {"devices", "per_site"}, graphs=1),
    SectionKind.SITE_GRAPHS: SectionSpec(("ping", "ping_wan"), _WHO | _ROWS, (24, 100), graphs=1),
    SectionKind.BANDS: SectionSpec(("inbound", "outbound", "together", "three"),
                                   _WHO | {"interfaces"}, graphs=1, chosen=(1, 4)),
    SectionKind.COMBINED: SectionSpec(("all", "traffic", "use", "packets", "errors"),
                                      _WHO | {"interfaces"}, graphs=1, chosen=(2, 12)),
    SectionKind.GROUP_DELAY: SectionSpec(has=_WHO | {"devices"}, graphs=1),
    SectionKind.ATTENTION: SectionSpec(("names", "list"), _ROWS, (25, 100), rows=True),
    SectionKind.COUNTS: SectionSpec(has=frozenset({"devices"})),
    SectionKind.WAN_CIRCUITS: SectionSpec(has=_ROWS, limit=(25, 100), rows=True),
    SectionKind.HIGH_PRIORITY: SectionSpec(has=_ROWS, limit=(25, 100), rows=True),
    SectionKind.EVENTS: SectionSpec(),
    SectionKind.HEALTH: SectionSpec(),
    SectionKind.BROWSE: SectionSpec(),
    SectionKind.SITE_FACTS: SectionSpec(has=frozenset({"site_id"})),
    SectionKind.NOTE: SectionSpec(has=frozenset({"text"})),
}  # fmt: skip
"""Every kind since schema 4; ``vakr.domain.dashboard_widgets`` holds the four before it."""
