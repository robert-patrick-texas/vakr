"""Bodies of the sections that custom pages add, one model for each kind (ADR-041, E.61, API-008).

The rules live in ``vakr.domain.dashboard_kinds`` and ``dashboard_section_codec``. These
models declare the same shape for OpenAPI, so the web UI's generated types know each kind
with its own choices. A test holds them to the table of kinds.

Dependencies:
    pydantic: Body models.
    vakr.api.schemas_inventory: The length of a name in NFC form.
    vakr.domain: Bounds and vocabularies.

Safety:
    Definitions hold display names, UUIDs, patterns and plain text only.

Example:
    >>> EventsIn(kind="events", title="Events").width
    'full'
"""

from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from vakr.api.schemas_inventory import nfc_at_most
from vakr.domain import dashboard_sections as s
from vakr.domain.dashboard_frame import MAX_TITLE_LENGTH
from vakr.domain.device_terms import MAX_KIND_LENGTH, MAX_TERMS
from vakr.domain.name_patterns import MAX_PATTERN_LENGTH

STRICT = ConfigDict(extra="forbid")
Title = Annotated[str, Field(min_length=1, json_schema_extra={"maxLength": MAX_TITLE_LENGTH}),
                  nfc_at_most(MAX_TITLE_LENGTH)]  # fmt: skip
Collector = Annotated[
    str,
    Field(min_length=1, max_length=s.MAX_POSITION_LENGTH,
          description="`both`, or the name of a position. Ignored while one collector gives data."),
]  # fmt: skip
Which = Literal["wan", "wan_sticky", "watched", "all", "chosen"]
WhichRows = Literal["wan", "wan_sticky", "watched", "all", "ignored", "chosen"]


class FrameIn(BaseModel):
    """What every section has: a heading, a width and a height."""

    model_config = STRICT
    title: Title
    width: Literal["full", "half"] = "full"
    height: Literal["low", "middle", "high"] = "middle"


class RecordTermIn(BaseModel):
    """A term that names a record by its UUID; an operator by its key in hirdir."""

    model_config = STRICT
    by: Literal["device", "site", "region", "operator", "tag", "group"]
    id: UUID
    without: bool = Field(default=False, description="Take these devices out.")


class KindTermIn(BaseModel):
    """A term that names the type of a device's model, or `Kind not known`."""

    model_config = STRICT
    by: Literal["kind"]
    text: str = Field(min_length=1, max_length=MAX_KIND_LENGTH)
    without: bool = Field(default=False, description="Take these devices out.")


class PatternTermIn(BaseModel):
    """A term that names devices by a pattern: `*` is any run of characters, `?` is one."""

    model_config = STRICT
    by: Literal["pattern"]
    text: str = Field(min_length=1, max_length=MAX_PATTERN_LENGTH)
    without: bool = Field(default=False, description="Take these devices out.")


TermIn = Annotated[RecordTermIn | KindTermIn | PatternTermIn, Field(discriminator="by")]
Terms = Annotated[
    list[TermIn], Field(max_length=MAX_TERMS, description="An empty list means every device.")
]


class _PlainIn(FrameIn):
    """A section with one drawing."""

    look: Literal["standard"] = "standard"


class _DrawnIn(FrameIn):
    """A section that shows one collector or both, each one apart."""

    collector: Collector = s.BOTH


class _ListedIn(FrameIn):
    """What the chosen devices have, in rows."""

    devices: Terms = Field(default_factory=list)
    limit: int = Field(default=25, ge=1, le=100)


class _RowsIn(_ListedIn):
    """A table with one drawing."""

    look: Literal["standard"] = "standard"


class HeadIn(_PlainIn):
    """The page's device: its state and since when, its place, its comment, and its warnings."""

    kind: Literal["head"]


class KeyFiguresIn(_PlainIn):
    """The newest figures of the page's device."""

    kind: Literal["key_figures"]


class PingStripsIn(_DrawnIn):
    """The device's ping by the hour, one strip for each collector."""

    kind: Literal["ping_strips"]
    look: Literal["standard"] = "standard"


class DelayGraphIn(_DrawnIn):
    """The device's delay as a line, a line with its range, or colored steps."""

    kind: Literal["delay_graph"]
    look: Literal["line", "range", "color"] = "line"


class PingGraphIn(_DrawnIn):
    """The device's delay with its spread, its jitter and its loss in one graph."""

    kind: Literal["ping_graph"]
    look: Literal["standard"] = "standard"


class GraphNumbersIn(_DrawnIn):
    """What the ping graphs rest on: numbers, quality markers, and the CSV and JSON files."""

    kind: Literal["graph_numbers"]
    look: Literal["standard"] = "standard"


class FactsIn(_PlainIn):
    """All facts of the device, with each collector's verdict."""

    kind: Literal["facts"]


class HardwareIn(_PlainIn):
    """The device's hardware, observed and declared, with its changes."""

    kind: Literal["hardware"]


class DiscoveryIn(_PlainIn):
    """The device's newest discovery, and its identity reviews."""

    kind: Literal["discovery"]


class InterfaceGraphsIn(_DrawnIn):
    """A graph for each interface: traffic, use of capacity, or errors and drops."""

    kind: Literal["interface_graphs"]
    look: Literal["traffic", "use", "packets", "errors", "state"] = "traffic"
    devices: Terms = Field(default_factory=list)
    which: Which = "wan"
    interfaces: list[UUID] = Field(default_factory=list, max_length=s.MAX_CHOSEN)
    limit: int = Field(default=12, ge=1, le=24)


class InterfaceTableIn(_PlainIn):
    """Interfaces with current values."""

    kind: Literal["interface_table"]
    devices: Terms = Field(default_factory=list)
    which: WhichRows = "wan"
    interfaces: list[UUID] = Field(default_factory=list, max_length=s.MAX_CHOSEN)
    limit: int = Field(default=100, ge=1, le=500)


class DevicesIn(_DrawnIn):
    """Devices on a plot."""

    kind: Literal["devices"]
    look: Literal["radar", "usual", "delay_loss", "map", "bars", "columns", "dots", "squares",
                  "strips"] = "radar"  # fmt: skip
    devices: Terms = Field(default_factory=list)
    per_site: Literal["one", "two", "all"] = "all"


class SiteGraphsIn(_DrawnIn):
    """A graph for each site: its ping, or its ping over the use of its WAN circuits."""

    kind: Literal["site_graphs"]
    look: Literal["ping", "ping_wan"] = "ping"
    devices: Terms = Field(default_factory=list)
    limit: int = Field(default=24, ge=1, le=100)


class BandsIn(_DrawnIn):
    """The traffic of one to four circuits, stacked: one direction, together, or three graphs."""

    kind: Literal["bands"]
    look: Literal["inbound", "outbound", "together", "three"] = "inbound"
    interfaces: list[UUID] = Field(min_length=1, max_length=4)


class CombinedIn(_DrawnIn):
    """The sum of 2 to 12 interfaces: traffic, use of capacity, packets, errors and drops."""

    kind: Literal["combined"]
    look: Literal["all", "traffic", "use", "packets", "errors"] = "all"
    interfaces: list[UUID] = Field(min_length=2, max_length=12)


class GroupDelayIn(_PlainIn, _DrawnIn):
    """The delay of up to 8 devices in one graph, a line for each."""

    kind: Literal["group_delay"]
    devices: Terms = Field(default_factory=list)


class AttentionIn(_ListedIn):
    """The chosen devices that need attention: by site with names, or a line for each device."""

    kind: Literal["attention"]
    look: Literal["names", "list"] = "names"


class CountsIn(_PlainIn):
    """The chosen devices, counted by state."""

    kind: Literal["counts"]
    devices: Terms = Field(default_factory=list)


class WanCircuitsIn(_RowsIn):
    """The WAN circuits of the chosen devices and sites."""

    kind: Literal["wan_circuits"]


class HighPriorityIn(_RowsIn):
    """The High priority interfaces of the chosen devices and sites."""

    kind: Literal["high_priority"]


class EventsIn(_PlainIn):
    """The recent events of the overview."""

    kind: Literal["events"]


class HealthIn(_PlainIn):
    """The collectors, the spool and the databases."""

    kind: Literal["health"]


class BrowseIn(_PlainIn):
    """The lists by carrier, region, site, tag and group."""

    kind: Literal["browse"]


class SiteFactsIn(_PlainIn):
    """The facts of one site."""

    kind: Literal["site_facts"]
    site_id: UUID


class NoteIn(_PlainIn):
    """A note as plain text; never markup."""

    kind: Literal["note"]
    text: str = Field(min_length=1, max_length=s.MAX_NOTE_LENGTH)


SECTIONS = (HeadIn, KeyFiguresIn, PingStripsIn, DelayGraphIn, PingGraphIn, GraphNumbersIn,
            FactsIn, HardwareIn, DiscoveryIn, InterfaceGraphsIn, InterfaceTableIn, DevicesIn,
            SiteGraphsIn, BandsIn, AttentionIn, CountsIn, WanCircuitsIn, HighPriorityIn,
            EventsIn, HealthIn, BrowseIn, SiteFactsIn, NoteIn, CombinedIn,
            GroupDelayIn)  # fmt: skip
"""Every model, for the test that holds them to the table of kinds."""
SectionIn = (
    HeadIn | KeyFiguresIn | PingStripsIn | DelayGraphIn | PingGraphIn | GraphNumbersIn
    | FactsIn | HardwareIn | DiscoveryIn | InterfaceGraphsIn | InterfaceTableIn | DevicesIn
    | SiteGraphsIn | BandsIn | AttentionIn | CountsIn | WanCircuitsIn | HighPriorityIn
    | EventsIn | HealthIn | BrowseIn | SiteFactsIn | NoteIn | CombinedIn | GroupDelayIn
)  # fmt: skip
