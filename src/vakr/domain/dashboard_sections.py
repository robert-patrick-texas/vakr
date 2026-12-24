"""One section of a custom page, checked against the table of kinds (ADR-041, E.61, DASH-010).

A definition only names what a page reads. ``vakr.query`` works out the devices and the
interfaces at each read, and the values of graphs come from the history routes. A choice
that a kind does not take is refused, so a page never holds a setting that does nothing.

Dependencies:
    dataclasses, typing, unicodedata: Frozen records, and what a character is.
    vakr.domain.checks, dashboard_frame, dashboard_kinds, device_terms, errors, ids.

Safety:
    Every list is bounded. A note is plain text: no page shows it as markup. It may hold
    tabs and emoji, but no control character and none that turns the text around.

Example:
    >>> section = make_section(SectionKind.SITE_GRAPHS, "Each site", look="ping_wan")
    >>> section.limit, section.collector, section.graphs
    (24, 'both', 48)
"""

import unicodedata
from dataclasses import dataclass
from typing import Any

from vakr.domain.checks import require_enum, require_int, require_name, require_uuid
from vakr.domain.dashboard_frame import STANDARD, Height, Width, require_frame
from vakr.domain.dashboard_kinds import MAX_SITE_CIRCUITS, SPECS, PerSite, SectionKind, Which
from vakr.domain.device_terms import DeviceTerm, require_terms
from vakr.domain.errors import ValidationError
from vakr.domain.ids import InterfaceId, SiteId

BOTH = "both"
"""The collector choice that shows every collector, each one apart (MPOS-008)."""
MAX_POSITION_LENGTH = 255
MAX_CHOSEN = 50
"""Interfaces chosen one by one in one section, as many as a pinned widget (E.31)."""
MAX_BANDS = 4
"""Circuits in one graph of stacked bands (Appendix E.61)."""
MAX_NOTE_LENGTH = 2000
_LAYOUT = "\t\n\r"
"""The control characters that a note may hold: a tab and the ends of lines."""
_TURNS = frozenset(map(chr, (*range(0x202A, 0x202F), *range(0x2066, 0x206A))))
"""Characters that show the text after them in another order than it was typed."""


_UNSET: dict[str, Any] = {"collector": None, "devices": (), "per_site": None, "which": None,
                          "interfaces": (), "limit": None, "text": "", "site_id": None}  # fmt: skip


@dataclass(frozen=True, slots=True)
class Section:
    """One section of a custom page; a choice that its kind does not take stays unset.

    Attributes:
        kind: What it shows.
        title: Heading.
        look: How it is drawn: one of the kind's ``looks``.
        width: Full or half of the page.
        height: Low, middle or high.
        collector: ``both``, or the name of one position. With one collector that gives
            data the choice is ignored.
        devices: Which devices, as terms.
        per_site: How many devices of each site stand on a plot.
        which: Which interfaces of those devices.
        interfaces: The interfaces chosen one by one, or the circuits of stacked bands.
        limit: Most rows, graphs or sites.
        text: The text of a note.
        site_id: The site of a site's facts.
    """

    kind: SectionKind
    title: str
    look: str = STANDARD
    width: Width = Width.FULL
    height: Height = Height.MIDDLE
    collector: str | None = None
    devices: tuple[DeviceTerm, ...] = ()
    per_site: PerSite | None = None
    which: Which | None = None
    interfaces: tuple[InterfaceId, ...] = ()
    limit: int | None = None
    text: str = ""
    site_id: SiteId | None = None

    def __post_init__(self) -> None:
        """Validate the section against its kind.

        Args:
            None

        Returns:
            None

        Raises:
            ValidationError: If a field breaks its rule, or the kind does not take it.
        """
        require_frame(self.title, self.width, self.height)
        require_enum(self.kind, SectionKind, "kind")
        spec = SPECS[self.kind]
        if self.look not in spec.looks:
            raise ValidationError(f"look must be one of {', '.join(spec.looks)}", field="look")
        for name, unset in _UNSET.items():
            if name not in spec.has and getattr(self, name) != unset:
                raise ValidationError(f"{self.kind.value} takes no {name}", field=name)
        require_terms(self.devices)
        if "collector" in spec.has:
            require_name(self.collector, "collector")
            if len(str(self.collector)) > MAX_POSITION_LENGTH:
                raise ValidationError("collector is too long", field="collector")
        if "per_site" in spec.has:
            require_enum(self.per_site, PerSite, "per_site")
        if "limit" in spec.has:
            require_int(self.limit, "limit", minimum=1, maximum=spec.limit[1])
        if "site_id" in spec.has:
            require_uuid(self.site_id, "site_id")
        if "text" in spec.has:
            _require_note(self.text)
        self._require_interfaces("which" in spec.has)

    def _require_interfaces(self, by_rule: bool) -> None:
        """Require the interfaces that were chosen one by one.

        Args:
            by_rule: Whether the kind takes a rule, so that a list needs the rule ``chosen``.

        Returns:
            None

        Raises:
            ValidationError: If the list is empty, too long, or not wanted.
        """
        if by_rule:
            require_enum(self.which, Which, "which")
        if self.which is Which.IGNORED and self.kind is not SectionKind.INTERFACE_TABLE:
            raise ValidationError("an Ignored interface has no graph", field="which")
        chosen = self.which is Which.CHOSEN if by_rule else self.kind is SectionKind.BANDS
        if chosen and self.devices:
            raise ValidationError("interfaces chosen one by one take no devices", field="devices")
        if not chosen:
            if self.interfaces:
                raise ValidationError("interfaces need the rule chosen", field="interfaces")
            return
        most = MAX_CHOSEN if by_rule else MAX_BANDS
        ids = self.interfaces
        if not isinstance(ids, tuple) or not 1 <= len(ids) <= most:
            raise ValidationError(f"interfaces must hold 1 to {most} interface UUIDs",
                                  field="interfaces")  # fmt: skip
        for one in ids:
            require_uuid(one, "interfaces")
        if len(set(ids)) != len(ids):
            raise ValidationError("an interface is chosen only once", field="interfaces")

    @property
    def graphs(self) -> int:
        """Return the most graphs that the section draws (Appendix E.61).

        Args:
            None

        Returns:
            int: The count, whether or not they are in sight.

        Raises:
            None
        """
        each = SPECS[self.kind].graphs * (self.limit or 1)
        return each * {"ping_wan": 2, "three": 3}.get(self.look, 1)

    @property
    def rows(self) -> int:
        """Return the most table rows that the page's answer carries for the section.

        Args:
            None

        Returns:
            int: The count; 0 for a section without a table of its own.

        Raises:
            None
        """
        if self.look == "ping_wan":
            return (self.limit or 0) * MAX_SITE_CIRCUITS
        return (self.limit or 0) if SPECS[self.kind].rows else 0


def _require_note(text: object) -> None:
    """Require the plain text of a note.

    Args:
        text: Candidate text, of one or more lines.

    Returns:
        None

    Raises:
        ValidationError: If it is empty, too long, or has a character that no text needs.
    """
    if not isinstance(text, str) or not text.strip() or len(text) > MAX_NOTE_LENGTH:
        raise ValidationError(f"text must hold 1 to {MAX_NOTE_LENGTH} characters", field="text")
    for char in text:
        control = unicodedata.category(char) in ("Cc", "Cs") and char not in _LAYOUT
        if control or char in _TURNS:
            raise ValidationError(f"text must not contain U+{ord(char):04X}", field="text")


def make_section(kind: SectionKind, title: str, **given: Any) -> Section:
    """Build a section, with the kind's defaults for the choices that are not given.

    Args:
        kind: What it shows.
        title: Heading.
        **given: Fields of ``Section``.

    Returns:
        Section: The section.

    Raises:
        ValidationError: If a field breaks its rule.
    """
    spec = SPECS[kind]
    usual: dict[str, Any] = {"collector": BOTH, "per_site": PerSite.ALL, "which": Which.WAN,
                             "limit": spec.limit[0]}  # fmt: skip
    filled: dict[str, Any] = {k: v for k, v in usual.items() if k in spec.has}
    filled |= {"look": spec.looks[0]} | given
    return Section(kind, title, **filled)
