"""The orders that put the watched ports that are down first, and one state (E.59 #7, #8).

Requirement and test IDs: UI-006 and E.42 #4 (the priority order stays under it), API-005
(totals and pages), invariant 2 (a port that nobody knows is Unknown, never Down).

Dependencies:
    pytest; tests.unit.query.history_testkit.

Example:
    $ uv run pytest tests/unit/query/test_interface_sorts.py
"""

from collections.abc import Sequence
from dataclasses import replace
from datetime import timedelta

from tests.unit.query.history_testkit import UTC_SETTINGS, catalog
from tests.unit.query.query_testkit import NOW, Fleet
from vakr.domain.enums import IfAdminStatus, IfOperStatus, InterestClass
from vakr.domain.interfaces import Interface, InterfaceAnnotation
from vakr.logic.link_state import LinkLevel, LinkWord
from vakr.query.catalog_index import CatalogIndex
from vakr.query.catalog_order import InterfaceListRequest, list_rows
from vakr.query.catalog_views import InterfaceListRow
from vakr.query.detail_views import LinkView
from vakr.query.interface_sorts import Cut, InterfaceSort, RowReader, ordered
from vakr.query.views import Reading

UP = LinkView(LinkWord.UP, LinkLevel.GOOD, None, NOW, None)


def _down(level: LinkLevel, hours: float | None) -> LinkView:
    """Return the state of a port that lost its link.

    Args:
        level: How much it matters.
        hours: How long ago it last carried traffic, if that is known.

    Returns:
        LinkView: ``Down``.

    Raises:
        None
    """
    at = None if hours is None else NOW - timedelta(hours=hours)
    return LinkView(LinkWord.DOWN, level, at, at, None)


LINKS = {
    "Gi0/0/1": UP,
    "Gi0/0/2": _down(LinkLevel.ATTENTION, 60),
    "Gi0/0/3": _down(LinkLevel.ERROR, 0.5),
    "Gi0/0/4": _down(LinkLevel.NEUTRAL, None),
    "Gi0/0/5": _down(LinkLevel.WARNING, 5),
    "Gi1/0/1": UP,
    "Gi1/0/2": _down(LinkLevel.NONE, 0.1),
}
"""Each port's state. The ports of slot 0 are watched, and those of slot 1 are not."""

USE = {"Gi0/0/1": 40.0, "Gi0/0/2": 99.0, "Gi0/0/4": 60.0, "Gi1/0/1": 90.0}
"""Each port's outbound use in percent, where it is known."""


def _fleet() -> Fleet:
    """Build one device with five Primary ports and two that nobody watches.

    Args:
        None

    Returns:
        Fleet: The fleet.

    Raises:
        None
    """
    fleet = Fleet()
    core = fleet.device("core1")
    for name in LINKS:
        primary = name.startswith("Gi0/")
        note = InterfaceAnnotation(interest=InterestClass.PRIMARY if primary else None)
        fleet.interface(core, name, if_type=6, if_high_speed=1000, annotation=note)
    return fleet


def _reader(fleet: Fleet, asked: list[int]) -> RowReader:
    """Return a row reader that gives each port the state of ``LINKS`` and the use of ``USE``.

    Args:
        fleet: The fleet.
        asked: Gets how many rows each read asked for.

    Returns:
        RowReader: The reader.

    Raises:
        None
    """
    real = list_rows(None, fleet.collectors["east"], NOW, UTC_SETTINGS)

    def read(
        index: CatalogIndex, interfaces: Sequence[Interface]
    ) -> tuple[list[InterfaceListRow], Reading]:
        """Read rows, each with its state from ``LINKS`` and its use from ``USE``.

        Args:
            index: The inventory.
            interfaces: The interfaces.

        Returns:
            tuple: The rows, and the telemetry reading.

        Raises:
            None
        """
        asked.append(len(interfaces))
        rows, telemetry = real(index, interfaces)
        found = []
        for r in rows:
            use = USE.get(r.ref.name)
            out = r.current.out_util if use is None else Reading(f"{use}%", use)
            current = replace(r.current, link=LINKS[r.ref.name], out_util=out)
            found.append(replace(r, current=current))
        return found, telemetry

    return read


def _names(cut: Cut, asked: list[int] | None = None) -> tuple[list[str], int]:
    """Return the names on one page, and how many interfaces there are in all.

    Args:
        cut: The state, the order, and the page.
        asked: Gets how many rows each read asked for.

    Returns:
        tuple: Names in order, and the total.

    Raises:
        None
    """
    fleet = _fleet()
    index = catalog(fleet).inventory()
    reader = _reader(fleet, asked if asked is not None else [])
    rows, total, _ = ordered(index, index.interfaces, cut, reader)
    return [r.ref.name for r in rows], total


def test_e59_a_watched_port_that_is_down_comes_first_newest_traffic_first() -> None:
    """E.59 #7, UI-006: red, orange, amber, then every other port in the priority order.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    asked: list[int] = []
    names, total = _names(Cut(InterfaceSort.ATTENTION, 0, 100), asked)
    concerns, rest = ["Gi0/0/3", "Gi0/0/5", "Gi0/0/2"], ["Gi0/0/1", "Gi0/0/4", "Gi1/0/1", "Gi1/0/2"]
    assert (names, total) == (concerns + rest, 7)
    # It reads the watched ports to order them, and then the page: never every port twice.
    assert asked == [5, 7]
    assert _names(Cut(InterfaceSort.ATTENTION, 2, 2)) == (["Gi0/0/2", "Gi0/0/1"], 7)
    assert _names(Cut(InterfaceSort.PRIORITY, 0, 100))[0] == sorted(LINKS)


def test_e59_circuits_that_are_down_stand_above_the_fullest() -> None:
    """E.59 #8, DASH-002: down by the newest traffic, whatever the use, then by use, unknown last.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    order = InterfaceSort.ATTENTION_UTILIZATION
    down = ["Gi0/0/3", "Gi0/0/5", "Gi0/0/2"]
    # Grey and unwatched ports that are down are no concern: they stand by their use.
    by_use = ["Gi1/0/1", "Gi0/0/4", "Gi0/0/1", "Gi1/0/2"]
    assert _names(Cut(order, 0, 100)) == (down + by_use, 7)
    assert _names(Cut(order, 2, 2)) == (["Gi0/0/2", "Gi1/0/1"], 7)
    # The plain order by use does not look at the state.
    plain = _names(Cut(InterfaceSort.UTILIZATION, 0, 4))[0]
    assert plain == ["Gi0/0/2", "Gi1/0/1", "Gi0/0/4", "Gi0/0/1"]


def test_e59_one_state_keeps_its_ports_and_counts_them() -> None:
    """E.59 #7, API-005: the total and the pages are those of the state asked for.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    down = ["Gi0/0/3", "Gi0/0/5", "Gi0/0/2", "Gi0/0/4", "Gi1/0/2"]
    assert _names(Cut(InterfaceSort.ATTENTION, 0, 100, LinkWord.DOWN)) == (down, 5)
    assert _names(Cut(InterfaceSort.ATTENTION, 3, 2, LinkWord.DOWN)) == (down[3:], 5)
    assert _names(Cut(InterfaceSort.NAME, 0, 100, LinkWord.UP)) == (["Gi0/0/1", "Gi1/0/1"], 2)
    assert _names(Cut(InterfaceSort.TRAFFIC, 0, 100, LinkWord.ADMIN_DOWN)) == ([], 0)


def test_e59_the_list_takes_the_state_from_the_stored_samples() -> None:
    """E.59 #7, invariant 2: a sample that is not up/up is Down; with no sample it is Unknown.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    fleet = _fleet()
    service = catalog(fleet)
    index = service.inventory()
    lost = next(i for i in index.interfaces if i.if_name == "Gi0/0/4")
    fleet.sample(lost, in_bps=5e6, admin_status=IfAdminStatus.UP, oper_status=IfOperStatus.DOWN)
    first = service.interface_list(InterfaceListRequest(sort=InterfaceSort.ATTENTION)).rows[0]
    assert (first.ref.name, first.current.link.word) == ("Gi0/0/4", LinkWord.DOWN)
    down = service.interface_list(InterfaceListRequest(state=LinkWord.DOWN))
    assert ([r.ref.name for r in down.rows], down.total) == (["Gi0/0/4"], 1)
    unknown = service.interface_list(InterfaceListRequest(state=LinkWord.UNKNOWN))
    assert (unknown.total, unknown.next_offset) == (6, None)
