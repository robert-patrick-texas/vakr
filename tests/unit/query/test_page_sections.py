"""The sections of custom pages, worked out: devices, interfaces, sites, collectors (E.61).

Dependencies:
    pytest; tests.unit.query.page_testkit, hardware_testkit; vakr.query.

Example:
    $ uv run pytest tests/unit/query/test_page_sections.py
"""

from datetime import timedelta
from typing import Any

import pytest

from tests.contract.contract_dashboards import dashboard
from tests.unit.inventory.source_bundles import CATALOG
from tests.unit.query.hardware_testkit import store_hardware
from tests.unit.query.page_testkit import OPERATOR, PageFleet, lost, page_fleet
from vakr.adapters.memory.telemetry_state import MemoryCurrentStateQuery
from vakr.domain.dashboard_frame import PageAbout
from vakr.domain.dashboard_kinds import PerSite, SectionKind, Which
from vakr.domain.dashboard_sections import make_section
from vakr.domain.dashboard_widgets import DeviceCriteria, DeviceSelection
from vakr.domain.device_terms import UNKNOWN_KIND, DeviceTerm, TermBy
from vakr.domain.enums import CollectorState, IcmpState, SnmpState
from vakr.domain.errors import StorageError
from vakr.domain.hardware import DeclaredHardware
from vakr.domain.ids import InterfaceId
from vakr.domain.source import FromSource
from vakr.inventory.source.bundle import read_bundle
from vakr.query import overview
from vakr.query.dashboards import DashboardQueries
from vakr.query.overview import OverviewQueries
from vakr.query.page_basis import PageBasis
from vakr.query.page_devices import Selector
from vakr.query.page_refs import beside
from vakr.query.page_sections import section_view
from vakr.query.settings import QuerySettings
from vakr.query.term_words import EVERY_DEVICE

K, T = SectionKind, TermBy
LIVE = ["elm-sw-01", "mesa-core-01", "mesa-rtr-01", "mesa-rtr-02", "oak-rtr-01"]


@pytest.mark.parametrize(
    ("terms", "expected"),
    [
        (lambda _: (), LIVE),
        (lambda k: (DeviceTerm(T.DEVICE, k.devices["oak-rtr-01"].id),), ["oak-rtr-01"]),
        (lambda k: (DeviceTerm(T.SITE, k.sites["Mesa"].id),), LIVE[1:4]),
        (lambda k: (DeviceTerm(T.REGION, k.outer.id),), LIVE[:4]),  # with the region inside it
        (lambda k: (DeviceTerm(T.TAG, k.tag.id), DeviceTerm(T.GROUP, k.group.id)),
         ["mesa-core-01", "oak-rtr-01"]),
        (lambda _: (DeviceTerm(T.OPERATOR, OPERATOR),), ["mesa-rtr-01"]),
        (lambda _: (DeviceTerm(T.PATTERN, "*-rtr-*"),),
         ["mesa-rtr-01", "mesa-rtr-02", "oak-rtr-01"]),  # never the retired old-rtr-01
        (lambda k: (DeviceTerm(T.PATTERN, "*-rtr-*"),
                    DeviceTerm(T.SITE, k.sites["Oak"].id, without=True)),
         ["mesa-rtr-01", "mesa-rtr-02"]),
        (lambda _: (DeviceTerm(T.PATTERN, "mesa-*", without=True),), ["elm-sw-01", "oak-rtr-01"]),
        (lambda _: (DeviceTerm(T.PATTERN, "nobody"),), []),
    ],
)  # fmt: skip
def test_e61_7_terms_add_and_take_out_devices(terms: Any, expected: list[str]) -> None:
    """E.61 #7, DASH-006, META-014: a "with" term adds devices, and a "without" term wins.

    Args:
        terms: Builds the terms from the fleet.
        expected: The devices, by name.

    Returns:
        None

    Raises:
        None
    """
    kit = page_fleet()
    view = kit.view(make_section(K.DEVICES, "d", devices=terms(kit)))
    assert view.selection is not None
    assert sorted(d.name for d in view.selection.devices) == expected
    assert (view.selection.total, view.selection.more) == (len(expected), 0)


def test_e61_7_a_selection_is_named_in_words_and_worked_out_at_each_read() -> None:
    """E.61 #7: the heading names records by their name of today; a new device joins on its own.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    kit = page_fleet()
    terms = (DeviceTerm(T.REGION, kit.inner.id), DeviceTerm(T.PATTERN, "*-rtr-*"),
             DeviceTerm(T.KIND, "printer", without=True),
             DeviceTerm(T.SITE, kit.sites["Oak"].id, without=True),
             DeviceTerm(T.TAG, OPERATOR, without=True))  # fmt: skip
    section = make_section(K.COUNTS, "c", devices=terms)
    first = kit.view(section)
    assert first.selection is not None
    assert first.selection.text == (
        "region Americas > West, names like *-rtr-*, without kind printer, without site Oak, "
        "without unknown tag"
    )
    assert first.summary is not None
    assert (first.selection.total, first.summary.total) == (4, 4)
    kit.fleet.device("birch-rtr-01", site_id=kit.sites["Elm"].id)
    again = kit.view(section)
    assert again.selection is not None
    assert again.selection.total == 5
    every = kit.view(make_section(K.COUNTS, "c")).selection
    assert every is not None
    assert every.text == EVERY_DEVICE


def test_e61_10_a_kind_is_the_type_of_the_recognized_model() -> None:
    """E.61 #10, E.47: a device whose model is not known is named so, by no guess.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    kit = page_fleet()
    catalog = read_bundle(CATALOG.read_bytes()).catalog
    assert catalog is not None
    with kit.fleet.uow() as uow:
        uow.model_catalog.replace(catalog)
        uow.commit()
    store_hardware(kit.fleet.uow, kit.devices["oak-rtr-01"].id, "router")
    kinds = kit.overview().standing().kinds
    kind = kinds[kit.devices["oak-rtr-01"].id].casefold()
    assert set(kinds) == {kit.devices["oak-rtr-01"].id}
    found = kit.view(make_section(K.DEVICES, "d", devices=(DeviceTerm(T.KIND, kind),)))
    assert found.selection is not None
    assert [d.name for d in found.selection.devices] == ["oak-rtr-01"]
    rest = kit.view(make_section(K.DEVICES, "d", devices=(DeviceTerm(T.KIND, UNKNOWN_KIND),)))
    assert rest.selection is not None
    assert rest.selection.total == 4  # mesa-rtr-01 too, whatever its name says


@pytest.mark.parametrize(
    ("which", "expected"),
    [
        (Which.WAN, ["Gi0/0/0"]),
        (Which.WAN_STICKY, ["Gi0/0/1", "Gi0/0/0"]),
        (Which.WATCHED, ["Gi0/0/2", "Gi0/0/1", "Gi0/0/0"]),
        (Which.ALL, ["Gi0/0/2", "Gi0/0/1", "Gi0/0/0", "Gi0/0/3"]),
    ],
)
def test_e61_9_a_rule_chooses_the_interfaces_of_the_page_s_device(
    which: Which, expected: list[str]
) -> None:
    """E.61 #9, E.45 #18: in the one order (E.49 #9), without Ignored and retired ones.

    Args:
        which: The rule.
        expected: The interfaces, in order.

    Returns:
        None

    Raises:
        None
    """
    kit = page_fleet()
    section = make_section(K.INTERFACE_TABLE, "t", which=which)
    view = kit.view(section, "mesa-rtr-01", PageAbout.DEVICE)
    assert kit.names(view) == [f"mesa-rtr-01 {name}" for name in expected]
    assert (view.total, view.more, view.selection) == (len(expected), 0, None)
    assert kit.view(section, None, PageAbout.DEVICE).total == 0  # open for no device yet


def test_e61_9_chosen_interfaces_keep_their_order_and_say_what_is_left_out() -> None:
    """E.61 #9: retired, gone, and other devices' interfaces are counted in a note.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    kit = page_fleet()
    names = ("elm-sw-01 Gi1/0/1", "mesa-rtr-01 Gi0/0/5", "mesa-rtr-01 Gi0/0/3",
             "mesa-rtr-01 Gi0/0/0")  # fmt: skip
    ports = (*(kit.ports[n].id for n in names), *lost())
    section = make_section(K.INTERFACE_GRAPHS, "g", which=Which.CHOSEN, interfaces=ports, limit=2)
    anywhere = kit.view(section)
    assert kit.names(anywhere) == [names[0], names[2]]
    assert (anywhere.total, anywhere.more, anywhere.selection) == (3, 1, None)
    left = "of the 5 chosen interfaces not shown"
    assert anywhere.notes == (f"2 {left}: retired, or no longer in vakr",)
    here = kit.view(section, "mesa-rtr-01", PageAbout.DEVICE)
    assert kit.names(here) == [names[2], names[3]]
    nobody = kit.view(section, None, PageAbout.DEVICE)  # open for no device yet
    assert (nobody.interfaces, nobody.total, nobody.notes) == ((), 0, ())
    assert here.notes == (f"1 {left}: on other devices",
                          f"2 {left}: retired, or no longer in vakr")  # fmt: skip


def test_e61_9_a_term_by_site_finds_a_circuit_that_is_at_another_site_than_its_device() -> None:
    """E.61 #9, META-007: Oak's WAN circuits are those that Oak's own page lists.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    kit = page_fleet()
    at = {name: (DeviceTerm(T.SITE, kit.sites[name].id),) for name in ("Mesa", "Oak")}
    oak = kit.view(make_section(K.WAN_CIRCUITS, "w", devices=at["Oak"]))
    assert kit.names(oak) == ["mesa-core-01 Gi1/0/1"]
    mesa = kit.view(make_section(K.WAN_CIRCUITS, "w", devices=at["Mesa"]))
    assert kit.names(mesa) == ["mesa-rtr-01 Gi0/0/0"]
    high = kit.view(make_section(K.HIGH_PRIORITY, "h", devices=at["Mesa"]))
    assert kit.names(high) == ["mesa-rtr-01 Gi0/0/2"]


def test_e61_11_each_site_has_one_device_and_its_circuits_worst_site_first() -> None:
    """E.61 #11: a site in trouble comes first; its circuits come with it, on any device.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    kit = page_fleet()
    for name in LIVE:
        down = name == "oak-rtr-01"
        kit.fleet.poll(kit.devices[name],
                       icmp=IcmpState.UNREACHABLE if down else IcmpState.REACHABLE,
                       snmp=SnmpState.TIMEOUT if down else SnmpState.RESPONDING)  # fmt: skip
    terms = (DeviceTerm(T.PATTERN, "*-sw-*", without=True),)
    view = kit.view(make_section(K.SITE_GRAPHS, "s", look="ping_wan", devices=terms))
    shown = [(s.site, s.device.name, [r.ref.name for r in s.circuits], s.circuits_total)
             for s in view.sites]  # fmt: skip
    assert shown == [("Oak", "oak-rtr-01", ["Gi1/0/1"], 1),
                     ("Mesa (Americas > West)", "mesa-core-01", ["Gi0/0/0"], 1)]  # fmt: skip
    ping = kit.view(make_section(K.SITE_GRAPHS, "s", limit=1))
    assert ([s.site for s in ping.sites], ping.total, ping.more) == (["Oak"], 3, 2)
    assert (ping.sites[0].circuits, ping.sites[0].circuits_total) == ((), 0)
    one = kit.view(make_section(K.DEVICES, "d", per_site=PerSite.ONE)).selection
    assert one is not None
    assert sorted(d.name for d in one.devices) == ["elm-sw-01", "mesa-core-01", "oak-rtr-01"]
    trouble = kit.view(make_section(K.ATTENTION, "a", limit=1))
    assert ([r.name for r in trouble.device_rows], trouble.total) == (["oak-rtr-01"], 1)


def test_mpos008_two_collectors_are_drawn_apart_and_a_silent_one_is_named() -> None:
    """MPOS-008, E.61 #12, E.60 #7: both, one by name, and one that gives no data.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    kit = page_fleet()
    east, west = kit.collector("east"), kit.collector("west")
    for position in ("east", "west"):
        kit.fleet.poll(kit.devices["oak-rtr-01"], position=position)
    graph = {who: make_section(K.PING_GRAPH, "p", collector=who)
             for who in ("both", "West", "south")}  # fmt: skip
    assert kit.view(graph["both"]).collectors == (east, west)
    assert kit.view(graph["West"]).collectors == (west,)
    gone = kit.view(graph["south"])
    assert (gone.collectors, gone.notes) == ((east, west), ("Collector south gives no data",))
    traffic = make_section(K.INTERFACE_GRAPHS, "g")  # both count the same traffic: one is shown
    assert kit.view(traffic).collectors == (east,)
    assert kit.view(traffic, position="west").collectors == (west,)
    group = make_section(K.GROUP_DELAY, "g")  # a line for each device, seen by one of them
    assert kit.view(group, position="west").collectors == (west,)
    kit.fleet.health(position="west", ago=1, state=CollectorState.UNAVAILABLE)
    silent = kit.view(graph["West"])
    assert (silent.collectors, silent.notes) == ((east,), ("Collector West gives no data",))
    assert kit.view(graph["both"]).collectors == (east,)
    basis = PageBasis(kit.overview(), None, east)
    assert [(c.position, c.gives_data, c.reason) for c in basis.standing.collectors] == [
        ("east", True, None), ("west", False, "collector unavailable")]  # fmt: skip


def test_e61_12_one_collector_alone_ignores_the_choice() -> None:
    """E.61 #12: a page that names a second collector still works with one, without a note.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    kit = page_fleet(("east",))
    view = kit.view(make_section(K.PING_GRAPH, "p", collector="west"))
    assert (view.collectors, view.notes) == ((kit.collector("east"),), ())
    kit.fleet.clock.advance(timedelta(hours=1))
    stale = kit.view(make_section(K.PING_GRAPH, "p"))  # silent, and still the only one to ask
    assert stale.collectors == (kit.collector("east"),)


def test_e61_14_the_devices_before_and_after_go_by_name() -> None:
    """E.61 #14: retired devices are passed over, and the ends have no neighbor.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    kit = page_fleet()
    index = kit.overview().catalog.inventory()

    def around(name: str | None) -> list[str | None]:
        """Name the devices around one.

        Args:
            name: The device; ``None`` for no device yet.

        Returns:
            list[str | None]: The one before it and the one after it.

        Raises:
            None
        """
        found = beside(index, kit.devices[name] if name else None)
        return [d.name if d else None for d in found]

    assert around("mesa-rtr-01") == ["mesa-core-01", "mesa-rtr-02"]
    assert around("elm-sw-01") == [None, "mesa-core-01"]
    assert around("oak-rtr-01") == ["mesa-rtr-02", None]
    assert around(None) == [None, "elm-sw-01"]
    assert around("old-rtr-01") == ["oak-rtr-01", None]  # a retired one can still be opened


def test_dash010_one_answer_reads_each_port_once(monkeypatch: pytest.MonkeyPatch) -> None:
    """DASH-010, E.61 #13, #25: ten tables of the same ports cost one read of all of them.

    Args:
        monkeypatch: Counts the reads.

    Returns:
        None

    Raises:
        None
    """
    kit = page_fleet()
    reads: list[InterfaceId] = []
    real = MemoryCurrentStateQuery.interface_states_of

    def counted(self: MemoryCurrentStateQuery, ports: Any, *args: Any, **kwargs: Any) -> Any:
        """Note the ports, then read.

        Args:
            self: The query.
            ports: The ports, by device.
            *args: The collector.
            **kwargs: The time and the bound.

        Returns:
            Any: What it returns.

        Raises:
            None
        """
        reads.extend(i for ids in ports.values() for i in ids)
        return real(self, ports, *args, **kwargs)

    monkeypatch.setattr(MemoryCurrentStateQuery, "interface_states_of", counted)
    basis = PageBasis(kit.overview(), None, kit.collector("east"))
    for _ in range(10):
        section_view(basis, make_section(K.INTERFACE_TABLE, "t", which=Which.ALL))
    first = len(reads)
    assert first == len(set(reads)) == 6  # the ports that are neither retired nor Ignored
    PageBasis(kit.overview(), None, kit.collector("east")).catalog.interface_list()
    assert len(reads) == 2 * first  # the next answer reads again: a page is never stale


def test_e61_7_a_selector_never_reads_the_kinds_without_a_term_by_kind() -> None:
    """E.61 #10: the read of every device's hardware is made only for a term that needs it.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    kit = page_fleet()
    index = kit.overview().catalog.inventory()

    def refuse() -> dict[Any, str]:
        """Fail the test.

        Args:
            None

        Returns:
            dict[Any, str]: Never.

        Raises:
            AssertionError: Always.
        """
        raise AssertionError("the kinds were read")

    selector = Selector(index, (DeviceTerm(T.PATTERN, "mesa-*"),), refuse)
    assert selector.covers(kit.devices["mesa-rtr-01"], None)
    with pytest.raises(AssertionError, match="the kinds were read"):
        Selector(index, (DeviceTerm(T.KIND, "router"),), refuse)


def test_c2_the_kinds_are_read_once_for_a_whole_answer(monkeypatch: pytest.MonkeyPatch) -> None:
    """DASH-010, E.61 #10: many terms by kind, in many sections, cost one read of the hardware.

    Args:
        monkeypatch: Counts the reads.

    Returns:
        None

    Raises:
        None
    """
    kit = page_fleet()
    reads: list[int] = []
    real = overview.types_seen

    def counted(*args: Any) -> Any:
        """Note the read, then make it.

        Args:
            *args: As for ``types_seen``.

        Returns:
            Any: What it returns.

        Raises:
            None
        """
        reads.append(1)
        return real(*args)

    monkeypatch.setattr(overview, "types_seen", counted)
    kinds = tuple(DeviceTerm(T.KIND, f"kind {n}") for n in range(5))
    basis = PageBasis(kit.overview(), None, kit.collector("east"))
    for _ in range(3):
        section_view(basis, make_section(K.COUNTS, "c", devices=kinds))
    assert len(reads) == 1


def test_e60_17_a_kind_comes_from_hirdir_where_vakr_recognizes_none() -> None:
    """E.61 #10, E.60 #17: the site's counts and a selection name one kind for a device.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    kit = page_fleet()
    said = FromSource(hardware=DeclaredHardware(type="Firewall"))
    kit.fleet.device("elm-fw-01", site_id=kit.sites["Elm"].id, from_source=said)
    view = kit.view(make_section(K.DEVICES, "d", devices=(DeviceTerm(T.KIND, "firewall"),)))
    assert view.selection is not None
    assert [d.name for d in view.selection.devices] == ["elm-fw-01"]
    rest = kit.view(make_section(K.COUNTS, "c", devices=(DeviceTerm(T.KIND, UNKNOWN_KIND),)))
    assert rest.selection is not None
    assert (rest.selection.text, rest.selection.total) == ("Kind not known", 5)


def in_trouble(answers: tuple[str, ...]) -> PageFleet:
    """Build the fleet with Mesa in trouble: its core disabled, its first router down.

    Args:
        answers: The devices that answer their pings.

    Returns:
        PageFleet: The fleet.

    Raises:
        None
    """
    kit = page_fleet(disabled=("mesa-core-01",))
    kit.fleet.poll(kit.devices["mesa-rtr-01"], icmp=IcmpState.UNREACHABLE, snmp=SnmpState.TIMEOUT)
    for name in answers:
        kit.fleet.poll(kit.devices[name])
    return kit


def test_c3_a_site_in_trouble_comes_first_and_shows_a_device_with_a_reading() -> None:
    """E.61 #11: neither a disabled device nor one that answers hides the one that is down.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    quiet = ("elm-sw-01", "oak-rtr-01")
    graph = make_section(K.SITE_GRAPHS, "s", limit=1)
    down = in_trouble(quiet).view(graph)
    (mesa,) = down.sites  # with one place it is the site in trouble that has it
    assert (mesa.site, mesa.device.name) == ("Mesa (Americas > West)", "mesa-rtr-01")
    assert (mesa.devices, mesa.trouble) == (3, 2)  # one is down, and one was never observed
    assert mesa.worst.device.name == "mesa-rtr-01"
    kit = in_trouble((*quiet, "mesa-rtr-02"))
    (mesa,) = kit.view(graph).sites
    assert mesa.device.name == "mesa-rtr-02"  # the first with a delay draws the graph,
    assert mesa.worst.device.name == "mesa-rtr-01"  # and the one that is down is named beside it
    assert mesa.worst.status.label == "Down"
    one = kit.view(make_section(K.DEVICES, "d", look="map", per_site=PerSite.ONE)).selection
    assert one is not None
    assert one.devices[0].name == "mesa-rtr-02"
    assert (one.total, one.drawn, one.more) == (5, 3, 0)  # devices covered, and drawn (C-11)


@pytest.mark.parametrize(
    "kind", [K.COUNTS, K.ATTENTION, K.DEVICES, K.SITE_GRAPHS, K.WAN_CIRCUITS, K.INTERFACE_TABLE]
)
def test_c5_a_page_says_that_the_telemetry_cannot_be_read(kind: SectionKind) -> None:
    """UI-014, invariant 2: no kind of section answers ``ok`` over a store that fails.

    Args:
        kind: The kind of the page's only section.

    Returns:
        None

    Raises:
        None
    """
    kit = page_fleet()

    def broken() -> Any:
        """Fail as a store that can't be opened does.

        Args:
            None

        Returns:
            Any: Never.

        Raises:
            StorageError: Always.
        """
        raise StorageError("disk I/O error", retryable=True)

    fleet = kit.fleet
    services = OverviewQueries(fleet.uow, broken, QuerySettings(timezone="UTC"), fleet.clock)
    pages = DashboardQueries(fleet.uow, services, fleet.clock)
    view = pages.resolve(dashboard(widgets=(make_section(kind, "x"),)))
    assert view.telemetry.value == "unavailable"
    note = pages.resolve(dashboard(widgets=(make_section(K.NOTE, "x", text="Read me"),)))
    assert note.telemetry.value == "ok"  # it shows no measurement


def test_c6_the_devices_are_judged_once_for_a_whole_answer(monkeypatch: pytest.MonkeyPatch
                                                           ) -> None:  # fmt: skip
    """E.61 #13, DASH-010: lists of devices of before and new sections share one judgement.

    Args:
        monkeypatch: Counts the judgements.

    Returns:
        None

    Raises:
        None
    """
    kit = page_fleet()
    services = kit.overview()
    judged: list[int] = []
    real = OverviewQueries._judge

    def counted(self: OverviewQueries, *args: Any, **given: Any) -> Any:
        """Note the judgement, then make it.

        Args:
            self: The services.
            *args: As for ``_judge``.
            **given: As for ``_judge``.

        Returns:
            Any: What it returns.

        Raises:
            None
        """
        judged.append(1)
        return real(self, *args, **given)

    monkeypatch.setattr(OverviewQueries, "_judge", counted)
    lists = tuple(DeviceSelection("d", DeviceCriteria(site_id=s.id)) for s in kit.sites.values())
    page = dashboard(widgets=(*lists, make_section(K.COUNTS, "c")))
    view = DashboardQueries(kit.fleet.uow, services, kit.fleet.clock).resolve(page)
    assert [getattr(w, "total", None) for w in view.widgets] == [3, 1, 1, 5]
    assert len(judged) == 1


def test_c7_an_ignored_circuit_is_left_out_of_a_band_in_words() -> None:
    """E.61 #9, E.45 #18: a sum of four circuits that lacks one says so.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    kit = page_fleet()
    ports = tuple(
        kit.ports[f"mesa-rtr-01 Gi0/0/{n}"].id for n in (0, 1, 2, 4)
    )  # the last is Ignored
    note = "1 of the 4 chosen interfaces not shown: Ignored, so vakr does not poll them"
    chosen = make_section(K.INTERFACE_GRAPHS, "g", which=Which.CHOSEN, interfaces=ports)
    for section in (make_section(K.BANDS, "b", interfaces=ports),
                    make_section(K.COMBINED, "c", interfaces=ports), chosen):  # fmt: skip
        view = kit.view(section)
        assert (len(view.interfaces), view.total, view.notes) == (3, 3, (note,))


def test_c8_the_pages_of_a_section_reach_every_interface_once() -> None:
    """E.61 #13 and #19: the graphs beyond the limit, and the Ignored interfaces by name.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    kit = page_fleet()
    basis = PageBasis(kit.overview(), kit.devices["mesa-rtr-01"], kit.collector("east"),
                      PageAbout.DEVICE)  # fmt: skip
    graphs = make_section(K.INTERFACE_GRAPHS, "g", which=Which.ALL, limit=3)
    first, second, past = (section_view(basis, graphs, offset)[0] for offset in (0, 3, 9))
    assert [r.ref.name for v in (first, second) for r in v.interfaces] == [
        "Gi0/0/2", "Gi0/0/1", "Gi0/0/0", "Gi0/0/3"]  # fmt: skip
    assert [(v.offset, v.more, v.total) for v in (first, second, past)] == [
        (0, 1, 4), (3, 0, 4), (9, 0, 4)]  # fmt: skip
    ignored = make_section(K.INTERFACE_TABLE, "i", which=Which.IGNORED)
    (row,) = section_view(basis, ignored)[0].interfaces
    assert (row.ref.name, row.current.in_rate.value) == ("Gi0/0/4", None)


def test_ui004_a_sum_takes_interfaces_of_any_device_in_the_order_chosen() -> None:
    """UI-004, E.61 #9: also on a page for any device, a sum is of the interfaces chosen for it.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    kit = page_fleet()
    names = ["elm-sw-01 Gi1/0/1", "mesa-rtr-01 Gi0/0/0"]
    section = make_section(K.COMBINED, "c", interfaces=tuple(kit.ports[n].id for n in names))
    for view in (kit.view(section), kit.view(section, "oak-rtr-01", PageAbout.DEVICE)):
        assert (kit.names(view), view.total, view.notes) == (names, 2, ())


def test_ui004_a_group_names_eight_devices_in_our_order_and_the_next_ones_after_them() -> None:
    """UI-004, DASH-006, E.60 #22: a device that goes down does not change the place of a line.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    kit = page_fleet()
    more = [kit.fleet.device(f"mesa-rtr-{n:02}", site_id=kit.sites["Mesa"].id)
            for n in range(3, 9)]  # fmt: skip
    ours = ["elm-sw-01", "mesa-core-01", *(f"mesa-rtr-{n:02}" for n in range(1, 9)), "oak-rtr-01"]
    kit.fleet.poll(more[-1], icmp=IcmpState.UNREACHABLE)
    basis = PageBasis(kit.overview(), None, kit.collector("east"))
    section = make_section(K.GROUP_DELAY, "g")
    parts = [section_view(basis, section, offset)[0].selection for offset in (0, 8)]
    named = [[d.name for d in p.devices] for p in parts if p is not None]
    assert named == [ours[:8], ours[8:]]
    assert [(p.total, p.drawn, p.more) for p in parts if p is not None] == [
        (11, 11, 3),
        (11, 11, 0),
    ]


def test_c8_the_head_carries_the_state_of_the_page_s_device() -> None:
    """E.61 #19: its row says the state and since when; a retired device says why it has none.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    kit = in_trouble(())
    head = make_section(K.HEAD, "Device")
    (row,) = kit.view(head, "mesa-rtr-01", PageAbout.DEVICE).device_rows
    assert (row.name, row.status.label) == ("mesa-rtr-01", "Down")
    gone = kit.view(head, "old-rtr-01", PageAbout.DEVICE)
    assert (gone.device_rows, gone.notes) == (
        (), ("This device is retired, so vakr does not poll it",))  # fmt: skip


def test_c10_an_empty_section_says_why() -> None:
    """E.61 #7, UI-014: retired, gone, matching nothing now, and no such interface.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    kit = page_fleet()
    old = DeviceTerm(T.DEVICE, kit.devices["old-rtr-01"].id)
    gone = DeviceTerm(T.TAG, OPERATOR)
    live = DeviceTerm(T.DEVICE, kit.devices["elm-sw-01"].id)

    def notes(*terms: DeviceTerm, kind: SectionKind = K.COUNTS) -> tuple[str, ...]:
        """Return what a section of these devices says.

        Args:
            *terms: Its devices.
            kind: Its kind.

        Returns:
            tuple[str, ...]: The notes.

        Raises:
            None
        """
        return kit.view(make_section(kind, "x", devices=terms)).notes

    assert notes(old) == ("Retired, so not shown: old-rtr-01",)
    assert notes(old, live) == ("Retired, so not shown: old-rtr-01",)  # one of two is said too
    assert notes(gone, live) == ("No longer in vakr: 1 of the 2 things chosen",)
    assert notes(DeviceTerm(T.PATTERN, "nobody")) == ("No device matches this selection now",)
    assert notes(live) == ()
    assert notes(live, kind=K.INTERFACE_TABLE) == ("No WAN circuit in this selection",)
    table = make_section(K.INTERFACE_TABLE, "t", which=Which.WATCHED)
    assert kit.view(table, "elm-sw-01", PageAbout.DEVICE).notes == (
        "No High priority, Primary, WAN or sticky interface on this device",)  # fmt: skip
