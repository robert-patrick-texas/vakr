"""The peaks and the 95th percentile of a traffic graph (E.72, RATE-008, RET-004, 10.6, 12.6).

The first test works both out a second way: from the raw samples, in plain Python, with
gaps in them, and with nothing of the code under test. Both stores must agree with it.

Dependencies:
    pytest; tests.unit.query.history_testkit; the memory and SQLite telemetry stores.

Example:
    $ uv run pytest tests/unit/query/test_history_percentile.py
"""

import random
from collections import defaultdict
from collections.abc import Iterator
from datetime import datetime, timedelta
from pathlib import Path

import pytest

from tests.contract import contract_samples as s
from tests.unit.query.history_testkit import history, minutes, physical_fleet
from tests.unit.query.query_testkit import NOW, Fleet
from vakr.adapters.sqlite.telemetry import (
    TELEMETRY_FILE,
    SqliteTelemetryStore,
    sqlite_telemetry_factory,
    telemetry_migrations,
)
from vakr.domain.enums import BaselineState
from vakr.domain.ids import BatchId, InterfaceId, new_id
from vakr.domain.quality import Quality
from vakr.domain.rollups import ROLLUP_BUCKET_SECONDS
from vakr.domain.series import Metric
from vakr.domain.state import RollupBucket
from vakr.ports.clock import ManualClock
from vakr.query import GraphKind, GraphRequest, RangePreset, TimeRange
from vakr.query.history_limits import GRAPHS_PER_REQUEST
from vakr.query.history_views import GraphView
from vakr.query.units import BITS, PERCENT, si_text

MINUTE, DAY = timedelta(minutes=1), timedelta(days=1)
RESET = Quality.BASELINE_UPTIME_RESET
type Samples = dict[datetime, float | None]


@pytest.fixture(params=["memory", "sqlite"])
def stored(request: pytest.FixtureRequest, tmp_path: Path) -> Iterator[tuple[Fleet, InterfaceId]]:
    """Give a fleet with one port, on each telemetry store in turn.

    Args:
        request: Names the store.
        tmp_path: Directory of the SQLite file.

    Returns:
        Iterator[tuple[Fleet, InterfaceId]]: The fleet and its port.

    Raises:
        None
    """
    built, _, iface = physical_fleet()
    if request.param == "memory":
        yield built, iface.id
        return
    telemetry_migrations(tmp_path / TELEMETRY_FILE).migrate()
    store = SqliteTelemetryStore(tmp_path / TELEMETRY_FILE)
    built.telemetry = sqlite_telemetry_factory(store)
    yield built, iface.id
    store.close()


def _graph(fleet: Fleet, iface: InterfaceId, start: datetime, end: datetime,
           kind: GraphKind = GraphKind.TRAFFIC) -> GraphView:  # fmt: skip
    """Read a graph of a custom range.

    Args:
        fleet: The fleet.
        iface: The port.
        start: Start.
        end: End.
        kind: Which graph.

    Returns:
        GraphView: The graph.

    Raises:
        None
    """
    found = history(fleet).interface_graph(iface, kind, GraphRequest(TimeRange(None, start, end)))
    assert found is not None
    assert found.available
    return found


def _measured(days: int) -> Samples:
    """Make a poll for each minute up to ``NOW``, with bursts, lost polls and invalid ones.

    Args:
        days: How many days.

    Returns:
        Samples: The value of each poll that was stored; ``None`` where it had none.

    Raises:
        None
    """
    rng = random.Random(72)  # noqa: S311 - a repeatable load, not a secret
    out: Samples = {}
    for m in range(days * 1440, 0, -1):
        if 1000 <= m < 1300 or rng.random() < 0.05:  # an outage of five hours, and lost polls
            continue
        burst = 9e8 if rng.random() < 0.01 else 0.0
        out[NOW - m * MINUTE] = None if rng.random() < 0.03 else rng.uniform(1e6, 9e7) + burst
    return out


def _roll_up(fleet: Fleet, iface: InterfaceId, raw: Samples, until: datetime) -> None:
    """Store the rollup of each quarter-hour that ends by a time, worked out in plain Python.

    Args:
        fleet: The fleet.
        iface: The port.
        raw: The samples.
        until: The rollups reach to here.

    Returns:
        None

    Raises:
        None
    """
    slots = _steps(raw, 900)
    col = fleet.collectors["east"].id
    buckets = []
    for start, values in slots.items():
        at = datetime.fromtimestamp(start, NOW.tzinfo)
        if at + 15 * MINUTE > until:
            continue
        valid = sorted(v for v in values if v is not None)
        mean = sum(valid) / len(valid) if valid else None
        low, high = (valid[0], valid[-1]) if valid else (None, None)
        buckets.append(RollupBucket(iface, col, Metric.IN_BPS, at, ROLLUP_BUCKET_SECONDS, 15,
                                    len(values), len(valid), minimum=low, mean=mean, p95=high,
                                    maximum=high))  # fmt: skip
    fleet.telemetry().rollups.write(buckets)


def _steps(raw: Samples, width: int) -> dict[int, list[float | None]]:
    """Sort samples into steps of a width.

    Args:
        raw: The samples.
        width: Seconds.

    Returns:
        dict[int, list[float | None]]: The values of each step, by its start in Unix seconds.

    Raises:
        None
    """
    out: dict[int, list[float | None]] = defaultdict(list)
    for at, value in raw.items():
        out[int(at.timestamp()) // width * width].append(value)
    return out


@pytest.mark.parametrize("hours", [30, 80.13, 120, 760, 2400.4])
def test_e72_peaks_and_percentile_match_the_raw_samples(
    stored: tuple[Fleet, InterfaceId], hours: float
) -> None:
    """E.72, RET-004, STORE-012: each step's average and peak, and one p95 of 15 minutes, by hand.

    The two longest windows read rollups, and samples for the newest 3 hours.

    Args:
        stored: The fleet and its port, on each store.
        hours: Length of the window.

    Returns:
        None

    Raises:
        None
    """
    (fleet, iface), raw = stored, _measured(6)
    col = fleet.collectors["east"].id
    fleet.telemetry().writer.write_batch(
        new_id(BatchId), [s.sample(s.device().id, iface, col, t, in_bps=v) for t, v in raw.items()]
    )
    _roll_up(fleet, iface, raw, NOW - 3 * 60 * MINUTE)  # the newest ones wait for their rollup
    start = NOW - timedelta(hours=hours) + 7 * MINUTE
    inbound = _graph(fleet, iface, start, NOW).series[0]

    inside = {t: v for t, v in raw.items() if start <= t < NOW}
    width = inbound.resolutions[0].bucket_seconds
    assert width is not None
    peaks = {max(at, int(start.timestamp())): max((v for v in vs if v is not None), default=None)
             for at, vs in _steps(inside, width).items()}  # fmt: skip
    shown = {int(p.t.timestamp()): p.high for p in inbound.points if p.high is not None}
    assert shown == pytest.approx({at: v for at, v in peaks.items() if v is not None}, rel=1e-6)
    assert all((p.high is None) == (p.value is None) for p in inbound.points)
    known = {at: [v for v in vs if v is not None] for at, vs in _steps(inside, width).items()}
    means = {max(at, int(start.timestamp())): sum(vs) / len(vs) for at, vs in known.items() if vs}
    drawn = {int(p.t.timestamp()): p.value for p in inbound.points if p.value is not None}
    assert drawn == pytest.approx(means, rel=1e-6)

    averages, whole = [], 0
    quarter = (int(start.timestamp()) // 900 + 1) * 900
    slots = _steps(raw, 900)
    while quarter + 900 <= int(NOW.timestamp()):
        whole += 1
        valid = [v for v in slots.get(quarter, []) if v is not None]
        averages += [sum(valid) / len(valid)] if valid else []
        quarter += 900
    rank = -(-95 * len(averages) // 100)
    assert inbound.p95 is not None
    assert inbound.p95.value == pytest.approx(sorted(averages)[rank - 1], rel=1e-6)
    assert (inbound.p95.measured, inbound.p95.quarter_hours) == (len(averages), whole)
    assert whole - len(averages) > 0  # the outage counts as not measured


def test_e72_under_20_measured_quarter_hours_there_is_no_line() -> None:
    """E.72, invariant 1: with 19 the p95 is the largest average, so the answer says why not.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    fleet, _, iface = physical_fleet()
    minutes(fleet, iface, range(19 * 15, 0, -1), in_bps=1e6, out_bps=2e6)
    empty = _graph(fleet, iface.id, NOW - 30 * DAY, NOW - 20 * DAY)
    assert [s.p95 and (s.p95.value, s.p95.measured) for s in empty.series] == [(None, 0)] * 2
    assert empty.series[0].p95 is not None
    assert str(empty.series[0].p95.reason).endswith("this window has none")
    few = _graph(fleet, iface.id, NOW - DAY, NOW)
    assert few.series[0].p95 is not None
    assert (few.series[0].p95.value, few.series[0].p95.measured) == (None, 19)
    assert few.series[0].p95.reason == (
        "the 95th percentile needs 20 measured quarter-hours (5 hours), and this window has 19"
    )
    assert [r.kind for r in few.references] == ["capacity"]
    minutes(fleet, iface, range(20 * 15, 19 * 15, -1), in_bps=5e6, out_bps=2e6)
    enough = _graph(fleet, iface.id, NOW - DAY, NOW)
    assert enough.series[0].p95 is not None
    assert (enough.series[0].p95.value, enough.series[0].p95.reason) == (1e6, None)
    assert [(r.kind, r.label) for r in enough.references] == [
        ("capacity", "Capacity 1 Gbit/s (ifHighSpeed)"),
        ("p95_in", "95th percentile in: 1 Mbit/s"),
        ("p95_out", "95th percentile out: 2 Mbit/s"),
    ]


def test_e72_the_use_graph_has_the_percent_and_the_others_have_none() -> None:
    """E.72, RATE-008: the same figure over the capacity; packets and errors have no such line.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    fleet, _, iface = physical_fleet()
    minutes(fleet, iface, range(600, 0, -1), in_bps=4e8, out_bps=2e8, in_pps=9.0, out_pps=9.0)
    use = _graph(fleet, iface.id, NOW - DAY, NOW, GraphKind.UTILIZATION)
    assert [(r.kind, r.value, r.label) for r in use.references] == [
        ("p95_in", 40.0, "95th percentile in: 40%"),
        ("p95_out", 20.0, "95th percentile out: 20%"),
    ]
    for kind in (GraphKind.PACKETS, GraphKind.ERRORS):
        other = _graph(fleet, iface.id, NOW - DAY, NOW, kind)
        assert (other.references, {s.p95 for s in other.series}) == ((), {None})


def test_e72_each_collector_has_its_own_figure() -> None:
    """E.72, MPOS-008: two collectors give two lines for each direction, each with its name.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    fleet, _, iface = physical_fleet(("east", "west"))
    minutes(fleet, iface, range(400, 0, -1), in_bps=1e6, out_bps=2e6)
    minutes(fleet, iface, range(400, 0, -1), position="west", in_bps=3e6, out_bps=4e6)
    lines = _graph(fleet, iface.id, NOW - DAY, NOW).references
    assert [(r.kind, r.label) for r in lines if r.kind.startswith("p95")] == [
        ("p95_in", "95th percentile in (east): 1 Mbit/s"),
        ("p95_out", "95th percentile out (east): 2 Mbit/s"),
        ("p95_in", "95th percentile in (west): 3 Mbit/s"),
        ("p95_out", "95th percentile out (west): 4 Mbit/s"),
    ]


def test_e72_a_quarter_hour_that_still_runs_does_not_count() -> None:
    """E.72, E.28: a range may end 5 minutes from now, and its last quarter-hour is not over.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    fleet, _, iface = physical_fleet()
    minutes(fleet, iface, range(700, 0, -1), in_bps=1e6)
    fleet.clock = ManualClock(NOW - 4 * MINUTE)  # 11:56, and the range ends at 12:00
    found = _graph(fleet, iface.id, NOW - timedelta(hours=10), NOW).series[0].p95
    assert found is not None
    assert (found.quarter_hours, found.measured) == (39, 39)


@pytest.mark.parametrize("grid", [False, True])
def test_e72_an_answer_for_several_interfaces_has_no_percentile(*, grid: bool) -> None:
    """E.72, E.52, E.60: small graphs, custom pages and the wall read what they read before.

    Args:
        grid: On the shared time grid.

    Returns:
        None

    Raises:
        None
    """
    fleet, _, iface = physical_fleet()
    minutes(fleet, iface, range(1400, 0, -1), in_bps=1e6)
    request = GraphRequest(TimeRange(RangePreset.H24))
    batch = history(fleet).sets.graphs([iface.id], GraphKind.TRAFFIC, request, grid=grid)
    assert [r.kind for r in batch.graphs[0].references] == ["capacity"]
    assert {s.p95 for s in batch.graphs[0].series} == {None}
    assert GRAPHS_PER_REQUEST > 1


@pytest.mark.parametrize(("value", "base", "text"), [
    (999.7e6, BITS, "1000 Mbit/s"), (412.4e6, BITS, "412 Mbit/s"), (0.0, BITS, "0 bit/s"),
    (41.23, PERCENT, "41.2%"), (0.0002, PERCENT, "under 0.001%"), (1234.0, PERCENT, "1234%"),
])  # fmt: skip
def test_e72_a_figure_never_has_an_exponent(value: float, base: str, text: str) -> None:
    """E.72, UI-010: three digits, no exponent, and a small value never reads as 0.

    Args:
        value: The figure.
        base: Its unit.
        text: The words.

    Returns:
        None

    Raises:
        None
    """
    assert si_text(value, base) == text


def test_e72_samples_without_a_value_do_not_count_as_measured() -> None:
    """E.72, RATE-004: a quarter-hour of invalid baselines has no average, and never a zero.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    fleet, _, iface = physical_fleet()
    minutes(fleet, iface, range(600, 30, -1), in_bps=1e6)
    minutes(fleet, iface, range(30, 0, -1), in_bps=None, out_bps=None,
            baseline_state=BaselineState.INVALIDATED, quality=RESET)  # fmt: skip
    found = _graph(fleet, iface.id, NOW - timedelta(hours=10), NOW).series[0].p95
    assert found is not None
    assert (found.value, found.measured, found.quarter_hours) == (1e6, 38, 40)


@pytest.mark.parametrize("preset", [RangePreset.D30, RangePreset.D90, RangePreset.D400])
def test_e72_a_burst_after_the_newest_rollup_is_the_peak_of_a_long_window(
    stored: tuple[Fleet, InterfaceId], preset: RangePreset
) -> None:
    """E.72 #5, #8: 25 minutes at 900 Mbit/s, 10 to 35 minutes after the newest rollup's end.

    Args:
        stored: The fleet and its port, on each store.
        preset: The range.

    Returns:
        None

    Raises:
        None
    """
    fleet, iface = stored
    raw: Samples = {NOW - m * MINUTE: 9e8 if 25 <= m < 50 else 1e8 for m in range(2 * 1440, 0, -1)}
    col = fleet.collectors["east"].id
    rows = [s.sample(s.device().id, iface, col, t, in_bps=v) for t, v in raw.items()]
    fleet.telemetry().writer.write_batch(new_id(BatchId), rows)
    _roll_up(fleet, iface, raw, NOW - 60 * MINUTE)
    request = GraphRequest(TimeRange(preset))
    for kind, highest in ((GraphKind.TRAFFIC, 9e8), (GraphKind.UTILIZATION, 90.0)):
        graph = history(fleet).interface_graph(iface, kind, request)
        assert graph is not None
        inbound = graph.series[0]
        assert max(p.high or 0.0 for p in inbound.points) == highest
        assert inbound.newest_at == NOW - MINUTE


@pytest.mark.parametrize(("interval", "due"), [(900, 672), (1800, 336), (3600, 168)])
def test_e72_a_device_polled_seldom_reads_100_percent(interval: int, due: int) -> None:
    """E.72 #9: a quarter-hour in which no poll was due is not missing.

    Args:
        interval: The poll interval in seconds.
        due: The quarter-hours of 7 days with a poll.

    Returns:
        None

    Raises:
        None
    """
    fleet, _, iface = physical_fleet()
    every = interval // 60
    minutes(fleet, iface, range(7 * 1440 - 3, 0, -every), in_bps=1e6)
    service = history(fleet, default_interval_s=interval)
    week = service.interface_graph(iface.id, request=GraphRequest(TimeRange(RangePreset.D7)))
    assert week is not None
    found = week.series[0].p95
    assert found is not None
    assert (found.value, found.measured, found.quarter_hours) == (1e6, due, due)
    short = service.interface_graph(iface.id, request=GraphRequest(TimeRange(RangePreset.H6)))
    assert short is not None
    why = short.series[0].p95
    assert why is not None
    if interval == 3600:
        assert (why.value, why.measured, why.quarter_hours) == (None, 6, 6)
        assert str(why.reason).endswith("this window has 6, with one poll every 60 minutes")


def test_e72_a_quiet_port_with_one_burst_keeps_the_digits_of_its_figure() -> None:
    """E.72 #11: the graph is in Gbit/s for the burst, and the figure has a unit of its own.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    fleet, _, iface = physical_fleet()
    minutes(fleet, iface, range(700, 0, -1), in_bps=lambda m: 1.2e9 if m == 90 else 2.34e6,
            out_bps=3.9e5)  # fmt: skip
    graph = _graph(fleet, iface.id, NOW - DAY, NOW)
    assert graph.unit.display == "Gbit/s"
    assert [s.p95 and s.p95.text for s in graph.series] == ["2.34 Mbit/s", "390 kbit/s"]
    assert [r.label for r in graph.references[1:]] == [
        "95th percentile in: 2.34 Mbit/s", "95th percentile out: 390 kbit/s"
    ]  # fmt: skip


def test_e72_a_window_that_has_not_begun_has_no_figure() -> None:
    """E.72, E.28: a range may begin and end within the 5 minutes that a clock may be ahead.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    fleet, _, iface = physical_fleet()
    found = _graph(fleet, iface.id, NOW + 2 * MINUTE, NOW + 4 * MINUTE).series[0].p95
    assert found is not None
    assert (found.value, found.measured, found.quarter_hours) == (None, 0, 0)
