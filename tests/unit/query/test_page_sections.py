"""The sections of custom pages, worked out: devices, interfaces, sites, collectors (E.61).

Dependencies:
    pytest; tests.unit.query.page_testkit, hardware_testkit; vakr.query.

Example:
    $ uv run pytest tests/unit/query/test_page_sections.py
"""

from datetime import timedelta
from typing import Any

import pytest

from tests.unit.inventory.source_bundles import CATALOG
from tests.unit.query.hardware_testkit import store_hardware
from tests.unit.query.page_testkit import OPERATOR, lost, page_fleet
from vakr.domain.dashboard_frame import PageAbout
from vakr.domain.dashboard_kinds import PerSite, SectionKind, Which
from vakr.domain.dashboard_sections import make_section
from vakr.domain.device_terms import DeviceTerm, TermBy
from vakr.domain.enums import CollectorState, IcmpState, SnmpState
from vakr.inventory.source.bundle import read_bundle
from vakr.query import catalog_order
from vakr.query.page_basis import PageBasis
from vakr.query.page_devices import EVERY_DEVICE, Selector
from vakr.query.page_sections import section_view
from vakr.query.section_sites import beside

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
    """E.61 #10, E.47: a device whose model is not known has the kind unknown, by no guess.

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
    kinds = kit.overview().standing().kinds()
    kind = kinds[kit.devices["oak-rtr-01"].id].casefold()
    assert set(kinds) == {kit.devices["oak-rtr-01"].id}
    found = kit.view(make_section(K.DEVICES, "d", devices=(DeviceTerm(T.KIND, kind),)))
    assert found.selection is not None
    assert [d.name for d in found.selection.devices] == ["oak-rtr-01"]
    rest = kit.view(make_section(K.DEVICES, "d", devices=(DeviceTerm(T.KIND, "unknown"),)))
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
    assert (anywhere.total, anywhere.more) == (3, 1)
    assert anywhere.notes == ("2 chosen that are retired or no longer exist, not shown",)
    here = kit.view(section, "mesa-rtr-01", PageAbout.DEVICE)
    assert kit.names(here) == [names[2], names[3]]
    nobody = kit.view(section, None, PageAbout.DEVICE)  # open for no device yet
    assert (nobody.interfaces, nobody.total, nobody.notes) == ((), 0, ())
    assert here.notes == ("2 chosen on other devices, not shown",
                          "1 chosen that are retired or no longer exist, not shown")  # fmt: skip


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
    """MPOS-008, E.61 #12 and #15: both, one by name, and one that gives no data.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    kit = page_fleet()
    east, west = kit.collector("east"), kit.collector("west")
    graph = {who: make_section(K.PING_GRAPH, "p", collector=who)
             for who in ("both", "West", "south")}  # fmt: skip
    assert kit.view(graph["both"]).collectors == (east, west)
    assert kit.view(graph["West"]).collectors == (west,)
    gone = kit.view(graph["south"])
    assert (gone.collectors, gone.notes) == ((east, west), ("Collector south gives no data",))
    traffic = make_section(K.INTERFACE_GRAPHS, "g")  # both count the same traffic: one is shown
    assert kit.view(traffic).collectors == (east,)
    assert kit.view(traffic, position="west").collectors == (west,)
    kit.fleet.health(position="west", ago=1, state=CollectorState.UNAVAILABLE)
    silent = kit.view(graph["West"])
    assert (silent.collectors, silent.notes) == ((east,), ("Collector West gives no data",))
    assert kit.view(graph["both"]).collectors == (east,)
    basis = PageBasis(kit.overview(), None, east)
    assert [(c.position, c.gives_data, c.reason) for c in basis.collectors] == [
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


def test_dash010_one_answer_reads_the_ports_of_each_device_once(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """DASH-010, E.61 #13: ten tables of the same devices cost one read of each device.

    Args:
        monkeypatch: Counts the reads.

    Returns:
        None

    Raises:
        None
    """
    kit = page_fleet()
    reads: list[Any] = []
    real = catalog_order.read_interface_states

    def counted(*args: Any) -> Any:
        """Note the device, then read.

        Args:
            *args: As for ``read_interface_states``.

        Returns:
            Any: What it returns.

        Raises:
            None
        """
        reads.append(args[1])
        return real(*args)

    monkeypatch.setattr(catalog_order, "read_interface_states", counted)
    basis = PageBasis(kit.overview(), None, kit.collector("east"))
    for _ in range(10):
        section_view(basis, make_section(K.INTERFACE_TABLE, "t", which=Which.ALL))
    assert len(reads) == len(set(reads)) == 3  # the three devices that have ports
    PageBasis(kit.overview(), None, kit.collector("east")).catalog.interface_list()
    assert len(reads) == 6  # the next answer reads again: a page is never stale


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
