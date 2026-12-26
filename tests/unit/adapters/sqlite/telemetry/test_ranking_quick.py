"""A ranking of 15 minutes that SQLite works out is the one from every sample (E.65, DASH-T01, T02).

The reference is ``contract_ranking_projection.expected``, which computes each summary from the
samples by the port's rules. Random ports have 1 to 30 samples, so some have a p95 that is not
the largest one, some lack rates or packets, and some have a packet total that ends in a half.

Dependencies:
    pytest, random; tests.contract.contract_ranking_projection; the SQLite adapter.

Example:
    $ uv run pytest tests/unit/adapters/sqlite/telemetry/test_ranking_quick.py
"""

import random
from datetime import timedelta
from pathlib import Path
from unittest.mock import Mock, patch

import pytest

from tests.contract import contract_samples as s
from tests.contract.contract_ranking_projection import expected, fleet
from tests.contract.contract_ranking_projection import write as write_all
from tests.unit.adapters.sqlite.telemetry.telemetry_testkit import at, open_store
from vakr.adapters.sqlite.telemetry import SqliteTelemetry, rankings
from vakr.adapters.sqlite.telemetry.keys import find_key
from vakr.adapters.sqlite.telemetry.ranking_quick import quick_figures, whole_packets
from vakr.domain.ids import CollectorId, InterfaceId, new_id
from vakr.domain.observations import InterfaceObservation
from vakr.domain.series import TimeWindow
from vakr.domain.timestamps import to_epoch_us
from vakr.logic.stats import p95, p95_is_maximum

QUARTER = timedelta(minutes=15)


def _awkward(rnd: random.Random, col: CollectorId, start: object) -> list[InterfaceObservation]:
    """Make samples of 40 ports within 15 minutes, 1 to 30 each.

    Args:
        rnd: The source of the figures.
        col: The collector.
        start: When the window starts.

    Returns:
        list[InterfaceObservation]: The samples.

    Raises:
        None
    """
    device, out = s.device().id, []
    maybe = lambda value: None if rnd.random() < 0.1 else value  # noqa: E731
    for n in range(40):
        port, halves = new_id(InterfaceId), n % 5 == 0
        for k in range(rnd.randint(1, 30)):
            figures = {
                "in_bps": maybe(rnd.uniform(0, 1e10)), "out_bps": maybe(rnd.uniform(0, 1e9)),
                "in_pps": 1.0 if halves else maybe(rnd.uniform(0, 1e6)),
                "out_pps": 0.0 if halves else maybe(rnd.uniform(0, 1e5)),
                "in_error_delta": 1 if halves else maybe(rnd.choice((0, 0, 7))),
                "out_error_delta": 0 if halves else maybe(rnd.choice((0, 3))),
                "sample_elapsed_us": 500_000 if halves else rnd.randint(1_000_000, 61_000_000),
            }  # fmt: skip
            out.append(s.sample(device, port, col, start + k * timedelta(seconds=30),  # ty: ignore[unsupported-operator]
                                **figures))  # fmt: skip
    return out


@pytest.mark.parametrize("seed", range(6))
def test_e65_1_a_quick_ranking_is_the_exact_one(tmp_path: Path, seed: int) -> None:
    """E.65 #1, DASH-003, DASH-004: from staging, from a day table, and from both together.

    Args:
        tmp_path: Directory for the database.
        seed: Seed of the random samples.

    Returns:
        None

    Raises:
        None
    """
    rnd = random.Random(seed)  # noqa: S311 - test data, not a secret
    store = open_store(tmp_path)
    backend, col = SqliteTelemetry(store), new_id(CollectorId)
    old, new = _awkward(rnd, col, at(0, 12)), _awkward(rnd, col, at(1, 23, 53))
    write_all(backend, old)
    backend.maintain(at(1, 12))
    write_all(backend, new)
    for rows, start in ((old, at(0, 12)), (new, at(1, 23, 53)), (new, at(1, 23, 57))):
        window = TimeWindow(start, start + QUARTER)
        found = rankings.window_summaries(store, col, window)
        assert found == expected(rows, col, window)
        with patch.object(rankings, "QUICK_SPAN_US", 0):
            assert rankings.window_summaries(store, col, window) == found
    assert rankings.window_summaries(store, col, window, 3).items == found.items[:3]
    store.close()


def test_e65_1_only_ports_in_doubt_are_scanned(tmp_path: Path) -> None:
    """E.65 #1: at a poll each minute no sample is handed over; a longer window takes the scan.

    Args:
        tmp_path: Directory for the database.

    Returns:
        None

    Raises:
        None
    """
    store = open_store(tmp_path)
    rows, cols = fleet()
    write_all(SqliteTelemetry(store), rows)
    full = Mock(wraps=rankings.scan)
    with patch.object(rankings, "scan", full):
        rankings.window_summaries(store, cols[0], TimeWindow(s.T0, s.T0 + QUARTER))
        assert full.call_count == 0
        rankings.window_summaries(store, cols[0], TimeWindow(s.T0, s.T0 + 2 * QUARTER))
        assert full.call_count == 1
    store.close()


def test_e68_1_sqlite_finishes_every_sum_before_the_first_row(tmp_path: Path) -> None:
    """E.68 #1: the statement sorts apart, so the rest of an overview is not held up by the scan.

    No answer depends on the order. Without it SQLite hands over each interface as it goes,
    and takes Python's lock each time.

    Args:
        tmp_path: Directory for the database.

    Returns:
        None

    Raises:
        None
    """
    store = open_store(tmp_path)
    rows, cols = fleet()
    write_all(SqliteTelemetry(store), rows)
    asked: list[str] = []
    with store.reading() as conn:
        collector = find_key(conn, store.keys, "collector", cols[0])
        assert collector is not None
        conn.set_trace_callback(asked.append)
        quick_figures(conn, collector, (to_epoch_us(s.T0), to_epoch_us(s.T0 + QUARTER)))
        conn.set_trace_callback(None)
        sums = [sql for sql in asked if "GROUP BY series_key" in sql]
        plans = [[row[-1] for row in conn.execute(f"EXPLAIN QUERY PLAN {sql}")] for sql in sums]
    assert len(plans) == 1
    assert "USE TEMP B-TREE FOR ORDER BY" in plans[0]
    store.close()


def test_e65_1_when_the_largest_sample_is_the_p95_and_a_total_is_certain() -> None:
    """E.65 #1: below 20 samples; and a total beside a half is left to the exact sum.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    for n in range(1, 60):
        assert p95_is_maximum(n) == (p95(range(n)) == n - 1)
    assert p95_is_maximum(0)
    assert [n for n in range(1, 60) if p95_is_maximum(n)] == list(range(1, 20))
    assert (whole_packets(0.0), whole_packets(7_400_000.0)) == (0, 7)
    assert whole_packets(2_500_000.0) is None
    assert whole_packets(2_500_000.0000000005) is None
    assert whole_packets(float("inf")) is None
