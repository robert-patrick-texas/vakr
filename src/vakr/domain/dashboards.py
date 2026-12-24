"""Custom pages: named, ordered sets of sections that people define (UI-004, DASH-007, ADR-041).

The built-in dashboards (overview, rankings, high-priority, WAN) are pages;
a custom page is a metadata record, so it survives restarts, travels
with metadata backups (BAK-T01), and can be shown on a kiosk display. The
record keeps its first name, dashboard, and its parts are called widgets here.

- **About (ADR-041).** A page is about a set of devices, or about any device:
  then it is made once and opened for one device by its address.

- **Ownership (META-008).** Every dashboard is API-managed in this
  release; file-managed dashboards from ``/etc/vakr/dashboards.toml`` are
  a recorded gap, and the field is stored so they can arrive without a
  migration.
- **Visibility.** Always ``private``, which means that nobody sees it without
  signing in; everyone signed in sees every page. Public publication is
  deferred past the MVP (27.4), and the field is stored for it.
- **Widget schema (DASH-007).** ``widget_schema`` names the version of the
  stored widget JSON; ``vakr.domain.dashboard_codec`` upgrades older
  versions when a dashboard is read.
- **Concurrency (DB-003).** ``version`` starts at 1 and grows with each
  change; a change based on an older version is a conflict, never a silent
  overwrite.

Dependencies:
    dataclasses, datetime, enum: Frozen records.
    vakr.domain.checks, dashboard_frame, dashboard_kinds, dashboard_sections,
    dashboard_widgets, errors, ids, ownership, timestamps.

Safety:
    Names, descriptions, and titles are display text; the record holds no
    credentials.

Example:
    >>> MIN_REFRESH_S, DEFAULT_REFRESH_S, MAX_REFRESH_S, MAX_WIDGETS
    (15, 60, 3600, 24)
"""

from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum

from vakr.domain.checks import require_enum, require_instance, require_int, require_name
from vakr.domain.dashboard_frame import PageAbout
from vakr.domain.dashboard_kinds import SPECS
from vakr.domain.dashboard_sections import Section
from vakr.domain.dashboard_widgets import WIDGET_TYPES, PinnedInterfaces, RankingWidget, Widget
from vakr.domain.errors import ValidationError
from vakr.domain.ids import DashboardId
from vakr.domain.ownership import ManagedBy
from vakr.domain.timestamps import require_utc

MAX_NAME_LENGTH = 80
MAX_DESCRIPTION_LENGTH = 500
MAX_ACTOR_LENGTH = 128
MAX_WIDGETS = 24
"""Sections of one page (Appendix E.61)."""
MAX_ROWS = 1200
"""Table rows that one answer of a page carries: what 12 widgets could ask before E.61."""
MAX_GRAPHS = 240
"""Graphs of one page. A page asks only for those in sight (Appendix E.61)."""
MAX_RANKING_WIDGETS = 2
"""Rankings scan samples, so a dashboard holds at most two (12.9's 2 s budget, E.31)."""
MIN_REFRESH_S = 15
DEFAULT_REFRESH_S = 60
MAX_REFRESH_S = 3600
"""Seconds between refreshes of a dashboard page; the kiosk bounds of E.31."""
MAX_DASHBOARDS = 200
"""Dashboards one installation keeps, so the list stays one bounded read (E.31)."""
WIDGET_SCHEMA = 4
"""The widget JSON version this release writes (DASH-007)."""


class Visibility(StrEnum):
    """Who may see a dashboard; only ``PRIVATE`` exists before public dashboards (27.4)."""

    PRIVATE = "private"


def require_dashboard_text(name: object, description: object) -> None:
    """Require a dashboard name and description within their bounds.

    Args:
        name: Candidate name: 1 to ``MAX_NAME_LENGTH`` characters, one line, trimmed.
        description: Candidate description: at most ``MAX_DESCRIPTION_LENGTH``.

    Returns:
        None

    Raises:
        ValidationError: If either breaks its rule.
    """
    require_name(name, "name")
    if isinstance(name, str) and len(name) > MAX_NAME_LENGTH:
        raise ValidationError(f"name must be at most {MAX_NAME_LENGTH} characters", field="name")
    if not isinstance(description, str) or len(description) > MAX_DESCRIPTION_LENGTH:
        raise ValidationError(
            f"description must be text of at most {MAX_DESCRIPTION_LENGTH} characters",
            field="description",
        )


def page_rows(widgets: tuple[Widget, ...]) -> int:
    """Count the most table rows that one answer of a page carries.

    Args:
        widgets: The page's sections.

    Returns:
        int: The rows.

    Raises:
        None
    """
    return sum(w.rows if isinstance(w, Section)
               else len(w.interfaces) if isinstance(w, PinnedInterfaces) else w.limit
               for w in widgets)  # fmt: skip


def require_widgets(widgets: object, about: PageAbout = PageAbout.SET) -> None:
    """Require an ordered widget list within the bounds of E.31 and E.61.

    Args:
        widgets: Candidate tuple of widgets.
        about: What the page is about.

    Returns:
        None

    Raises:
        ValidationError: If it is not a tuple of widgets, one does not fit the page, or
            the page holds too many widgets, rankings, rows or graphs.
    """
    if not isinstance(widgets, tuple) or len(widgets) > MAX_WIDGETS:
        raise ValidationError(f"a page holds at most {MAX_WIDGETS} sections", field="widgets")
    for n, widget in enumerate(widgets):
        if not isinstance(widget, WIDGET_TYPES):
            raise ValidationError("widgets must be dashboard widgets", field="widgets")
        if isinstance(widget, Section):
            _require_fit(widget, about, f"widgets[{n}]")
    sections = [w for w in widgets if isinstance(w, Section)]
    rankings = sum(isinstance(w, RankingWidget) for w in widgets)
    for found, most, what in (
        (rankings, MAX_RANKING_WIDGETS, "ranking widgets"),
        (page_rows(widgets), MAX_ROWS, "table rows"),
        (sum(s.graphs for s in sections), MAX_GRAPHS, "graphs"),
    ):
        if found > most:
            raise ValidationError(f"a page holds at most {most} {what}, not {found}",
                                  field="widgets")  # fmt: skip


def _require_fit(section: Section, about: PageAbout, where: str) -> None:
    """Require that a section can stand on its page.

    Args:
        section: The section.
        about: What the page is about.
        where: Its path, such as ``widgets[2]``.

    Returns:
        None

    Raises:
        ValidationError: If it needs one device and the page has none, or it names devices
            beside the page's own.
    """
    spec = SPECS[section.kind]
    if about is PageAbout.SET and spec.one_device:
        raise ValidationError(f"{where}: {section.kind.value} needs a page for any device",
                              field=f"{where}.kind")  # fmt: skip
    if about is PageAbout.DEVICE and "which" in spec.has and section.devices:
        raise ValidationError(f"{where}: this page shows the interfaces of its own device",
                              field=f"{where}.devices")  # fmt: skip


@dataclass(frozen=True, slots=True)
class UnreadableDashboard:
    """A stored page that this release cannot read, with what its row still says (E.61 #21).

    A page that a newer release saved, or a damaged one, must not hide the other pages.

    Attributes:
        id: The page.
        name: Its name.
        description: Its description.
        refresh_s: Seconds between refreshes.
        updated_by: Who changed it last.
        updated_at: When (UTC).
        version: Its version.
        reason: Why it can't be read, for a person.
    """

    id: DashboardId
    name: str
    description: str
    refresh_s: int
    updated_by: str
    updated_at: datetime
    version: int
    reason: str


@dataclass(frozen=True, slots=True)
class Dashboard:
    """A custom page (5.x Dashboard; UI-004, DASH-007, ADR-041).

    Attributes:
        id: Immutable UUID.
        name: Unique display name, 1 to ``MAX_NAME_LENGTH`` characters.
        description: Optional text, at most ``MAX_DESCRIPTION_LENGTH`` characters.
        widgets: Up to ``MAX_WIDGETS`` widgets, in display order.
        refresh_s: Seconds between refreshes, ``MIN_REFRESH_S`` to ``MAX_REFRESH_S``.
        managed_by: Owner (META-008); API-managed in this release.
        visibility: ``PRIVATE`` until public dashboards arrive.
        created_by: Who created it: a username, ``local:<account>``, or ``cli:<login>``.
        created_at: When (UTC).
        updated_by: Who changed it last.
        updated_at: When (UTC).
        version: Optimistic-concurrency version (DB-003).
        about: A set of devices, or any device (ADR-041).
    """

    id: DashboardId
    name: str
    description: str
    widgets: tuple[Widget, ...]
    refresh_s: int
    managed_by: ManagedBy
    visibility: Visibility
    created_by: str
    created_at: datetime
    updated_by: str
    updated_at: datetime
    version: int = 1
    about: PageAbout = PageAbout.SET

    def __post_init__(self) -> None:
        """Validate the dashboard.

        Args:
            None

        Returns:
            None

        Raises:
            ValidationError: If a field breaks its rule.
        """
        require_dashboard_text(self.name, self.description)
        require_enum(self.about, PageAbout, "about")
        require_widgets(self.widgets, self.about)
        require_int(self.refresh_s, "refresh_s", minimum=MIN_REFRESH_S, maximum=MAX_REFRESH_S)
        require_instance(self.managed_by, ManagedBy, "managed_by")
        require_enum(self.visibility, Visibility, "visibility")
        for name in ("created_by", "updated_by"):
            actor = getattr(self, name)
            require_name(actor, name)
            if len(actor) > MAX_ACTOR_LENGTH:
                raise ValidationError(
                    f"{name} must be at most {MAX_ACTOR_LENGTH} characters", field=name
                )
        require_utc(self.created_at, "created_at")
        require_utc(self.updated_at, "updated_at")
        require_int(self.version, "version", minimum=1)
