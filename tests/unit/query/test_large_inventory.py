"""STATE-001, UI-006, DASH-003, E.64: one bound for every interface, and orders that read little.

The copy in memory, a ranking, a read by subject and the paging of a section must all reach
the same number of interfaces, or a large network loses ports in one place and not in another.
An order by traffic or by use compares samples, and reads the states of its page alone.

Dependencies:
    pytest; tests.unit.query.history_testkit, query_testkit.

Example:
    $ uv run pytest tests/unit/query/test_large_inventory.py
"""

from typing import Any

import pytest

from tests.unit.query.history_testkit import UTC_SETTINGS, catalog
from tests.unit.query.query_testkit import Fleet
from vakr.adapters.memory.telemetry_changes import MemoryChangeQuery
from vakr.api.routes_pages import MAX_OFFSET
from vakr.domain.errors import StorageError, ValidationError
from vakr.domain.paging import MAX_INTERFACES
from vakr.ports.telemetry import TelemetryBackend
from vakr.ports.telemetry.change_marks import MAX_SUBJECTS, check_subjects
from vakr.ports.telemetry.rankings import MAX_RANKED_INTERFACES, check_ranking_bounds
from vakr.query.catalog import CatalogQueries
from vakr.query.catalog_order import InterfaceListRequest, InterfaceSort
from vakr.query.settings import QueryLimits

RATES = {"Gi1": (5e6, 1e6), "Gi2": (None, 9e6), "Gi3": (2e6, None), "Gi4": (None, None)}
"""Inbound and outbound bit/s of each port; Gi5 has no sample."""


def _fleet() -> Fleet:
    """Build one device with five ports of 1 Gb/s, four of them with a sample.

    Args:
        None

    Returns:
        Fleet: The fleet.

    Raises:
        None
    """
    fleet = Fleet()
    device = fleet.device("core1")
    fleet.poll(device)
    for name in (*RATES, "Gi5"):
        port = fleet.interface(device, name, if_type=6, if_high_speed=1000)
        if name in RATES:
            fleet.sample(port, in_bps=RATES[name][0], out_bps=RATES[name][1])
    return fleet


def test_e64_1_every_read_reaches_the_same_number_of_interfaces() -> None:
    """E.64 #1: 100,000 in the copy, a ranking, a read by subject, and the paging of a section.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    assert MAX_INTERFACES == 100_000
    bounds = {QueryLimits().max_interfaces_counted, MAX_RANKED_INTERFACES, MAX_SUBJECTS, MAX_OFFSET}
    assert bounds == {MAX_INTERFACES}
    check_subjects(range(MAX_INTERFACES))
    check_ranking_bounds(900, MAX_INTERFACES)
    with pytest.raises(ValidationError):
        check_subjects(range(MAX_INTERFACES + 1))
    with pytest.raises(ValidationError):
        check_ranking_bounds(900, MAX_INTERFACES + 1)


@pytest.mark.parametrize(
    ("sort", "order"),
    [
        (InterfaceSort.TRAFFIC, ["Gi2", "Gi1", "Gi3", "Gi4", "Gi5"]),
        (InterfaceSort.TRAFFIC_IN, ["Gi1", "Gi3", "Gi2", "Gi4", "Gi5"]),
        (InterfaceSort.UTILIZATION, ["Gi2", "Gi1", "Gi3", "Gi4", "Gi5"]),
        (InterfaceSort.UTILIZATION_OUT, ["Gi2", "Gi1", "Gi3", "Gi4", "Gi5"]),
    ],
)
def test_e64_2_a_measured_order_reads_the_states_of_its_page_alone(
    sort: InterfaceSort, order: list[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    """E.64 #2, invariant 1: the order of the numbers shown, unknown last, and few states read.

    Args:
        sort: The order.
        order: The ports in it.
        monkeypatch: Counts the ports whose states are read.

    Returns:
        None

    Raises:
        None
    """
    fleet, asked = _fleet(), []
    real = MemoryChangeQuery.link_marks

    def counted(self: MemoryChangeQuery, collector: Any, ports: Any, *args: Any) -> Any:
        """Note how many ports one read names, then read.

        Args:
            self: The query.
            collector: The collector.
            ports: The ports.
            *args: The devices and the window.

        Returns:
            Any: What it returns.

        Raises:
            None
        """
        asked.append(len(ports))
        return real(self, collector, ports, *args)

    monkeypatch.setattr(MemoryChangeQuery, "link_marks", counted)
    whole = catalog(fleet).interface_list(InterfaceListRequest(sort=sort))
    assert [r.ref.name for r in whole.rows] == order
    asked.clear()
    page = catalog(fleet).interface_list(InterfaceListRequest(sort=sort, limit=2))
    assert ([r.ref.name for r in page.rows], page.total) == (order[:2], 5)
    assert asked == [2]


def test_e64_2_an_order_that_could_not_read_says_so() -> None:
    """E.64 #2, invariant 2: with no telemetry an order by traffic is by name, and says why.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """

    def unreadable() -> TelemetryBackend:
        """Fail as a store on a lost disk does.

        Args:
            None

        Returns:
            TelemetryBackend: Never.

        Raises:
            StorageError: Always.
        """
        raise StorageError("disk I/O error", retryable=False)

    fleet = _fleet()
    service = CatalogQueries(fleet.uow, unreadable, UTC_SETTINGS, fleet.clock)
    view = service.interface_list(InterfaceListRequest(sort=InterfaceSort.TRAFFIC, limit=2))
    assert ([r.ref.name for r in view.rows], view.total) == (["Gi1", "Gi2"], 5)
    assert view.telemetry.value == "unavailable"
