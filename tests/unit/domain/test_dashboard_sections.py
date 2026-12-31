"""The sections of custom pages: their table, bounds, JSON, and upgrades (ADR-041, E.61, DASH-007).

Dependencies:
    pytest; tests.contract.contract_dashboards; vakr.domain.

Example:
    $ uv run pytest tests/unit/domain/test_dashboard_sections.py
"""

from typing import Any

import pytest

from tests.contract.contract_dashboards import dashboard, every_section
from vakr.domain.dashboard_codec import widgets_from_json, widgets_to_json
from vakr.domain.dashboard_frame import Height, PageAbout, Width
from vakr.domain.dashboard_kinds import SPECS, SectionKind, Which
from vakr.domain.dashboard_page_codec import page_from_json, page_to_json
from vakr.domain.dashboard_sections import MAX_CHOSEN, MAX_NOTE_LENGTH, make_section
from vakr.domain.dashboard_widgets import (
    DeviceCriteria,
    DeviceSelection,
    PinnedInterfaces,
    RankingKind,
    RankingWidget,
)
from vakr.domain.dashboards import MAX_GRAPHS, MAX_ROWS, WIDGET_SCHEMA, page_rows
from vakr.domain.device_terms import (
    MAX_PATTERNS,
    MAX_TERMS,
    UNKNOWN_KIND,
    DeviceTerm,
    TermBy,
)
from vakr.domain.errors import ValidationError
from vakr.domain.ids import InterfaceId, SiteId, new_id

K = SectionKind
SITE = new_id(SiteId)


def ids(n: int) -> tuple[InterfaceId, ...]:
    """Return fresh interface IDs.

    Args:
        n: How many.

    Returns:
        tuple[InterfaceId, ...]: The IDs.

    Raises:
        None
    """
    return tuple(new_id(InterfaceId) for _ in range(n))


def test_e61_4_every_kind_round_trips_with_every_choice() -> None:
    """E.61 #4, DASH-007: encoding then decoding gives the same sections, all 25 kinds.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    sections = every_section()
    assert {s.kind for s in sections} == set(SectionKind)
    encoded = widgets_to_json(sections)
    assert widgets_from_json(WIDGET_SCHEMA, encoded) == sections
    for section, value in zip(sections, encoded, strict=True):
        frame = {"kind", "title", "look", "width", "height"}
        assert set(value) == frame | SPECS[section.kind].has  # every choice explicit


@pytest.mark.parametrize(
    "build",
    [
        lambda: make_section(K.DELAY_GRAPH, "x", look="radar"),
        lambda: make_section(K.EVENTS, "x", collector="east"),
        lambda: make_section(K.EVENTS, "x", limit=5),
        lambda: make_section(K.EVENTS, ""),
        lambda: make_section(K.EVENTS, "x" * 81),
        lambda: make_section(K.PING_GRAPH, "x", collector=""),
        lambda: make_section(K.PING_GRAPH, "x", collector="p" * 256),
        lambda: make_section(K.INTERFACE_GRAPHS, "x", limit=25),
        lambda: make_section(K.INTERFACE_TABLE, "x", limit=501),
        lambda: make_section(K.SITE_GRAPHS, "x", limit=0),
        lambda: make_section(K.SITE_GRAPHS, "x", limit=101),
        lambda: make_section(K.INTERFACE_TABLE, "x", which=Which.CHOSEN),
        lambda: make_section(K.INTERFACE_TABLE, "x", interfaces=ids(1)),
        lambda: make_section(K.INTERFACE_TABLE, "x", which=Which.CHOSEN,
                             interfaces=ids(MAX_CHOSEN + 1)),
        lambda: make_section(K.BANDS, "x"),
        lambda: make_section(K.BANDS, "x", interfaces=ids(5)),
        lambda: make_section(K.COMBINED, "x", interfaces=ids(1)),  # one interface is no sum
        lambda: make_section(K.COMBINED, "x", interfaces=ids(13)),
        lambda: make_section(K.GROUP_DELAY, "x", limit=8),
        lambda: make_section(K.BANDS, "x", interfaces=ids(1) * 2),
        lambda: make_section(K.NOTE, "x"),
        lambda: make_section(K.NOTE, "x", text=" "),
        lambda: make_section(K.NOTE, "x", text="n" * (MAX_NOTE_LENGTH + 1)),
        lambda: make_section(K.NOTE, "x", text="a\u202eb"),
        lambda: make_section(K.SITE_FACTS, "x"),
        lambda: make_section(K.DEVICES, "x", devices=tuple(
            DeviceTerm(TermBy.SITE, new_id(SiteId)) for _ in range(MAX_TERMS + 1))),
        lambda: make_section(K.DEVICES, "x", devices=tuple(
            DeviceTerm(TermBy.PATTERN, f"p{n}") for n in range(MAX_PATTERNS + 1))),
        lambda: make_section(K.DEVICES, "x", devices=(DeviceTerm(TermBy.SITE, SITE),
                                                     DeviceTerm(TermBy.SITE, SITE, True))),
        lambda: make_section(K.NOTE, "x", text=chr(0)),
        lambda: make_section(K.NOTE, "x", text=chr(0xD83D)),  # half of an emoji
        lambda: make_section(K.INTERFACE_GRAPHS, "x", which=Which.IGNORED),
        lambda: make_section(K.INTERFACE_TABLE, "x", which=Which.CHOSEN, interfaces=ids(1),
                             devices=(DeviceTerm(TermBy.SITE, SITE),)),
        lambda: DeviceTerm(TermBy.SITE, "Dallas"),
        lambda: DeviceTerm(TermBy.KIND, "k" * 65),
    ],
)  # fmt: skip
def test_dash010_a_section_refuses_what_its_kind_does_not_take(build: Any) -> None:
    """DASH-010, E.61: each bound, and each choice that a kind does not take, is refused.

    Args:
        build: Builds a record that breaks one rule.

    Returns:
        None

    Raises:
        None
    """
    with pytest.raises(ValidationError):
        build()


@pytest.mark.parametrize(
    ("value", "field"),
    [
        ({"kind": "events", "title": "t", "colour": "red"}, "widgets[0]"),
        ({"kind": "events", "title": "t", "width": "wide"}, "widgets[0].width"),
        ({"kind": "ranking", "title": "t", "ranking": "errors", "look": "bars"},
         "widgets[0].look"),
        ({"kind": "ranking", "title": "t", "ranking": "errors", "height": 3}, "widgets[0].height"),
        ({"kind": "devices", "title": "t", "devices": {}}, "widgets[0].devices"),
        ({"kind": "devices", "title": "t", "devices": [{"by": "name"}]},
         "widgets[0].devices[0].by"),
        ({"kind": "devices", "title": "t", "devices": [{"by": "site", "text": "Dallas"}]},
         "widgets[0].devices[0]"),
        ({"kind": "devices", "title": "t", "devices": [{"by": "site", "id": "Dallas"}]},
         "widgets[0].devices[0].id"),
        ({"kind": "devices", "title": "t", "devices": [{"by": "pattern", "text": " "}]},
         "widgets[0].devices[0].text"),
        ({"kind": "devices", "title": "t", "devices": [{"by": "kind", "text": ""}]},
         "widgets[0].devices[0].text"),
        ({"kind": "devices", "title": "t", "devices": [{"by": "kind", "text": "router",
                                                       "without": "yes"}]}, "widgets[0]"),
    ],
)  # fmt: skip
def test_dash007_a_section_is_refused_by_its_path(value: Any, field: str) -> None:
    """DASH-007: an unknown field, look, or term names where it stands.

    Args:
        value: The section's JSON.
        field: Start of the field that the error names.

    Returns:
        None

    Raises:
        None
    """
    with pytest.raises(ValidationError) as caught:
        widgets_from_json(WIDGET_SCHEMA, [value])
    assert (caught.value.field or "").startswith(field), caught.value.field


def test_c11_a_note_keeps_a_tab_and_an_emoji_as_they_were_typed() -> None:
    """E.61 #4: a note is plain text; the warning sign needs a character that names refuse.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    text = "Carrier" + chr(9) + "1234" + chr(10) + chr(0x26A0) + chr(0xFE0F) + " <b>Call first</b>"
    joined = chr(0x1F468) + chr(0x200D) + chr(0x1F527)  # one emoji, joined of two
    for typed in (text, joined, "one" + chr(13) + chr(10) + "two"):
        value = {"kind": "note", "title": "Shift", "text": typed}
        (note,) = widgets_from_json(WIDGET_SCHEMA, [value])
        assert widgets_to_json((note,))[0]["text"] == typed


@pytest.mark.parametrize(
    ("typed", "kept"),
    [(" Router ", "router"), ("KIND NOT KNOWN", UNKNOWN_KIND), (UNKNOWN_KIND, UNKNOWN_KIND)],
)
def test_e60_17_a_kind_is_one_word_however_it_is_typed(typed: str, kept: str) -> None:
    """E.61 #10: the site's counts give the word for an unknown kind, and a term takes it.

    Args:
        typed: The kind as sent.
        kept: The kind as stored.

    Returns:
        None

    Raises:
        None
    """
    terms = [{"by": "kind", "text": typed}]
    (section,) = widgets_from_json(WIDGET_SCHEMA, [{"kind": "counts", "title": "t",
                                                    "devices": terms}])  # fmt: skip
    assert widgets_to_json((section,))[0]["devices"][0]["text"] == kept


def test_e61_5_a_page_is_bounded_by_its_rows_and_its_graphs() -> None:
    """E.61 #5 and #6, DASH-010: rows and graphs count over the whole page.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    table = make_section(K.INTERFACE_TABLE, "t", limit=500)
    full = (table, table, make_section(K.WAN_CIRCUITS, "w", limit=100),
            make_section(K.ATTENTION, "a", limit=100))  # fmt: skip
    assert page_rows(full) == MAX_ROWS
    dashboard(widgets=full)
    with pytest.raises(ValidationError, match="1200 table rows, not 1201"):
        dashboard(widgets=(*full, make_section(K.HIGH_PRIORITY, "h", limit=1)))
    sites = make_section(K.SITE_GRAPHS, "s", look="ping_wan", limit=100)
    assert (sites.graphs, sites.rows) == (200, 400)  # up to four circuits for each site
    room = tuple(make_section(K.INTERFACE_GRAPHS, "g", limit=20) for _ in range(2))
    dashboard(widgets=(sites, *room))
    bands = make_section(K.BANDS, "b", look="three", interfaces=ids(2))
    with pytest.raises(ValidationError, match=f"{MAX_GRAPHS} graphs, not 243"):
        dashboard(widgets=(sites, *room, bands))


def test_dash010_a_sum_and_a_group_count_the_graphs_that_they_draw() -> None:
    """DASH-010, E.61 #5: every graph of a sum is four, one kind of it one, and a group one.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    ports = ids(12)
    whole, traffic = (make_section(K.COMBINED, "c", interfaces=ports, look=look)
                      for look in ("all", "traffic"))  # fmt: skip
    assert make_section(K.COMBINED, "c", interfaces=ids(2)).look == "all"
    assert (whole.graphs, traffic.graphs, make_section(K.GROUP_DELAY, "g").graphs) == (4, 1, 1)


def test_dash007_a_page_of_schema_4_opens_as_it_was() -> None:
    """DASH-007: schema 5 adds two kinds, and no page of before changes.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    before = tuple(s for s in every_section() if s.kind not in (K.COMBINED, K.GROUP_DELAY))
    stored = page_to_json(PageAbout.DEVICE, before)
    assert page_from_json(4, stored) == (PageAbout.DEVICE, before)


def test_e61_5_the_largest_dashboard_of_before_still_fits() -> None:
    """E.61 #5: twelve widgets of 100 rows, or with 50 pins, load as they were stored.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    rows = DeviceSelection("d", DeviceCriteria(site_id=SITE), 100)
    dashboard(widgets=(rows,) * 12)
    pins = (PinnedInterfaces("p", ids(50)),) * 10
    dashboard(widgets=(*pins, *(RankingWidget("r", RankingKind.ERRORS, limit=25),) * 2))


def test_e61_2_a_page_holds_only_the_sections_that_fit_it() -> None:
    """E.61 #2 and #4: one device's sections need a page for any device, which takes no selection.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    facts = make_section(K.FACTS, "f")
    dashboard(widgets=(facts,), about=PageAbout.DEVICE)
    with pytest.raises(ValidationError) as caught:
        dashboard(widgets=(make_section(K.EVENTS, "e"), facts))
    assert caught.value.field == "widgets[1].kind"
    chosen = make_section(K.INTERFACE_TABLE, "t", devices=(DeviceTerm(TermBy.SITE, SITE),))
    dashboard(widgets=(chosen,))
    with pytest.raises(ValidationError) as caught:
        dashboard(widgets=(chosen,), about=PageAbout.DEVICE)
    assert caught.value.field == "widgets[0].devices"


def test_e63_31_a_stored_list_of_trouble_stays_one_line_for_each_device() -> None:
    """E.63 #31, DASH-007: a page from before the choice keeps its list; a new one has names.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    old = {"kind": "attention", "title": "Trouble"}
    for schema in (1, 2, 3):
        _, (widget,) = page_from_json(schema, [old])
        assert widget == make_section(SectionKind.ATTENTION, "Trouble", look="list")
    _, (kept,) = page_from_json(WIDGET_SCHEMA, {"about": "set", "widgets": [
        old | {"look": "standard", "width": "half", "height": "middle"}]})  # fmt: skip
    half = make_section(SectionKind.ATTENTION, "Trouble", look="list", width=Width.HALF)
    assert kept == half
    assert make_section(SectionKind.ATTENTION, "New").look == "names"
    counts = {"kind": "counts", "title": "c", "look": "standard"}
    assert page_from_json(3, [counts])[1] == (make_section(SectionKind.COUNTS, "c"),)


def test_dash007_schema_3_gains_a_drawing_a_width_and_a_height() -> None:
    """DASH-007, E.61 #3: a widget of schema 3 keeps its look: full width, middle height.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    old = [{"kind": "device_selection", "title": "Core", "criteria": {"site_id": str(SITE)},
            "limit": 10}]  # fmt: skip
    about, (widget,) = page_from_json(3, old)
    assert about is PageAbout.SET
    assert widget == DeviceSelection("Core", DeviceCriteria(site_id=SITE), 10)
    assert (widget.width, widget.height) == (Width.FULL, Height.MIDDLE)
    now = page_to_json(about, (widget,))
    frame = {"look": "standard", "width": "full", "height": "middle"}
    assert now == {"about": "set", "widgets": [old[0] | frame]}
    assert page_from_json(WIDGET_SCHEMA, now) == (about, (widget,))


@pytest.mark.parametrize("value", [{"about": "sites", "widgets": []}, {"about": "set"}, 7,
                                   {"about": "set", "widgets": [], "owner": "x"}])  # fmt: skip
def test_dash007_a_damaged_page_is_refused(value: Any) -> None:
    """DASH-007: what no schema wrote is refused, not guessed at.

    Args:
        value: A stored value.

    Returns:
        None

    Raises:
        None
    """
    with pytest.raises(ValidationError):
        page_from_json(WIDGET_SCHEMA, value)
