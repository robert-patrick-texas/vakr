"""M4 query budgets on SQLite at MVP scale, small enough for the default suite (MVP-ACC-05, 12.9).

- MVP-ACC-05: a 400-day interface traffic graph (two series from 15-minute
  rollups re-bucketed to 12 hours) renders in under 2 s.
- 12.9: the default 15-minute top-utilization and top-error rankings over
  all 1,600 MVP interfaces answer within the 2 s dashboard budget.
- E.82: a day of the 12 interfaces of a sum and of the 8 devices of a group, each
  answer in under 2 s. The reads are counted too: packets cost what traffic costs, and
  errors with the drops cost twice the series and no more. The 12 ports of one device
  whose poll interval changed cost three reads more, and not three for each port.

``bench_history`` measures the same reads over full days (including the
24-hour ranking) and is run by hand; its numbers are in
``docs/architecture/queries.md``.

Dependencies:
    pytest; tests.performance.sqlite_telemetry.history_load.

Example:
    $ uv run pytest tests/performance/sqlite_telemetry/test_history_budget.py
"""

import json
import time
from collections.abc import Generator
from contextlib import contextmanager
from dataclasses import replace
from datetime import timedelta
from functools import partial
from pathlib import Path
from sqlite3 import Connection

import pytest

from tests.performance.sqlite_telemetry.history_load import (
    build_topology,
    load_minutes,
    metadata_for,
    open_store,
    rollup_days,
)
from tests.performance.sqlite_telemetry.tele_workload import START
from tests.performance.sqlite_telemetry.tele_workload import Generator as Workload
from vakr.adapters.sqlite.telemetry import SqliteTelemetry, SqliteTelemetryStore
from vakr.domain.ids import BatchId, DeviceId, InterfaceId, new_id
from vakr.domain.polls import DevicePoll
from vakr.ports.clock import ManualClock
from vakr.query import QuerySettings, to_jsonable
from vakr.query.history import HistoryQueries
from vakr.query.history_limits import GRAPHS_PER_REQUEST, GRID_POINTS, RangePreset
from vakr.query.history_requests import GraphKind, GraphRequest, TimeRange
from vakr.query.history_views import MarkerKind
from vakr.query.ranking_views import RankingRequest
from vakr.query.rankings import RankingQueries

BUDGET_S = 2.0
SETTINGS = QuerySettings(timezone="UTC")
GROUP = 8
"""Devices of one graph of a group (E.79)."""
ANSWER_BYTES = 1_500_000
"""The most that one answer may weigh: 1.2 MB for the errors and drops of 12 interfaces."""


def test_mvp_acc_05_400_day_graph_under_two_seconds(tmp_path: Path) -> None:
    """MVP-ACC-05, 10.6: 400 days of rollups for one interface render in under 2 s.

    Args:
        tmp_path: Directory for the database file.

    Returns:
        None

    Raises:
        None
    """
    topo = build_topology(21)
    store, telemetry = open_store(tmp_path)
    try:
        iface, east = InterfaceId(topo.interfaces[5][0]), topo.collectors[0]
        assert rollup_days(telemetry(), iface, east, 400) == 400 * 96 * 2
        service = HistoryQueries(metadata_for(topo), telemetry, SETTINGS, ManualClock(START))
        request = GraphRequest(TimeRange(RangePreset.D400), collector_id=east)
        started = time.perf_counter()
        graph = service.interface_graph(iface, GraphKind.TRAFFIC, request)
        elapsed = time.perf_counter() - started
    finally:
        store.close()
    assert graph is not None
    assert graph.available
    assert [(s.metric, len(s.points)) for s in graph.series] == [("in_bps", 800), ("out_bps", 800)]
    assert graph.series[0].resolutions[0].bucket_seconds == 43_200
    assert graph.series[0].points[-1].value is not None
    assert elapsed < BUDGET_S, f"400-day graph took {elapsed:.2f} s"


def test_12_9_top_n_15_minutes_at_mvp_scale(tmp_path: Path) -> None:
    """12.9, DASH-003: the default 15-minute rankings over 1,600 interfaces stay within 2 s.

    Args:
        tmp_path: Directory for the database file.

    Returns:
        None

    Raises:
        None
    """
    topo = build_topology(21)
    store, telemetry = open_store(tmp_path)
    try:
        load_minutes(SqliteTelemetry(store), topo, 16)
        clock = ManualClock(START + timedelta(minutes=16))
        service = RankingQueries(metadata_for(topo), telemetry, SETTINGS, clock)
        started = time.perf_counter()
        util = service.top_utilization(RankingRequest())
        errors = service.top_errors(RankingRequest())
        elapsed = time.perf_counter() - started
    finally:
        store.close()
    assert (util.candidates, len(util.rows), util.excluded_total) == (1600, 10, 0)
    assert util.rows[0].score_pct >= util.rows[-1].score_pct
    assert util.rows[0].coverage.label == "15 of 15 samples"
    assert len(errors.rows) == 10
    assert errors.computed_at == util.computed_at
    assert elapsed < BUDGET_S, f"15-minute rankings took {elapsed:.2f} s"


def count_reads(store: SqliteTelemetryStore, monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """Count the reads of a store from now on.

    Args:
        store: The store.
        monkeypatch: Puts the store's own ``reading`` back.

    Returns:
        list[str]: One entry for each read; clear it to start again.

    Raises:
        None
    """
    reads: list[str] = []
    asked = store.reading

    @contextmanager
    def reading() -> Generator[Connection]:
        """Open a read and count it.

        Args:
            None

        Returns:
            Generator[Connection]: The connection of the read.

        Raises:
            None
        """
        reads.append("read")
        with asked() as conn:
            yield conn

    monkeypatch.setattr(store, "reading", reading)
    return reads


def test_e82_a_day_of_a_sum_and_of_a_group_within_the_budget(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """E.82, UI-004, 12.9: 12 interfaces of 12 devices and the pings of 8, for 24 hours.

    A read takes the rows of one interface or device alone, so only those are stored here.
    Each interface costs four reads for its traffic and for its packets, and six for its errors
    with the drops: one for each series, and two for its state and its horizon.

    Args:
        tmp_path: Directory for the database file.
        monkeypatch: Counts the reads of the store.

    Returns:
        None

    Raises:
        None
    """
    topo = build_topology(21)
    devices = topo.devices[:GRAPHS_PER_REQUEST]
    ports = tuple(next(i for i in topo.interfaces if i[1] == d) for d in devices)
    topo = replace(topo, collectors=topo.collectors[:1], devices=devices, interfaces=ports)
    store, telemetry = open_store(tmp_path)
    try:
        load_minutes(SqliteTelemetry(store), topo, 1440)
        clock = ManualClock(START + timedelta(days=1))
        sets = HistoryQueries(metadata_for(topo), telemetry, SETTINGS, clock).sets
        reads = count_reads(store, monkeypatch)
        day = GraphRequest(TimeRange(RangePreset.H24), collector_id=topo.collectors[0],
                           max_points=GRID_POINTS)  # fmt: skip
        ids = [InterfaceId(i) for i, *_ in ports]
        answers = {
            **{kind.value: partial(sets.graphs, ids, kind, day, grid=True)
               for kind in (GraphKind.TRAFFIC, GraphKind.PACKETS, GraphKind.ERRORS)},
            "pings": partial(sets.reachability, [DeviceId(d) for d in devices[:GROUP]], day),
        }  # fmt: skip
        cost: dict[str, int] = {}
        for name, answer in answers.items():
            reads.clear()
            started = time.perf_counter()
            text = json.dumps(to_jsonable(answer()))
            elapsed = time.perf_counter() - started
            cost[name] = len(reads)
            assert elapsed < BUDGET_S, f"{name} took {elapsed:.2f} s"
            assert text.count('"value": ') > len(ids) * 288, name
            assert len(text) < ANSWER_BYTES, f"{name}: {len(text)} bytes"
    finally:
        store.close()
    n = len(ids)
    assert cost == {"traffic": 4 * n + 1, "packets": 4 * n + 1, "errors": 6 * n + 1,
                    "pings": 7 * GROUP + 1}  # fmt: skip


@pytest.mark.parametrize("grid", [True, False])
def test_e82_6_the_ports_of_a_device_share_the_read_of_its_changed_interval(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, *, grid: bool
) -> None:
    """E.82 #6, UI-004: 12 ports of a device that was polled every 5 minutes, and now every minute.

    Each port sees a gap between the older polls. The longest interval and the poll records
    are then read once for the answer, with or without a shared grid.

    Args:
        tmp_path: Directory for the database file.
        monkeypatch: Counts the reads of the store.
        grid: Whether the graphs share a time grid.

    Returns:
        None

    Raises:
        None
    """
    topo = build_topology(21)
    device = topo.devices[0]
    twelve = enumerate(topo.interfaces[:GRAPHS_PER_REQUEST], 1)
    ports = tuple((i, device, n, base, size) for n, (i, _, _, base, size) in twelve)
    topo = replace(topo, collectors=topo.collectors[:1], devices=(device,), interfaces=ports)
    store, telemetry = open_store(tmp_path)
    try:
        backend, made = SqliteTelemetry(store), Workload(topo, 21)
        for m in [*range(0, 60, 5), *range(60, 120)]:
            rows = [replace(o, effective_interval_s=300) if m < 60 and isinstance(o, DevicePoll)
                    else o for o in made.minute(m)]  # fmt: skip
            backend.writer.write_batch(new_id(BatchId), rows)
        backend.maintain(START + timedelta(minutes=123))
        clock = ManualClock(START + timedelta(hours=2))
        sets = HistoryQueries(metadata_for(topo), telemetry, SETTINGS, clock).sets
        reads = count_reads(store, monkeypatch)
        asked = GraphRequest(TimeRange(RangePreset.H6), collector_id=topo.collectors[0],
                             max_points=GRID_POINTS)  # fmt: skip
        found = sets.graphs(
            [InterfaceId(i) for i, *_ in ports], GraphKind.TRAFFIC, asked, grid=grid
        )
    finally:
        store.close()
    assert len(found.graphs) == len(ports) == GRAPHS_PER_REQUEST
    for line in (s for g in found.graphs for s in g.series):
        assert line.longest_interval_seconds == 300
        # Only the hours before the first poll have none.
        assert [m.end for m in line.markers if m.kind is MarkerKind.GAP] == [START]
    assert len(reads) == 4 * len(ports) + grid + 2
