"""Custom pages and the latency answer speak with one voice (E.60 #3, #7, #8, #22; E.61 #11, #13).

A section says who stands for a site, which collectors give data and which devices stand out.
``/latency`` says the same things, so each test here compares the two.

Dependencies:
    pytest; tests.unit.query.page_testkit, test_delays (the pings and the usual figures).

Example:
    $ uv run pytest tests/unit/query/test_page_latency.py
"""

from dataclasses import replace
from typing import Any

import pytest

from tests.unit.query.page_testkit import PageFleet, page_fleet
from tests.unit.query.test_delays import ping, usual
from vakr.adapters.memory.telemetry_state import MemoryCurrentStateQuery
from vakr.domain.collector_choice import CollectorChoice, CollectorMode
from vakr.domain.dashboard_kinds import PerSite, SectionKind, Which
from vakr.domain.dashboard_sections import make_section
from vakr.domain.device_terms import DeviceTerm, TermBy
from vakr.domain.enums import AdminState
from vakr.domain.site_order import DevicePlace
from vakr.query import DeviceListRequest, InterfaceListRequest
from vakr.query.catalog_scope import InterfaceScope
from vakr.query.delay_views import DelayRequest
from vakr.query.interface_sorts import InterfaceSort
from vakr.query.page_basis import PageBasis
from vakr.query.page_sections import section_view
from vakr.query.section_views import SectionView, SelectionView

K = SectionKind
ALL = ("mesa-rtr-01", "mesa-rtr-02", "mesa-core-01", "elm-sw-01", "oak-rtr-01")


def answered(kit: PageFleet, names: tuple[str, ...] = ALL, delay: float = 20) -> None:
    """Record three good polls of some devices, from both collectors.

    Args:
        kit: The fleet.
        names: The devices.
        delay: Their delay in milliseconds.

    Returns:
        None

    Raises:
        None
    """
    for name in names:
        for position in kit.fleet.collectors:
            ping(kit.fleet, kit.devices[name], *[delay] * 5, position=position)


def leads(kit: PageFleet, who: str = "both") -> list[str]:
    """Name the device that stands for each site in a page's graphs.

    Args:
        kit: The fleet.
        who: The section's collector.

    Returns:
        list[str]: One name for each site, sorted.

    Raises:
        None
    """
    view = kit.view(make_section(K.SITE_GRAPHS, "s", collector=who))
    return sorted(s.device.name for s in view.sites)


def latency(kit: PageFleet, **request: Any) -> list[str]:
    """Name the devices of the latency answer.

    Args:
        kit: The fleet.
        **request: Fields of ``DelayRequest``.

    Returns:
        list[str]: The names, in the answer's order.

    Raises:
        None
    """
    return [r.name for r in kit.overview().delays.view(None, DelayRequest(**request)).rows]


def plot(view: SectionView) -> SelectionView:
    """Return the selection of a plot.

    Args:
        view: The section.

    Returns:
        SelectionView: Its devices.

    Raises:
        AssertionError: If the section has none.
    """
    assert view.selection is not None
    return view.selection


def test_e60_22_our_order_says_who_stands_for_a_site() -> None:
    """E.61 #11, E.60 #8 and #22: the key device, then the number, then the name.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    kit = page_fleet()
    answered(kit)
    others = ["elm-sw-01", "oak-rtr-01"]
    assert leads(kit) == ["elm-sw-01", "mesa-core-01", "oak-rtr-01"]  # by name at first
    mesa = kit.sites["Mesa"].id
    with kit.fleet.uow() as uow:
        uow.places.put([DevicePlace(kit.devices["mesa-rtr-02"].id, mesa, 5)])
        uow.commit()
    assert leads(kit) == [others[0], "mesa-rtr-02", others[1]]
    with kit.fleet.uow() as uow:
        uow.places.put([DevicePlace(kit.devices["mesa-rtr-01"].id, mesa, 9, True)])
        uow.commit()
    assert leads(kit) == [others[0], "mesa-rtr-01", others[1]]
    assert sorted(latency(kit, per_site=PerSite.ONE)) == leads(kit)


@pytest.mark.parametrize("answers", [(), ("mesa-rtr-02",)])
def test_e60_8_the_page_and_the_latency_answer_name_the_same_device(
    answers: tuple[str, ...],
) -> None:
    """E.60 #8, E.61 #11: a disabled key device stands for its site in neither.

    Args:
        answers: The devices of Mesa that answer; its first router is down.

    Returns:
        None

    Raises:
        None
    """
    kit = page_fleet(disabled=("mesa-core-01",))
    with kit.fleet.uow() as uow:
        uow.places.put([DevicePlace(kit.devices["mesa-core-01"].id, kit.sites["Mesa"].id, 1, True)])
        uow.commit()
    answered(kit, ("elm-sw-01", "oak-rtr-01", *answers))
    ping(kit.fleet, kit.devices["mesa-rtr-01"], *[None] * 5)
    assert kit.devices["mesa-core-01"].admin_state is AdminState.DISABLED
    assert leads(kit)[1] == (answers[0] if answers else "mesa-rtr-01")
    assert sorted(latency(kit, per_site=PerSite.ONE)) == leads(kit)


def test_e61_12_one_collector_s_view_chooses_for_its_own_section() -> None:
    """E.61 #12, MPOS-008: a section of one collector goes by what that one sees.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    kit = page_fleet()
    answered(kit, ("elm-sw-01", "oak-rtr-01", "mesa-rtr-01"))
    core = kit.devices["mesa-core-01"]
    ping(kit.fleet, core, *[20.0] * 5)
    ping(kit.fleet, core, *[None] * 5, position="west")
    assert leads(kit, "east")[1] == "mesa-core-01"
    assert leads(kit, "west")[1] == "mesa-rtr-01"  # west has no delay of the core
    west = DeviceListRequest(collector=kit.collector("west"))
    assert sorted(latency(kit, per_site=PerSite.ONE, listed=west)) == leads(kit, "west")


def test_e60_3_a_plot_names_what_stands_out_first_by_three_polls() -> None:
    """E.60 #3, E.61 #13: one slow poll makes no device far; three do, and it comes first.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    kit = page_fleet()
    answered(kit)
    for name in ALL:
        usual(kit.fleet, kit.devices[name], 20)
    section = make_section(K.DEVICES, "d", look="usual")
    quiet = plot(kit.view(section))
    assert quiet.latency is not None
    assert (quiet.latency.devices, quiet.latency.stands_out, quiet.drawn) == (5, 0, 5)
    oak = kit.devices["oak-rtr-01"]
    ping(kit.fleet, oak, *[90.0] * 5, ago=5, polls=1)
    assert plot(kit.view(section)).latency == quiet.latency  # one slow poll of three
    ping(kit.fleet, oak, *[90.0] * 5, ago=1, polls=2)
    slow = plot(kit.view(section))
    assert slow.latency is not None
    assert (slow.latency.far, slow.latency.stands_out) == (1, 1)
    assert slow.devices[0].name == "oak-rtr-01"  # its site's name comes last
    assert [d.name for d in slow.devices] == latency(kit)
    squares = plot(kit.view(make_section(K.DEVICES, "d", look="squares")))
    assert squares.latency is None  # it shows states, the worst first


def test_e63_4_a_section_that_draws_states_names_the_state_of_each_device() -> None:
    """E.63 #4: squares and strips have the state that the device list has; no other plot does.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    kit = page_fleet()
    answered(kit)
    ping(kit.fleet, kit.devices["elm-sw-01"], None, None, None, None, None, ago=0)
    listed = {r.name: r.status for r in kit.overview().device_list(DeviceListRequest()).rows}
    for look in ("squares", "strips"):
        shown = plot(kit.view(make_section(K.DEVICES, "d", look=look))).devices
        assert {d.name: d.status for d in shown} == listed
    dots = plot(kit.view(make_section(K.DEVICES, "d", look="dots")))
    assert {d.status for d in dots.devices} == {None}


@pytest.mark.parametrize("look", ["squares", "strips"])
@pytest.mark.parametrize("stored", list(PerSite))
def test_e63_4_a_drawing_of_states_has_every_device_whatever_was_stored(
    look: str, stored: PerSite
) -> None:
    """E.63 #4, UI-014: one device for each site never hides those that are down.

    Args:
        look: The drawing.
        stored: The rule that the page holds.

    Returns:
        None

    Raises:
        None
    """
    kit = page_fleet()
    answered(kit)
    ping(kit.fleet, kit.devices["mesa-rtr-02"], None, None, None, None, None, ago=0)
    view = kit.view(make_section(K.DEVICES, "d", look=look, per_site=stored))
    found = plot(view)
    assert (view.per_site, found.drawn, len(found.devices)) == ("all", 5, 5)
    assert found.devices[0].name == "mesa-rtr-02"
    if look == "squares":
        mesa = next(s for s in found.board if s.name == "Mesa")
        assert (mesa.devices, [t.name for t in mesa.trouble]) == (3, ["mesa-rtr-02"])


def test_e63_31_squares_and_names_are_the_board_of_the_overview_for_the_chosen_devices() -> None:
    """E.63 #31: one summary for each site, equal to the overview's; only the chosen devices.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    kit = page_fleet()
    answered(kit)
    down = kit.devices["elm-sw-01"]
    ping(kit.fleet, down, None, None, None, None, None, ago=0)
    whole = {s.site_id: s for s in kit.overview().boards.view().sites if s.devices}
    for section in (make_section(K.DEVICES, "d", look="squares"), make_section(K.ATTENTION, "a")):
        assert {s.site_id: s for s in plot(kit.view(section)).board} == whole
    listed = kit.view(make_section(K.ATTENTION, "a", look="list", limit=1))
    assert (plot(listed).board, len(listed.device_rows), listed.total) == ((), 1, 1)
    one = (DeviceTerm(TermBy.DEVICE, kit.devices["mesa-rtr-01"].id),)
    (alone,) = plot(kit.view(make_section(K.DEVICES, "d", look="squares", devices=one))).board
    assert (alone.name, alone.devices, alone.trouble) == ("Mesa", 1, ())
    for look in ("strips", "dots", "map"):
        assert plot(kit.view(make_section(K.DEVICES, "d", look=look))).board == ()


def test_e63_31_strips_say_since_when_the_kind_and_the_place_as_the_lists_do() -> None:
    """E.63 #31, UI-015: the row of a strip has what the row of the device list has.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    kit = page_fleet()
    answered(kit)
    ping(kit.fleet, kit.devices["elm-sw-01"], None, None, None, None, None, ago=0)
    listed = {r.name: r for r in kit.overview().device_list(DeviceListRequest()).rows}
    shown = plot(kit.view(make_section(K.DEVICES, "d", look="strips"))).devices
    assert shown[0].name == "elm-sw-01"
    for ref in shown:
        row = listed[ref.name]
        assert (ref.status_since, ref.kind) == (row.status_since, row.kind)
        assert (ref.site_name, ref.region) == (row.site.value, row.region.value)
    dots = plot(kit.view(make_section(K.DEVICES, "d", look="dots"))).devices
    assert {(d.status_since, d.kind, d.site_name, d.region) for d in dots} == {(None,) * 4}


def test_e63_14_a_plot_counts_what_each_collector_sees() -> None:
    """E.63 #14, MPOS-008: a reader who turns a plot to West reads the counts of West.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    kit = page_fleet()
    answered(kit)
    ping(kit.fleet, kit.devices["elm-sw-01"], None, None, None, None, None, ago=0, polls=1)
    for collector in ("both", "west"):
        found = plot(kit.view(make_section(K.DEVICES, "d", look="usual", collector=collector)))
        seen = {c.collector_id: c.counts.no_answer for c in found.latency_each}
        assert seen == {None: 1, kit.collector("east"): 1, kit.collector("west"): 0}
        assert [c.counts.devices for c in found.latency_each] == [5, 5, 5]
    assert plot(kit.view(make_section(K.DEVICES, "d", look="squares"))).latency_each == ()


@pytest.mark.parametrize("who", ["both", "east"])
def test_mpos009_a_collector_that_is_off_misses_no_reading(who: str) -> None:
    """E.86 #1: three devices that West alone reaches are no "have no reading" of East.

    Args:
        who: The section's collector.

    Returns:
        None

    Raises:
        None
    """
    kit = page_fleet()
    answered(kit)
    off = (CollectorChoice(kit.collector("east"), CollectorMode.OFF, kit.fleet.clock.now_utc()),)
    with kit.fleet.uow() as uow:
        for name in ("mesa-rtr-01", "mesa-rtr-02", "oak-rtr-01"):
            uow.devices.update(replace(kit.devices[name], collector_choices=off),
                               writer=kit.devices[name].managed_by)  # fmt: skip
        uow.commit()
    found = plot(kit.view(make_section(K.DEVICES, "d", look="usual", collector=who)))
    each = {c.collector_id: (c.counts.devices, c.counts.no_reading) for c in found.latency_each}
    assert each == {None: (5, 0), kit.collector("east"): (2, 0), kit.collector("west"): (5, 0)}
    assert found.latency is not None
    assert (found.latency.devices, found.latency.no_reading) == (5 if who == "both" else 2, 0)


def test_e63_9_a_selection_gives_each_term_in_words() -> None:
    """E.63 #9: the editor names what a person chose, in the order of the section.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    kit = page_fleet()
    terms = (DeviceTerm(TermBy.PATTERN, "*-rtr-*"),
             DeviceTerm(TermBy.DEVICE, kit.devices["mesa-rtr-02"].id, without=True))  # fmt: skip
    found = plot(kit.view(make_section(K.DEVICES, "d", look="radar", devices=terms)))
    assert found.terms == ("names like *-rtr-*", "device mesa-rtr-02")
    assert plot(kit.view(make_section(K.COUNTS, "c", devices=terms))).terms == found.terms


def test_e60_8_the_best_and_the_worst_two_of_each_site() -> None:
    """E.60 #8, E.61 #11: the page works them out, as the latency answer does.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    kit = page_fleet()
    mesa = kit.sites["Mesa"].id
    for n in range(4):
        kit.devices[f"mesa-sw-{n}"] = kit.fleet.device(f"mesa-sw-{n}", site_id=mesa)
        ping(kit.fleet, kit.devices[f"mesa-sw-{n}"], *[40.0 + n] * 5)
    answered(kit)
    view = plot(kit.view(make_section(K.DEVICES, "d", look="map", per_site=PerSite.TWO)))
    assert sorted(d.name for d in view.devices) == sorted(latency(kit, per_site=PerSite.TWO))
    assert (view.total, view.drawn, view.more) == (9, 6, 0)


def test_e60_18_a_page_reads_the_newest_results_once(monkeypatch: pytest.MonkeyPatch) -> None:
    """E.60 #18, E.61 #13: one read for each collector serves states, sites and plots.

    Args:
        monkeypatch: Counts the reads.

    Returns:
        None

    Raises:
        None
    """
    kit = page_fleet()
    answered(kit)
    lists: list[object] = []
    looks: list[object] = []
    every, alone = MemoryCurrentStateQuery.all_device_states, MemoryCurrentStateQuery.device_state
    monkeypatch.setattr(MemoryCurrentStateQuery, "all_device_states",
                        lambda q, c, **kw: lists.append(c) or every(q, c, **kw))  # fmt: skip
    monkeypatch.setattr(MemoryCurrentStateQuery, "device_state",
                        lambda q, i, c, **kw: looks.append(i) or alone(q, i, c, **kw))  # fmt: skip
    basis = PageBasis(kit.overview(), None, kit.collector("east"))
    for section in (make_section(K.COUNTS, "c"), make_section(K.ATTENTION, "a"),
                    make_section(K.SITE_GRAPHS, "s", look="ping_wan"),
                    make_section(K.DEVICES, "r"), make_section(K.DEVICES, "m", look="map"),
                    make_section(K.PING_GRAPH, "p")):  # fmt: skip
        section_view(basis, section)
    assert (len(lists), looks) == (2, [])


def test_e59_8_wan_circuits_stand_as_on_their_own_page() -> None:
    """E.59 #8: down first, then the fullest, so a section with few rows shows what matters.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    kit = page_fleet()
    answered(kit)
    kit.fleet.sample(kit.ports["mesa-rtr-01 Gi0/0/0"], in_bps=45_000_000.0, out_bps=0.0)
    kit.fleet.sample(kit.ports["mesa-core-01 Gi1/0/1"], in_bps=1_000_000.0, out_bps=0.0)
    page = kit.overview().catalog.interface_list(InterfaceListRequest(
        scope=InterfaceScope(wan_only=True), sort=InterfaceSort.ATTENTION_UTILIZATION,
        collector_id=kit.collector("east")))  # fmt: skip
    view = kit.view(make_section(K.WAN_CIRCUITS, "w"))
    assert [r.ref.interface_id for r in view.interfaces] == [r.ref.interface_id for r in page.rows]
    found = [(r.ref.device, r.current.in_util.text) for r in view.interfaces]
    assert found == [("mesa-rtr-01", "90.0%"), ("mesa-core-01", "0.1%")]


def test_e57_the_sections_that_show_errors_have_the_drops() -> None:
    """E.57 #13: the rows of tables and of graphs of errors carry the dropped packets.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    kit = page_fleet()
    answered(kit)
    port = kit.ports["mesa-rtr-01 Gi0/0/0"]
    drops = {"in_discards": 3, "in_discard_delta": 3, "out_discards": 4, "out_discard_delta": 4}
    kit.fleet.sample(port, **drops)
    terms = (DeviceTerm(TermBy.DEVICE, port.device_id),)
    for kind, look in ((K.INTERFACE_GRAPHS, "errors"), (K.INTERFACE_TABLE, "standard")):
        view = kit.view(make_section(kind, "x", look=look, devices=terms, which=Which.WAN))
        (row,) = view.interfaces
        assert row.current.discards.value == 7
