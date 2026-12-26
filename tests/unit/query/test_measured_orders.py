"""The orders by traffic and by use, which read the rates alone (E.66, E.69).

Each test compares them with the order that the whole samples give, with the rows of the newest
samples and without them.
Requirement and test IDs: UI-006 and API-005 (orders and pages), invariants 1 and 2.

Dependencies:
    pytest; vakr.adapters.sqlite.telemetry; tests.unit.query.query_testkit.

Example:
    $ uv run pytest tests/unit/query/test_measured_orders.py
"""

from collections.abc import Callable, Iterator
from dataclasses import replace
from pathlib import Path
from typing import Any
from unittest.mock import patch

import pytest

from tests.contract import contract_samples as samples
from tests.unit.adapters.sqlite.telemetry.telemetry_testkit import open_store, write
from tests.unit.query.history_testkit import UTC_SETTINGS
from tests.unit.query.query_testkit import NOW, Fleet
from vakr.adapters.sqlite.telemetry import SqliteTelemetry, SqliteTelemetryStore
from vakr.adapters.sqlite.telemetry.state import SqliteCurrentStateQuery
from vakr.domain.enums import BaselineState
from vakr.domain.errors import StorageError
from vakr.domain.ids import CollectorId, new_id
from vakr.domain.interfaces import Interface
from vakr.logic.link_state import LinkWord
from vakr.ports.telemetry import TelemetryBackend
from vakr.query.catalog import CatalogQueries
from vakr.query.catalog_order import InterfaceListRequest
from vakr.query.interface_reads import RowsRead
from vakr.query.interface_sorts import InterfaceSort
from vakr.query.jsonable import to_jsonable
from vakr.query.port_samples import SeenPorts, rates_in

_NONE: dict[str, Any] = dict.fromkeys(("in_bps", "out_bps", "sample_elapsed_us"))
SHAPES: tuple[dict[str, Any] | None, ...] = (
    {"in_bps": 5e8, "out_bps": 1.0}, {"in_bps": 1.0, "out_bps": 5e8},
    {"in_bps": 5e8, "out_bps": 5e8}, {"in_bps": None, "out_bps": 2e8},
    {"in_bps": 3e8, "out_bps": None}, {"in_bps": 0.0, "out_bps": 0.0},
    {"in_bps": 0.0, "out_bps": None}, _NONE,
    _NONE | {"baseline_state": BaselineState.NO_BASELINE}, None,
)  # fmt: skip
"""The newest sample of each port of a device; the last port has none."""
MEASURED = [s for s in InterfaceSort if s.value.startswith(("traffic", "utilization"))]


class _Lists:
    """Four devices with uneven ports, in a SQLite store."""

    def __init__(self, store: SqliteTelemetryStore) -> None:
        """Fill the stores.

        Args:
            store: The telemetry store.

        Returns:
            None

        Raises:
            None
        """
        self.fleet, self.store, self.settings = Fleet(), store, UTC_SETTINGS
        self.ports: list[Interface] = []
        self.east = self.fleet.collectors["east"].id
        for name in ("sw1", "sw2", "sw3", "sw4"):
            device = self.fleet.device(name)
            rows: list[Any] = [samples.poll(device.id, self.east, NOW)]
            for n, shape in enumerate(SHAPES):
                speed = None if n == 1 else 1000 * (1 + n % 3)
                port = self.fleet.interface(device, f"Gi1/0/{n}", if_type=6, if_high_speed=speed)
                self.ports.append(port)
                if shape is not None:
                    rows.append(samples.sample(device.id, port.id, self.east, NOW, **shape))
            write(SqliteTelemetry(store), rows)

    def open(self) -> TelemetryBackend:
        """Open a view of the store.

        Args:
            None

        Returns:
            TelemetryBackend: The view.

        Raises:
            None
        """
        return SqliteTelemetry(self.store)

    def views(self, opened: Callable[[], TelemetryBackend] | None, **choice: Any) -> list[Any]:
        """Return a list in each measured order, each from a new request.

        Args:
            opened: Opens the telemetry, or ``None`` for none.
            **choice: Fields of the request.

        Returns:
            list[Any]: The answers, as the API gives them.

        Raises:
            None
        """
        service = CatalogQueries(self.fleet.uow, opened, self.settings, self.fleet.clock)
        return [to_jsonable(service.interface_list(InterfaceListRequest(sort=s, **choice)))
                for s in MEASURED]  # fmt: skip


@pytest.fixture(params=["rows", "samples"])
def lists(tmp_path: Path, request: pytest.FixtureRequest) -> Iterator[_Lists]:
    """Fill the stores, and close them afterwards.

    Args:
        tmp_path: Directory for the telemetry.
        request: Whether the rows of the newest samples were built, as the collector does.

    Returns:
        Iterator[_Lists]: Yields the lists.

    Raises:
        None
    """
    store = open_store(tmp_path)
    if request.param == "rows":
        SqliteTelemetry(store).build_newest()
    yield _Lists(store)
    store.close()


def _same(lists: _Lists, opened: Any, **choice: Any) -> list[Any]:
    """Check that the read of the rates gives the answers of the read of whole samples.

    Args:
        lists: The stores.
        opened: Opens the telemetry, or ``None``.
        **choice: Fields of the request.

    Returns:
        list[Any]: The answers, by order.

    Raises:
        AssertionError: If an answer differs.
    """

    def whole_samples(read: RowsRead, interfaces: Any) -> Any:
        """Take the rates out of the whole samples.

        Args:
            read: The reads of the request.
            interfaces: The ports.

        Returns:
            Any: The rates by ID.

        Raises:
            None
        """
        return {i: rates_in(sample) for i, sample in read.samples(interfaces).items()}

    with patch.object(RowsRead, "rates", whole_samples):
        whole = lists.views(opened, **choice)
    assert lists.views(opened, **choice) == whole
    return whole


def test_e66_the_orders_are_those_of_the_whole_samples(lists: _Lists) -> None:
    """E.66 #1, UI-006, API-005, invariant 1: one rate, none, zero, no speed, and no sample.

    Args:
        lists: The stores.

    Returns:
        None

    Raises:
        None
    """
    for choice in ({"limit": 100}, {"limit": 7}, {"limit": 7, "offset": 9},
                   {"limit": 5, "offset": 38}, {"state": LinkWord.UNKNOWN}):  # fmt: skip
        found = _same(lists, lists.open, **choice)
        assert all(view["telemetry"]["value"] == "ok" for view in found), choice
    by_traffic = lists.views(lists.open, limit=100)[0]["rows"]
    values = [max((r["current"][k]["value"] for k in ("in_rate", "out_rate")
                   if r["current"][k]["value"] is not None), default=None)
              for r in by_traffic]  # fmt: skip
    known = [v for v in values if v is not None]
    assert known == sorted(known, reverse=True)
    assert values == known + [None] * 12  # a port without a value is last, and never 0


def test_e66_only_the_page_reads_whole_samples(
    lists: _Lists, monkeypatch: pytest.MonkeyPatch
) -> None:
    """E.66 #1, E.69, 12.9: one read of the rates of all, and one of the samples of the page.

    Args:
        lists: The stores.
        monkeypatch: Counts the reads.

    Returns:
        None

    Raises:
        None
    """
    asked: list[tuple[str, int]] = []
    for name in ("interface_rates_of", "interface_states_of"):
        real = getattr(SqliteCurrentStateQuery, name)

        def counted(self: Any, ports: Any, *args: Any, _name: str = name, _real: Any = real,
                    **kwargs: Any) -> Any:  # fmt: skip
            """Note how many ports one read asks for, then read.

            Args:
                self: The query.
                ports: The ports, by device.
                *args: The collector.
                _name: The read.
                _real: Reads.
                **kwargs: The bounds.

            Returns:
                Any: What it returns.

            Raises:
                None
            """
            asked.append((_name, sum(map(len, ports.values()))))
            return _real(self, ports, *args, **kwargs)

        monkeypatch.setattr(SqliteCurrentStateQuery, name, counted)
    service = CatalogQueries(lists.fleet.uow, lists.open, UTC_SETTINGS, lists.fleet.clock)
    request = InterfaceListRequest(sort=InterfaceSort.TRAFFIC, limit=7)
    service.interface_list(request)
    assert asked == [("interface_rates_of", 40), ("interface_states_of", 7)]
    asked.clear()
    service.interface_list(InterfaceListRequest(sort=InterfaceSort.ATTENTION_UTILIZATION, limit=7))
    assert asked == [("interface_states_of", 40)]  # it needs every state, so one read has all
    asked.clear()
    seen, opened = SeenPorts(), lists.open
    seen.read(opened, lists.ports[:10], lists.east, NOW, 100)
    for _ in range(2):  # the lists of one answer share what was read (E.61 #13)
        seen.rates(opened, lists.ports, lists.east, NOW, 100)
    assert asked == [("interface_states_of", 10), ("interface_rates_of", 30)]


def _pages(lists: _Lists) -> list[list[Any]]:
    """Return every page of 7 ports in each measured order, each page from a new request.

    Args:
        lists: The stores.

    Returns:
        list[list[Any]]: The pages, by order.

    Raises:
        AssertionError: If the pages of an order do not have each port once.
    """
    pages = [lists.views(lists.open, limit=7, offset=n) for n in range(0, 40, 7)]
    orders = [list(order) for order in zip(*pages, strict=True)]
    for order in orders:
        shown = [row["ref"]["interface_id"] for page in order for row in page["rows"]]
        assert sorted(shown) == sorted(str(port.id) for port in lists.ports)
    return orders


@pytest.mark.parametrize("column", ["in_bps", "ifindex_observed", "in_error_delta"])
def test_e69_the_page_with_a_damaged_sample_says_why_and_no_other(
    lists: _Lists, column: str
) -> None:
    """E.69, E.61 #25, invariant 2: the order stays, and the page of the port gives the reason.

    Args:
        lists: The stores.
        column: The column that is damaged: a rate, or one that no order looks at.

    Returns:
        None

    Raises:
        None
    """
    hurt = lists.ports[20].id
    with lists.store.writing() as conn:
        changed = conn.execute(
            f"UPDATE obs_iface_hot SET {column} = -5, baseline_state = 2 "  # noqa: S608 - a fixed name
            "WHERE series_key = (SELECT interface_key FROM dict_interface "
            "WHERE interface_uuid = ?)", (hurt.bytes,))  # fmt: skip
        assert changed.rowcount == 1
    why = "telemetry unreadable: a stored InterfaceObservation is not valid"
    for order in _pages(lists):
        told = [page["telemetry"]["reason"] for page in order]
        assert told == [
            why if str(hurt) in {row["ref"]["interface_id"] for row in page["rows"]} else None
            for page in order
        ]
    # These read the whole sample of every port, for its state.
    choice = InterfaceListRequest(sort=InterfaceSort.ATTENTION_UTILIZATION, limit=7)
    service = CatalogQueries(lists.fleet.uow, lists.open, UTC_SETTINGS, lists.fleet.clock)
    assert service.interface_list(choice).telemetry.reason == why
    for view in lists.views(lists.open, limit=7, state=LinkWord.UNKNOWN):
        assert view["telemetry"]["reason"] == why


def test_e66_lost_telemetry_says_so_in_every_order(lists: _Lists) -> None:
    """E.66 #2, invariant 2: no store, a store that cannot be read, and no collector.

    Args:
        lists: The stores.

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

    pages = ({"limit": 7}, {"limit": 5, "offset": 50})  # a page past the end reads no row
    for opened, why in ((None, "no telemetry database yet"),
                        (unreadable, "telemetry unreadable: disk I/O error")):  # fmt: skip
        for choice in pages:
            for view in _same(lists, opened, **choice):
                assert view["telemetry"]["reason"] == why
                assert view["total"] == 40
    lists.fleet = Fleet(positions=())
    device = lists.fleet.device("sw9")
    lists.fleet.interface(device, "Gi1/0/1", if_type=6)
    for choice in pages:
        for view in _same(lists, lists.open, **choice):
            assert view["telemetry"]["reason"] == "no collector has been registered yet"


def test_e69_a_lost_table_of_polls_is_told_on_every_page(lists: _Lists) -> None:
    """E.69, invariant 2: the rates can be read, and the samples of the page cannot.

    Args:
        lists: The stores.

    Returns:
        None

    Raises:
        None
    """
    with lists.store.writing() as conn:
        conn.execute("DROP TABLE obs_poll_hot")
    for order in _pages(lists):
        assert {page["telemetry"]["value"] for page in order} == {"unavailable"}


def test_e66_a_device_over_its_bound_keeps_the_same_order(lists: _Lists) -> None:
    """E.66 #1, E.29: the rates stop at the same port of a device as the whole samples.

    Args:
        lists: The stores.

    Returns:
        None

    Raises:
        None
    """
    limits = replace(UTC_SETTINGS.limits, max_device_interfaces=4)
    lists.settings = replace(UTC_SETTINGS, limits=limits)
    for choice in ({"limit": 7}, {"limit": 100}, {"limit": 5, "offset": 20}):
        _same(lists, lists.open, **choice)


def test_e66_one_answer_keeps_the_rates_of_each_collector_apart(lists: _Lists) -> None:
    """E.66 #1, STATE-004: the lists of a custom page can show different collectors.

    Args:
        lists: The stores.

    Returns:
        None

    Raises:
        None
    """
    west, port = new_id(CollectorId), lists.ports[0]
    mine = samples.sample(port.device_id, port.id, west, NOW, in_bps=7.0, out_bps=8.0)
    write(SqliteTelemetry(lists.store), [mine])
    seen, east = SeenPorts(), (lists.east, (5e8, 1.0))
    for collector, rates in (east, (west, (7.0, 8.0)), east):
        found, why = seen.rates(lists.open, lists.ports, collector, NOW, 100)
        assert (found[port.id], why) == (rates, None)


def test_e66_trouble_of_an_earlier_list_stays_for_the_answer(lists: _Lists) -> None:
    """E.66 #2, E.61 #13, invariant 2: one answer does not say both that a device is lost and not.

    Args:
        lists: The stores.

    Returns:
        None

    Raises:
        None
    """

    def busy() -> TelemetryBackend:
        """Fail as a store does while something else holds it.

        Args:
            None

        Returns:
            TelemetryBackend: Never.

        Raises:
            StorageError: Always.
        """
        raise StorageError("the database is busy", retryable=True)

    alone, whole = SeenPorts(), SeenPorts()
    for seen in (alone, whole):
        assert seen.read(busy, lists.ports[:10], lists.east, NOW, 100)[1] is not None
    rates, why = alone.rates(lists.open, lists.ports, lists.east, NOW, 100)
    found, reason = whole.read(lists.open, lists.ports, lists.east, NOW, 100)
    assert (rates, why) == ({i: rates_in(sample) for i, sample in found.items()}, reason)
    assert why == "telemetry unreadable: the database is busy"
