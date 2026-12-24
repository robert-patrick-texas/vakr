"""The usual latency and the volume read the same on every backend (E.60, DB-004, MPOS-008).

Subclass ``UsualContract`` and ``VolumesContract`` in an adapter's test module;
the adapter's ``conftest.py`` supplies ``telemetry_factory``.

Dependencies:
    pytest, contract_samples.

Example:
    >>> UsualContract.__name__, VolumesContract.__name__
    ('UsualContract', 'VolumesContract')
"""

from collections.abc import Iterator
from datetime import datetime, timedelta
from typing import cast
from uuid import UUID

import pytest

from tests.contract import contract_samples as s
from vakr.domain.enums import CounterFamily, IcmpState
from vakr.domain.errors import ValidationError
from vakr.domain.ids import BatchId, CollectorId, DeviceId, InterfaceId, new_id
from vakr.domain.series import Metric, TimeWindow
from vakr.domain.state import RollupBucket
from vakr.ports.telemetry import TelemetryBackend, TelemetryBackendFactory
from vakr.ports.telemetry.usual import MAX_USUAL_DEVICES, UsualBackend, UsualFigure
from vakr.ports.telemetry.volumes import VolumeBackend

STEP = timedelta(minutes=15)
NOW = s.T0 + timedelta(days=20)
NO_REPLY = {"rtts_us": (None,) * 5, "state": IcmpState.UNREACHABLE,
            **dict.fromkeys(("min_rtt_us", "avg_rtt_us", "median_rtt_us", "max_rtt_us",
                             "jitter_us"))}  # fmt: skip


def bucket(subject: UUID, collector: UUID, metric: Metric, at: datetime, value: float | None,
           *, valid: int = 15) -> RollupBucket:  # fmt: skip
    """Build a 15-minute bucket.

    Args:
        subject: Device or interface.
        collector: The collector.
        metric: The metric.
        at: Start of the bucket.
        value: Every aggregate, or ``None`` for a bucket without a value.
        valid: Samples with a value.

    Returns:
        RollupBucket: The bucket.

    Raises:
        None
    """
    return RollupBucket(subject, CollectorId(collector), metric, at, 900, 15, 15,
                        0 if value is None else valid, value, value, value, value)  # fmt: skip


def with_rollups(factory: TelemetryBackendFactory) -> TelemetryBackend:
    """Open a view of a store that keeps rollups, or skip the test.

    Args:
        factory: Opens views of one store.

    Returns:
        TelemetryBackend: The view.

    Raises:
        None
    """
    backend = factory()
    if not backend.capabilities.rollups:
        pytest.skip("E.60 #9 not applicable: this backend declares rollups=False")
    return backend


def pings(device: UUID, collector: UUID, delay: float, jitter: float, first: datetime, count: int
          ) -> Iterator[RollupBucket]:  # fmt: skip
    """Yield the delay and the jitter of consecutive steps.

    Args:
        device: The device.
        collector: The collector.
        delay: Each step's delay.
        jitter: Each step's jitter.
        first: Start of the first step.
        count: Steps.

    Returns:
        Iterator[RollupBucket]: Two buckets for each step.

    Raises:
        None
    """
    for n in range(count):
        at = first + n * STEP
        yield bucket(device, collector, Metric.RTT_MEDIAN_US, at, delay)
        yield bucket(device, collector, Metric.JITTER_US, at, jitter)


class UsualContract:
    """``UsualLatency`` for any ``TelemetryBackend``."""

    def test_e60_1_the_median_of_14_days_for_each_collector(
        self, telemetry_factory: TelemetryBackendFactory
    ) -> None:
        """E.60 #1, #2, #9, MPOS-008: 14 days, per collector; too few steps say how many.

        Args:
            telemetry_factory: Opens views of one store.

        Returns:
            None

        Raises:
            None
        """
        dev, fresh, gone, hourly = (s.device().id for _ in range(4))
        east, west = new_id(CollectorId), new_id(CollectorId)
        backend = cast(UsualBackend, with_rollups(telemetry_factory))
        old = NOW - timedelta(days=15)
        backend.rollups.write([
            *pings(dev, east, 90_000.0, 9_000.0, old, 90),  # before the window
            *pings(dev, east, 33_000.0, 1_000.0, NOW - timedelta(days=13), 200),
            *pings(dev, east, 38_000.0, 2_000.0, NOW - timedelta(days=6), 199),
            *pings(dev, west, 70_000.0, 500.0, NOW - timedelta(days=5), 300),
            bucket(dev, west, Metric.RTT_MEDIAN_US, NOW - timedelta(days=1), None),
            *pings(fresh, east, 5_000.0, 100.0, NOW - timedelta(days=2), 192),
            *pings(gone, east, 5_000.0, 100.0, old, 90),
            *(b for n in range(80) for b in  # polled once an hour: 80 readings are 3 days
              pings(hourly, east, 7_000.0, 100.0, NOW - timedelta(hours=80 - n), 1)),
        ])  # fmt: skip
        assert backend.usual.figures(east, [dev]) == {}
        while backend.usual.refresh(NOW, older_than=NOW, limit=2) == 2:
            pass
        found = backend.usual.figures(east, [dev, fresh, gone, s.device().id])
        assert found[dev] == UsualFigure(33_000.0, 1_000.0, 399, NOW)
        assert found[fresh] == UsualFigure(None, None, 192, NOW)
        assert found[gone] == UsualFigure(None, None, 0, NOW)
        assert len(found) == 3
        assert backend.usual.figures(east, [hourly])[hourly] == UsualFigure(7_000.0, 100.0, 80, NOW)
        assert backend.usual.figures(west, [dev])[dev] == UsualFigure(70_000.0, 500.0, 300, NOW)
        assert backend.usual.figures(new_id(CollectorId), [dev]) == {}

    def test_e60_9_a_pass_takes_the_oldest_figures_and_no_fresh_one(
        self, telemetry_factory: TelemetryBackendFactory
    ) -> None:
        """E.60 #9: a figure without a row first, then the oldest; a fresh one is left alone.

        Args:
            telemetry_factory: Opens views of one store.

        Returns:
            None

        Raises:
            None
        """
        first, second, col = s.device().id, s.device().id, new_id(CollectorId)
        backend = cast(UsualBackend, with_rollups(telemetry_factory))
        early, late = NOW - timedelta(hours=2), NOW - timedelta(hours=1)
        backend.rollups.write(list(pings(first, col, 5_000.0, 100.0, early - STEP * 4, 1)))
        assert backend.usual.refresh(early, older_than=early, limit=9) == 1
        backend.rollups.write(list(pings(second, col, 5_000.0, 100.0, early, 1)))
        assert backend.usual.refresh(late, older_than=late, limit=1) == 1
        ages = {d: f.computed_at for d, f in backend.usual.figures(col, [first, second]).items()}
        assert ages == {first: early, second: late}
        assert backend.usual.refresh(NOW, older_than=late, limit=9) == 1
        ages = {d: f.computed_at for d, f in backend.usual.figures(col, [first, second]).items()}
        assert ages == {first: NOW, second: late}

    def test_e60_6_ranges_and_paths_come_from_the_native_results(
        self, telemetry_factory: TelemetryBackendFactory
    ) -> None:
        """E.60 #6: lowest and highest of answered polls; steps of 15 minutes with their gaps.

        Args:
            telemetry_factory: Opens views of one store.

        Returns:
            None

        Raises:
            None
        """
        dev, silent, col = s.device().id, s.device().id, new_id(CollectorId)

        def at(minutes: float) -> datetime:
            """Return a time some minutes after the start.

            Args:
                minutes: Minutes.

            Returns:
                datetime: The time.

            Raises:
                None
            """
            return s.T0 + timedelta(minutes=minutes)

        found = [s.icmp(dev, col, at(m), median_rtt_us=v) for m, v in
                 ((1, 900), (5, 1_100), (31, 1_050), (44, 950), (61, 1_000))]  # fmt: skip
        lost = [s.icmp(d, col, at(20), **NO_REPLY) for d in (dev, silent)]
        other = s.icmp(dev, new_id(CollectorId), at(2), median_rtt_us=1_099)
        telemetry_factory().writer.write_batch(new_id(BatchId), [*found, *lost, other])
        port = cast(UsualBackend, telemetry_factory()).usual
        hour = TimeWindow(s.T0, at(60))
        assert port.extremes(col, [dev, silent], hour) == {dev: (900.0, 1_100.0)}
        assert port.extremes(col, [dev], TimeWindow(at(30), at(90))) == {dev: (950.0, 1_050.0)}
        paths = port.paths(col, [dev, silent], TimeWindow(s.T0, at(50)))
        assert set(paths) == {dev}
        assert [(p.at, p.delay_us) for p in paths[dev]] == [
            (at(0), 1_000.0), (at(15), None), (at(30), 1_000.0), (at(45), None)]  # fmt: skip
        assert [(p.first, p.last) for p in paths[dev]] == [
            (at(1), at(5)), (None, None), (at(31), at(44)), (None, None)]  # fmt: skip
        assert port.paths(new_id(CollectorId), [dev], hour) == {}

    def test_e60_3_the_last_readings_of_each_device(
        self, telemetry_factory: TelemetryBackendFactory
    ) -> None:
        """E.60 #3, MPOS-008: the newest first, from a time on; a poll without an answer is none.

        Args:
            telemetry_factory: Opens views of one store.

        Returns:
            None

        Raises:
            None
        """
        dev, late, silent = (s.device().id for _ in range(3))
        col, other = new_id(CollectorId), new_id(CollectorId)
        polls = [s.icmp(dev, col, s.T0 + n * s.MINUTE, median_rtt_us=1_000 + n, jitter_us=n)
                 for n in range(6)]  # fmt: skip
        polls += [s.icmp(dev, col, s.T0 + 6 * s.MINUTE, **NO_REPLY),
                  s.icmp(dev, other, s.T0 + 5 * s.MINUTE, median_rtt_us=1_099),
                  s.icmp(late, col, s.T0, median_rtt_us=1_050, jitter_us=None),
                  s.icmp(late, col, s.T0 + 5 * s.MINUTE, median_rtt_us=1_055, jitter_us=5),
                  s.icmp(silent, col, s.T0, median_rtt_us=1_060)]  # fmt: skip
        telemetry_factory().writer.write_batch(new_id(BatchId), polls)
        port = cast(UsualBackend, telemetry_factory()).usual
        since = {dev: s.T0, late: s.T0, silent: s.T0 + s.MINUTE, s.device().id: s.T0}
        found = port.recent(col, since, most=3)
        assert [(p.at, p.delay_us, p.jitter_us) for p in found[dev]] == [
            (s.T0 + n * s.MINUTE, 1_000 + n, n) for n in (5, 4, 3)]  # fmt: skip
        assert [(p.delay_us, p.jitter_us) for p in found[late]] == [(1_055, 5), (1_050, None)]
        assert set(found) == {dev, late}
        assert len(port.recent(col, {dev: s.T0 + 4 * s.MINUTE}, most=3)[dev]) == 2
        assert port.recent(new_id(CollectorId), since, most=3) == {}

    def test_e60_a_read_names_a_bounded_number_of_devices(
        self, telemetry_factory: TelemetryBackendFactory
    ) -> None:
        """SEC-019: more devices than one list holds are refused.

        Args:
            telemetry_factory: Opens views of one store.

        Returns:
            None

        Raises:
            None
        """
        port = cast(UsualBackend, telemetry_factory()).usual
        many = [DeviceId(UUID(int=n)) for n in range(MAX_USUAL_DEVICES + 1)]
        window = TimeWindow(s.T0, NOW)
        for read in (lambda: port.figures(new_id(CollectorId), many),
                     lambda: port.recent(new_id(CollectorId), dict.fromkeys(many, s.T0), most=3),
                     lambda: port.extremes(new_id(CollectorId), many, window),
                     lambda: port.paths(new_id(CollectorId), many, window)):  # fmt: skip
            with pytest.raises(ValidationError):
                read()


class VolumesContract:
    """``VolumeQuery`` for any ``TelemetryBackend``."""

    def test_e60_13_octets_are_exact_over_resets_and_gaps(
        self, telemetry_factory: TelemetryBackendFactory
    ) -> None:
        """E.60 #13, RATE-004: counters' differences, each direction apart; a gap adds no time.

        Args:
            telemetry_factory: Opens views of one store.

        Returns:
            None

        Raises:
            None
        """
        dev, col = s.device().id, new_id(CollectorId)
        port, idle, narrow = (new_id(InterfaceId) for _ in range(3))
        minute = 60_000_000
        base, grown = (1 << 63) + 5, 4_499_999_999_987  # above SQLite's signed range
        none = {"in_bps": None, "out_bps": None, "sample_elapsed_us": None}

        def at(minutes: int) -> datetime:
            """Return a time some minutes after the start.

            Args:
                minutes: Minutes.

            Returns:
                datetime: The time.

            Raises:
                None
            """
            return s.T0 + timedelta(minutes=minutes)

        rows = [
            s.sample(dev, port, col, at(-1), in_octets=base, out_octets=0, in_bps=8.0,
                     out_bps=8.0),
            s.sample(dev, port, col, at(1), in_octets=base + grown, out_octets=750,
                     in_bps=grown * 8 / 120, out_bps=50.0, sample_elapsed_us=2 * minute),
            s.sample(dev, port, col, at(9), in_octets=100, out_octets=100, **none),  # a reset
            s.sample(dev, port, col, at(10), in_octets=1_600, out_octets=None, in_bps=200.0,
                     out_bps=None),
            s.sample(dev, port, new_id(CollectorId), at(10)),
            s.sample(dev, narrow, col, at(1), in_octets=(1 << 32) - 1_000, out_octets=0, **none,
                     counter_family=CounterFamily.LEGACY32),
            s.sample(dev, narrow, col, at(2), in_octets=2_000, out_octets=0, in_bps=400.0,
                     out_bps=0.0, counter_family=CounterFamily.LEGACY32),
        ]  # fmt: skip
        telemetry_factory().writer.write_batch(new_id(BatchId), rows)
        backend = cast(VolumeBackend, telemetry_factory())
        found = backend.volumes.volumes(col, [port, idle, narrow], TimeWindow(at(0), at(60)))
        assert (found[port].inbound.octets, found[port].inbound.measured_us) == (
            grown + 1_500, 3 * minute)  # fmt: skip
        assert (found[port].outbound.octets, found[port].outbound.seconds) == (750, 120.0)
        assert (found[idle].inbound.octets, found[idle].inbound.measured_us) == (0, 0)
        assert (found[narrow].inbound.octets, found[narrow].outbound.octets) == (3_000, 0)
        assert found[narrow].outbound.measured_us == minute  # 0 octets, and it was measured
        stranger = backend.volumes.volumes(new_id(CollectorId), [port], TimeWindow(at(0), at(60)))
        assert stranger[port].inbound.measured_us == 0
        assert backend.volumes.exact_from() is None

    def test_e60_14_older_octets_come_from_the_summaries(
        self, telemetry_factory: TelemetryBackendFactory
    ) -> None:
        """E.60 #14: before the native horizon, the mean rate over the share that was measured.

        Args:
            telemetry_factory: Opens views of one store.

        Returns:
            None

        Raises:
            None
        """
        dev, iface, col = s.device().id, new_id(InterfaceId), new_id(CollectorId)
        backend = with_rollups(telemetry_factory)
        end = s.T0 + timedelta(days=40)
        minute = 60_000_000
        backend.writer.write_batch(new_id(BatchId), [
            s.sample(dev, iface, col, end - timedelta(minutes=2), in_octets=0, out_octets=0,
                     in_bps=None, out_bps=None, sample_elapsed_us=None),
            s.sample(dev, iface, col, end - timedelta(minutes=1), in_octets=600, out_octets=60,
                     in_bps=80.0, out_bps=8.0),
        ])  # fmt: skip
        backend.rollups.write([
            bucket(iface, col, Metric.IN_BPS, s.T0, 8_000.0, valid=10),
            bucket(iface, col, Metric.OUT_BPS, s.T0, None),
            bucket(iface, col, Metric.IN_BPS, end - STEP, 80.0),
        ])  # fmt: skip
        backend.retention.apply(end)
        port = cast(VolumeBackend, telemetry_factory()).volumes
        cut = port.exact_from()
        assert cut is not None
        assert s.T0 < cut < end
        found = port.volumes(col, [iface], TimeWindow(s.T0, end))[iface]
        assert (found.inbound.octets, found.inbound.measured_us) == (600_600, 11 * minute)
        assert (found.outbound.octets, found.outbound.measured_us) == (60, minute)

        def edge(first: int, last: int) -> tuple[int, int]:
            """Count inbound octets of a window inside or across the quarter-hour of ``T0``.

            Args:
                first: Start, in minutes after ``T0``.
                last: End, likewise.

            Returns:
                tuple[int, int]: The octets, and the minutes measured.

            Raises:
                None
            """
            window = TimeWindow(s.T0 + first * s.MINUTE, s.T0 + last * s.MINUTE)
            side = port.volumes(col, [iface], window)[iface].inbound
            return side.octets, side.measured_us // minute

        # 10 of the 15 minutes were measured, so 10 of each 15 minutes of the window count.
        assert edge(0, 15) == (600_000, 10)
        assert edge(0, 6) == (240_000, 4)
        assert edge(3, 9) == (240_000, 4)
        assert edge(-9, 3) == (120_000, 2)
        assert edge(12, 40) == (120_000, 2)
        assert edge(15, 40) == (0, 0)
