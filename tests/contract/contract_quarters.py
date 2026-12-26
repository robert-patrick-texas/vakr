"""The averages of the quarter-hours behind the 95th percentile of a window (E.72, RET-004, 10.6).

Subclass ``QuarterAveragesContract`` in an adapter's test module; its ``conftest.py``
supplies ``telemetry_factory``. Every backend must give the same quarter-hours and the
same averages: each whole one once, from its rollup or else from its valid samples, on
both sides of the native horizon, and for one collector alone (DB-004, DB-006, MPOS-008).
Values are chosen so that the averages are exact in every store.

Dependencies:
    pytest; tests.contract.contract_samples; vakr.ports.telemetry.history.

Example:
    $ uv run pytest tests/contract -k Quarter
"""

from datetime import timedelta
from uuid import UUID

from tests.contract import contract_samples as s
from tests.contract.contract_telemetry_history import BUCKET, HOUR, history
from vakr.domain.enums import SeriesSource
from vakr.domain.ids import BatchId, CollectorId, InterfaceId, new_id
from vakr.domain.rollups import ROLLUP_BUCKET_SECONDS
from vakr.domain.series import Metric, SeriesResolution, TimeWindow
from vakr.domain.state import RollupBucket
from vakr.ports.telemetry import TelemetryBackend, TelemetryBackendFactory

FIRST = int(s.T0.timestamp()) // 900
"""The number of the quarter-hour that starts at ``T0``."""


def _rolled(iface: InterfaceId, col: CollectorId, k: int, mean: float | None) -> RollupBucket:
    """Build the inbound rollup of quarter-hour ``k`` after ``T0``.

    Args:
        iface: Interface.
        col: Collector.
        k: Quarter-hour.
        mean: Its mean; ``None`` for a rollup of samples without a value.

    Returns:
        RollupBucket: The bucket.

    Raises:
        None
    """
    valid = 0 if mean is None else 15
    return RollupBucket(iface, col, Metric.IN_BPS, s.T0 + k * BUCKET, ROLLUP_BUCKET_SECONDS, 15, 15,
                        valid, minimum=mean, mean=mean, p95=mean, maximum=mean)  # fmt: skip


def _write(
    backend: TelemetryBackend, iface: InterfaceId, col: CollectorId,
    values: dict[int, float | None],
) -> None:  # fmt: skip
    """Store one inbound sample for each minute after ``T0``.

    Args:
        backend: The backend.
        iface: Interface.
        col: Collector.
        values: The value of each minute.

    Returns:
        None

    Raises:
        None
    """
    dev = s.device().id
    rows = [s.sample(dev, iface, col, s.T0 + m * s.MINUTE, in_bps=v) for m, v in values.items()]
    backend.writer.write_batch(new_id(BatchId), rows)


def _quarters(
    backend: TelemetryBackend, iface: UUID, col: CollectorId, window: TimeWindow,
    source: SeriesSource | None = None,
) -> dict[int, float]:  # fmt: skip
    """Read the averages, numbered from the quarter-hour of ``T0``.

    Args:
        backend: The backend.
        iface: Interface.
        col: Collector.
        window: The window.
        source: The source of the graph's own points.

    Returns:
        dict[int, float]: Average by quarter-hour. Each number came once, in ascending order.

    Raises:
        None
    """
    series = history(backend).downsampled_series(
        iface, col, Metric.IN_BPS, window, source=source, quarters=True
    )
    assert series.quarters is not None
    numbers = [n for n, _ in series.quarters]
    assert numbers == sorted(set(numbers))
    return {n - FIRST: average for n, average in series.quarters}


class QuarterAveragesContract:
    """E.72: one average for each whole quarter-hour that was measured."""

    def test_e72_whole_quarter_hours_from_their_rollup_or_their_samples(
        self, telemetry_factory: TelemetryBackendFactory
    ) -> None:
        """E.72, STORE-012: a stored rollup counts, else the valid samples; never a zero.

        Args:
            telemetry_factory: Opens views of one telemetry store.

        Returns:
            None

        Raises:
            None
        """
        backend, iface, col = telemetry_factory(), new_id(InterfaceId), new_id(CollectorId)
        # Quarter-hour 6 has samples without a value, and 7 has no sample at all.
        minutes = {m: None if m // 15 == 6 else float(m // 15) for m in range(150) if m // 15 != 7}
        minutes |= dict.fromkeys(range(75, 80)) | {80: 30.0}  # nine 5.0 and one 30.0
        _write(backend, iface, col, minutes)
        cut = TimeWindow(s.T0 + 5 * s.MINUTE, s.T0 + 145 * s.MINUTE)  # cuts 0 and 9
        expected = {1: 1.0, 2: 2.0, 3: 3.0, 4: 4.0, 5: 7.5, 8: 8.0}
        assert _quarters(backend, iface, col, cut) == expected
        if backend.capabilities.rollups:
            backend.rollups.write([_rolled(iface, col, k, 100.0 + k) for k in (0, 1, 2, 9)])
            # 3 has no rollup, and those of 4 and 5 stand between the samples that are read.
            backend.rollups.write([_rolled(iface, col, 4, None), _rolled(iface, col, 5, 105.0)])
            expected = {1: 101.0, 2: 102.0, 3: 3.0, 5: 105.0, 8: 8.0}
            assert _quarters(backend, iface, col, cut) == expected
        plain = history(backend).downsampled_series(iface, col, Metric.IN_BPS, cut)
        assert plain.quarters is None
        short = TimeWindow(s.T0 + s.MINUTE, s.T0 + 29 * s.MINUTE)
        assert _quarters(backend, iface, col, short) == {}

    def test_e72_no_quarter_hour_twice_or_lost_at_the_native_horizon(
        self, telemetry_factory: TelemetryBackendFactory
    ) -> None:
        """E.72, DB-006: rollups before the horizon, samples after it, whatever the graph reads.

        Args:
            telemetry_factory: Opens views of one telemetry store.

        Returns:
            None

        Raises:
            None
        """
        backend, iface, col = telemetry_factory(), new_id(InterfaceId), new_id(CollectorId)
        if not backend.capabilities.rollups:
            return  # one source, so there is no such edge
        _write(backend, iface, col, {m: float(m // 15) for m in range(240)})
        # Quarter-hour 5 is after the horizon, and its rollup is late.
        backend.rollups.write([_rolled(iface, col, k, float(k)) for k in range(8) if k != 5])
        backend.retention.apply(s.T0 + HOUR + backend.retention.policy.native)
        assert backend.retention.native_horizon() == s.T0 + HOUR
        window = TimeWindow(s.T0, s.T0 + timedelta(hours=4))
        for source in (None, SeriesSource.ROLLUP, SeriesSource.NATIVE):
            found = _quarters(backend, iface, col, window, source)
            assert found == {k: float(k) for k in range(16)}, source

    def test_e72_the_averages_of_one_collector_alone(
        self, telemetry_factory: TelemetryBackendFactory
    ) -> None:
        """E.72, MPOS-008: another collector's samples and rollups never count.

        Args:
            telemetry_factory: Opens views of one telemetry store.

        Returns:
            None

        Raises:
            None
        """
        backend, iface = telemetry_factory(), new_id(InterfaceId)
        east, west = new_id(CollectorId), new_id(CollectorId)
        _write(backend, iface, east, dict.fromkeys(range(30), 2.0))
        _write(backend, iface, west, dict.fromkeys(range(15), 9.0))
        if backend.capabilities.rollups:
            backend.rollups.write([_rolled(iface, west, 0, 9.0)])
        window = TimeWindow(s.T0, s.T0 + HOUR)
        assert _quarters(backend, iface, east, window) == {0: 2.0, 1: 2.0}
        assert _quarters(backend, iface, west, window) == {0: 9.0}
        assert _quarters(backend, new_id(InterfaceId), east, window) == {}

    def test_e72_samples_follow_the_newest_rollup_in_the_same_steps(
        self, telemetry_factory: TelemetryBackendFactory
    ) -> None:
        """E.72, STATE-005: a step with both parts weighs all samples, and has the peak of both.

        Args:
            telemetry_factory: Opens views of one telemetry store.

        Returns:
            None

        Raises:
            None
        """
        backend, iface, col = telemetry_factory(), new_id(InterfaceId), new_id(CollectorId)
        window = TimeWindow(s.T0, s.T0 + 10 * BUCKET)
        if not backend.capabilities.rollups:
            return
        # Rollups to 1:30, but the one of 0:30 is late. The samples of 1:35 have the peak of all.
        _write(backend, iface, col, {m: 90.0 if m == 95 else 4.0 for m in range(150)})
        backend.rollups.write([_rolled(iface, col, k, 1.0) for k in (0, 1, 3, 4, 5)])
        series = history(backend).downsampled_series(
            iface, col, Metric.IN_BPS, window, max_points=5, source=SeriesSource.ROLLUP
        )
        frontier = s.T0 + 6 * BUCKET
        assert series.resolutions == (
            SeriesResolution(SeriesSource.ROLLUP, s.T0, frontier, 3600),
            SeriesResolution(SeriesSource.NATIVE, frontier, window.end, 3600),
        )
        assert [p.timestamp for p in series.points] == [s.T0, s.T0 + HOUR, s.T0 + 2 * HOUR]
        assert [p.value for p in series.points] == [
            (45 * 1.0 + 15 * 4.0) / 60, (30 * 1.0 + 29 * 4.0 + 90.0) / 60, 4.0,
        ]  # fmt: skip
        assert [(p.minimum, p.maximum) for p in series.points] == [(1, 4), (1, 90), (4, 4)]
        assert series.last_value_at == s.T0 + 149 * s.MINUTE

    def test_e72_no_rollup_counts_that_the_window_cuts(
        self, telemetry_factory: TelemetryBackendFactory
    ) -> None:
        """E.72: no peak and no average comes from outside the window; expired samples leave a gap.

        Args:
            telemetry_factory: Opens views of one telemetry store.

        Returns:
            None

        Raises:
            None
        """
        backend, iface, col = telemetry_factory(), new_id(InterfaceId), new_id(CollectorId)
        if not backend.capabilities.rollups:
            return
        # The window is 0:05 to 1:05. Both rollups that it cuts have a burst outside it.
        values: dict[int, float | None] = {m: 900.0 if m in (2, 72) else 1.0 for m in range(90)}
        _write(backend, iface, col, values)
        backend.rollups.write([_rolled(iface, col, k, 1.0) for k in (1, 2, 3, 5)])
        backend.rollups.write([_rolled(iface, col, k, 900.0) for k in (0, 4)])
        window = TimeWindow(s.T0 + 5 * s.MINUTE, s.T0 + 65 * s.MINUTE)

        def read() -> list[float | None]:
            """Read the highest value of each quarter-hour, with the rollups first.

            Args:
                None

            Returns:
                list[float | None]: The peaks.

            Raises:
                None
            """
            found = history(backend).downsampled_series(
                iface, col, Metric.IN_BPS, window, source=SeriesSource.ROLLUP
            )
            return [p.maximum for p in found.points]

        assert read() == [1.0] * 5
        backend.retention.apply(s.T0 + 6 * BUCKET + backend.retention.policy.native)
        assert backend.retention.native_horizon() == s.T0 + 6 * BUCKET
        assert read() == [None, 1.0, 1.0, 1.0, None]
        raw = backend.query.interface_series(iface, col, Metric.IN_BPS, window)
        assert [(p.timestamp, p.maximum) for p in raw.points] == [
            (s.T0 + k * BUCKET, 1.0) for k in (1, 2, 3)
        ]
