"""The newest step of a graph: a poll that is not due yet is no gap (E.19, E.58 #19, UI-010).

A bucket begins at a round time and a poll does not, so the newest bucket of a long graph is
empty for a part of each minute. Each test sets the clock to a moment after the last sample.

Requirement and test IDs: STORE-012, UI-010, E.19 (gaps); invariants 1 and 2 (missing data is
never zero, and a collector that has stopped never looks current); E.10 (rollups run late).

Dependencies:
    pytest; tests.unit.query.history_testkit.

Example:
    $ uv run pytest tests/unit/query/test_history_newest.py
"""

from datetime import datetime, timedelta

import pytest

from tests.contract import contract_samples as samples
from tests.unit.query.history_testkit import UTC_SETTINGS, physical_fleet
from tests.unit.query.query_testkit import NOW, Fleet
from vakr.domain.enums import IcmpState
from vakr.domain.ids import InterfaceId
from vakr.domain.rollups import ROLLUP_BUCKET_SECONDS
from vakr.domain.series import Metric
from vakr.domain.state import RollupBucket
from vakr.ports.clock import ManualClock
from vakr.query.history import HistoryQueries
from vakr.query.history_limits import RangePreset
from vakr.query.history_requests import GraphKind, GraphRequest, TimeRange
from vakr.query.history_views import MarkerKind, SeriesView

ROUND = NOW.replace(hour=12, minute=0, second=0, microsecond=0)
"""A bucket of every width up to 12 h begins here."""

RANGES = {
    "1h, each poll": GraphRequest(TimeRange(RangePreset.H1)),
    "24h, 2 min": GraphRequest(TimeRange(RangePreset.H24)),
    "24h of a row, 15 min": GraphRequest(TimeRange(RangePreset.H24), max_points=120),
    "7d, 10 min": GraphRequest(TimeRange(RangePreset.D7)),
    "30d, 1 h": GraphRequest(TimeRange(RangePreset.D30)),
}


def _s(seconds: float) -> timedelta:
    """Return a number of seconds as a time span.

    Args:
        seconds: The seconds.

    Returns:
        timedelta: The span.

    Raises:
        None
    """
    return timedelta(seconds=seconds)


def _polls(last: datetime, count: int = 10) -> tuple[Fleet, InterfaceId]:
    """Store one sample a minute, the newest one at ``last``.

    Args:
        last: Time of the newest sample.
        count: How many samples.

    Returns:
        tuple: The fleet and its interface.

    Raises:
        None
    """
    fleet, device, iface = physical_fleet()
    col = fleet.collectors["east"].id
    fleet.write(*(samples.sample(device.id, iface.id, col, last - _s(60 * n), in_bps=5e6)
                  for n in range(count)))  # fmt: skip
    return fleet, iface.id


def _inbound(fleet: Fleet, iface: InterfaceId, now: datetime, request: GraphRequest) -> SeriesView:
    """Read the inbound traffic at a set time.

    Args:
        fleet: The fleet.
        iface: The interface.
        now: The clock.
        request: The range.

    Returns:
        SeriesView: The series.

    Raises:
        None
    """
    service = HistoryQueries(fleet.uow, fleet.telemetry, UTC_SETTINGS, ManualClock(now))
    graph = service.interface_graph(iface, GraphKind.TRAFFIC, request)
    assert graph is not None
    assert graph.window.end == now
    return graph.series[0]


def _gaps_to(series: SeriesView, moment: datetime) -> list[datetime]:
    """Return where each gap begins that lasts until a moment.

    Args:
        series: The series.
        moment: The moment.

    Returns:
        list[datetime]: The starts.

    Raises:
        None
    """
    return [m.start for m in series.markers if m.kind is MarkerKind.GAP and m.end == moment]


@pytest.mark.parametrize("ago", [5, 35, 59])
@pytest.mark.parametrize("name", RANGES)
def test_e19_a_poll_that_is_not_due_yet_is_no_gap(name: str, ago: int) -> None:
    """E.19, UI-010: 5, 35 and 59 s after a sample no graph has a gap at its right edge.

    Args:
        name: The range.
        ago: Seconds since the newest sample.

    Returns:
        None

    Raises:
        None
    """
    for phase in (0, 1, 4, 30, 58, 89):  # seconds since a new bucket began
        now = ROUND + _s(phase)
        series = _inbound(*_polls(now - _s(ago)), now, RANGES[name])
        assert _gaps_to(series, now) == [], phase
        assert series.points[-1].value == 5e6, phase
        assert (series.newest_at, series.interval_seconds) == (now - _s(ago), 60)


@pytest.mark.parametrize("name", RANGES)
def test_e19_a_collector_that_stopped_leaves_a_gap_and_the_time_of_its_last_value(
    name: str,
) -> None:
    """E.19, invariant 2: after 1.5 intervals the edge is a gap, at the same moment in each range.

    Args:
        name: The range.

    Returns:
        None

    Raises:
        None
    """
    last = ROUND - _s(1)
    fleet, iface = _polls(last)
    for ago, gap in ((90, False), (91, True), (1_800, True)):
        series = _inbound(fleet, iface, last + _s(ago), RANGES[name])
        assert bool(_gaps_to(series, last + _s(ago))) is gap, ago
        assert series.newest_at == last
        assert 0.0 not in [p.value for p in series.points]
    if name != "1h, each poll":
        assert series.points[-1].value is None
        assert _gaps_to(series, last + _s(1_800)) == [ROUND]


def test_e19_a_window_that_begins_right_after_a_poll_has_no_gap_there() -> None:
    """E.19: the same rule holds at the left edge, and an outage there stays a gap.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    start = ROUND + _s(119)  # one second before the next bucket of 2 min
    now = start + timedelta(days=1)
    for first, gap in ((40, False), (90, False), (200, True)):
        fleet, iface = _polls(start + _s(first + 540))
        series = _inbound(fleet, iface, now, RANGES["24h, 2 min"])
        at_edge = [m for m in series.markers if m.start == start and m.kind is MarkerKind.GAP]
        assert bool(at_edge) is gap, first
        assert (series.points[0].value is None) is gap


def _rolled_hours(fleet: Fleet, iface: InterfaceId, buckets: int) -> None:
    """Store rollups for the time before ``ROUND``.

    Args:
        fleet: The fleet.
        iface: The interface.
        buckets: How many quarter-hours.

    Returns:
        None

    Raises:
        None
    """
    col, width = fleet.collectors["east"].id, _s(ROLLUP_BUCKET_SECONDS)
    fleet.telemetry().rollups.write([
        RollupBucket(iface, col, Metric.IN_BPS, ROUND - n * width, ROLLUP_BUCKET_SECONDS,
                     15, 15, 15, minimum=1.0, mean=2.0, p95=3.0, maximum=4.0)
        for n in range(1, buckets + 1)
    ])  # fmt: skip


@pytest.mark.parametrize("late", [20, 60, 91])
def test_e19_e72_the_samples_after_the_newest_rollup_reach_the_end(late: int) -> None:
    """E.19, E.72: a 90-day graph ends with the newest sample, and a silent collector shows at once.

    Args:
        late: Minutes since the end of the newest rollup.

    Returns:
        None

    Raises:
        None
    """
    now = ROUND + _s(60 * late + 40)
    fleet, iface = _polls(now - _s(40), late + 1)
    _rolled_hours(fleet, iface, 8)
    series = _inbound(fleet, iface, now, GraphRequest(TimeRange(RangePreset.D90)))
    assert _gaps_to(series, now) == []
    assert series.points[-1].value == 5e6
    assert (series.newest_at, series.interval_seconds) == (now - _s(40), 60)
    silent, _, port = physical_fleet()
    _rolled_hours(silent, port.id, 8)
    series = _inbound(silent, port.id, now, GraphRequest(TimeRange(RangePreset.D90)))
    assert _gaps_to(series, now) != []
    assert series.newest_at == ROUND


@pytest.mark.parametrize("hours", [10, 40 * 24])
def test_e19_e72_a_rollup_that_the_window_cuts_leaves_no_gap(hours: int) -> None:
    """E.19, E.72: without samples, a part of one quarter-hour at an end is no outage.

    Args:
        hours: The length of the window: one point for each poll or rollup, or steps.

    Returns:
        None

    Raises:
        None
    """
    fleet, _, iface = physical_fleet()
    _rolled_hours(fleet, iface.id, 41 * 96)
    fleet.tele.horizon = ROUND
    end = ROUND - _s(3600 + 420)
    window = TimeRange(None, end - timedelta(hours=hours), end)
    service = HistoryQueries(fleet.uow, fleet.telemetry, UTC_SETTINGS, ManualClock(ROUND))
    graph = service.interface_graph(iface.id, GraphKind.TRAFFIC, GraphRequest(window))
    assert graph is not None
    assert [m for m in graph.series[0].markers if m.kind is MarkerKind.GAP] == []
    assert graph.series[0].gaps == 0


@pytest.mark.parametrize("preset", [RangePreset.H1, RangePreset.H24])
def test_invariant2_a_poll_without_an_answer_is_a_sample(preset: RangePreset) -> None:
    """Invariant 2, ICMP-005: the delay keeps its empty end, and says when it was last measured.

    Args:
        preset: The range.

    Returns:
        None

    Raises:
        None
    """
    fleet, device, _ = physical_fleet()
    col, now = fleet.collectors["east"].id, ROUND + _s(30)
    last = now - _s(5)
    silent = {"rtts_us": (None,) * 5, "state": IcmpState.UNREACHABLE, "min_rtt_us": None,
              "avg_rtt_us": None, "median_rtt_us": None, "max_rtt_us": None,
              "jitter_us": None}  # fmt: skip
    fleet.write(*(samples.icmp(device.id, col, last - _s(60 * n), **(silent if n < 4 else {}))
                  for n in range(10)))  # fmt: skip
    service = HistoryQueries(fleet.uow, fleet.telemetry, UTC_SETTINGS, ManualClock(now))
    view = service.device_latency(device.id, GraphRequest(TimeRange(preset)))
    assert view is not None
    median, loss = view.positions[0].median, view.positions[0].loss
    assert (median.points[-1].value, loss.points[-1].value) == (None, 100.0)
    assert (median.newest_at, loss.newest_at) == (last - _s(240), last)


def test_ui010_a_series_without_a_value_has_no_newest_time() -> None:
    """UI-010: nothing measured is no time, and the whole window is one gap.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    fleet, _, iface = physical_fleet()
    for request in RANGES.values():
        series = _inbound(fleet, iface.id, ROUND, request)
        assert series.newest_at is None
        assert [(m.kind, m.start) for m in series.markers] == [
            (MarkerKind.GAP, ROUND - (request.range.resolve(ROUND)[0].duration))
        ]
