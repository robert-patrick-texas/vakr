"""In-memory ``UsualLatency`` and ``VolumeQuery``: the reference semantics (E.60).

Each method scans the store and applies the port's rules as they are written
there. The contract suites ``contract_usual`` and ``contract_volumes`` hold the
SQLite adapter to exactly these answers.

Dependencies:
    vakr.adapters.memory.telemetry_store: The shared state.
    vakr.logic.usual, volume: The median, and how octets are counted.

Safety:
    Reads take a snapshot of the store.

Example:
    >>> MemoryUsualLatency.__name__, MemoryVolumeQuery.__name__
    ('MemoryUsualLatency', 'MemoryVolumeQuery')
"""

from collections.abc import Collection, Mapping, Sequence
from datetime import datetime, timedelta

from vakr.adapters.memory.telemetry_store import MemoryTelemetryStore
from vakr.domain.enums import CounterFamily
from vakr.domain.ids import CollectorId, DeviceId, InterfaceId
from vakr.domain.observations import IcmpObservation, InterfaceObservation
from vakr.domain.rollups import ROLLUP_BUCKET_SECONDS, bucket_start
from vakr.domain.series import Metric, TimeWindow
from vakr.logic.usual import USUAL_WINDOW, usual_of
from vakr.logic.volume import NARROW, WIDE, Tally
from vakr.ports.telemetry.usual import PathStep, Ping, UsualFigure, check_devices
from vakr.ports.telemetry.volumes import LOOK_BACK, SideCount, VolumeCount

_STEP = timedelta(seconds=ROLLUP_BUCKET_SECONDS)


class MemoryUsualLatency:
    """``UsualLatency`` over a ``MemoryTelemetryStore``."""

    def __init__(self, store: MemoryTelemetryStore) -> None:
        """Bind the port.

        Args:
            store: The store.

        Returns:
            None

        Raises:
            None
        """
        self._store = store

    def _steps(self, series: tuple[CollectorId, DeviceId], metric: Metric, now: datetime
               ) -> dict[int, float]:  # fmt: skip
        """Return the values of one metric in the 15-minute steps of the last 14 days.

        Args:
            series: The collector and the device.
            metric: The metric.
            now: The end of the window.

        Returns:
            dict[int, float]: The start of each step that has a value, and the value.

        Raises:
            None
        """
        window = TimeWindow(now - USUAL_WINDOW, now)
        return {
            round(b.bucket_start.timestamp()): b.mean for b in list(self._store.buckets.values())
            if (b.collector_id, b.subject_id, b.metric) == (*series, metric) and b.mean is not None
            and b.bucket_seconds == ROLLUP_BUCKET_SECONDS and window.contains(b.bucket_start)
        }  # fmt: skip

    def refresh(self, now: datetime, *, older_than: datetime, limit: int) -> int:
        """Work out the figures that are due, the oldest first; see the port.

        Args:
            now: The end of the 14 days (UTC).
            older_than: Figures worked out before this time are due.
            limit: Most series in this call.

        Returns:
            int: Series handled.

        Raises:
            None
        """
        found = list(self._store.observations.values())
        known = {(b.collector_id, DeviceId(b.subject_id)) for b in self._store.buckets.values()
                 if b.metric is Metric.RTT_MEDIAN_US}  # fmt: skip
        known |= {(o.collector_id, o.device_id) for o in found if isinstance(o, IcmpObservation)}
        ages = [(self._store.usual[k].computed_at if k in self._store.usual else None, k)
                for k in known]  # fmt: skip
        due = sorted(((at is not None, at or now, str(key), key) for at, key in ages
                      if at is None or at < older_than), key=lambda d: d[:3])[:limit]  # fmt: skip
        for *_, key in due:
            delays = self._steps(key, Metric.RTT_MEDIAN_US, now)
            jitters = self._steps(key, Metric.JITTER_US, now)
            with self._store.lock:
                self._store.usual[key] = UsualFigure(usual_of(delays), usual_of(jitters),
                                                     len(delays), now)  # fmt: skip
        return len(due)

    def figures(
        self, collector_id: CollectorId, devices: Sequence[DeviceId]
    ) -> dict[DeviceId, UsualFigure]:
        """Return the stored figures; see the port.

        Args:
            collector_id: The collector.
            devices: The devices.

        Returns:
            dict[DeviceId, UsualFigure]: By device.

        Raises:
            ValidationError: For too many devices.
        """
        check_devices(devices)
        return {d: self._store.usual[collector_id, d] for d in devices
                if (collector_id, d) in self._store.usual}  # fmt: skip

    def _pings(
        self, collector_id: CollectorId, devices: Collection[DeviceId], window: TimeWindow
    ) -> dict[DeviceId, list[tuple[datetime, int]]]:
        """Return each device's delays in a window.

        Args:
            collector_id: The collector.
            devices: The devices.
            window: The window.

        Returns:
            dict[DeviceId, list[tuple[datetime, int]]]: Time and median delay of each answered poll.

        Raises:
            ValidationError: For too many devices.
        """
        check_devices(list(devices))
        wanted = set(devices)
        out: dict[DeviceId, list[tuple[datetime, int]]] = {}
        for o in list(self._store.observations.values()):
            if (isinstance(o, IcmpObservation) and o.collector_id == collector_id
                    and o.device_id in wanted and window.contains(o.timestamp)
                    and o.median_rtt_us is not None):  # fmt: skip
                out.setdefault(o.device_id, []).append((o.timestamp, o.median_rtt_us))
        return out

    def recent(
        self, collector_id: CollectorId, since: Mapping[DeviceId, datetime], *, most: int
    ) -> dict[DeviceId, tuple[Ping, ...]]:
        """Return the last readings of each device, the newest first; see the port.

        Args:
            collector_id: The collector.
            since: The devices, each with the time from which a reading counts.
            most: Most readings of a device.

        Returns:
            dict[DeviceId, tuple[Ping, ...]]: By device.

        Raises:
            ValidationError: For too many devices.
        """
        check_devices(since)
        found: dict[DeviceId, list[IcmpObservation]] = {}
        for o in list(self._store.observations.values()):
            if isinstance(o, IcmpObservation) and o.collector_id == collector_id and (
                    o.device_id in since and o.timestamp >= since[o.device_id]):  # fmt: skip
                found.setdefault(o.device_id, []).append(o)
        out = {}
        for device, polls in found.items():
            polls.sort(key=lambda o: (o.timestamp, o.observation_id.bytes), reverse=True)
            out[device] = tuple(Ping(o.timestamp, o.median_rtt_us, o.jitter_us) for o in polls
                                if o.median_rtt_us is not None)[:most]  # fmt: skip
        return {device: pings for device, pings in out.items() if pings}

    def extremes(
        self, collector_id: CollectorId, devices: Sequence[DeviceId], window: TimeWindow
    ) -> dict[DeviceId, tuple[float, float]]:
        """Return the lowest and the highest delay of each device; see the port.

        Args:
            collector_id: The collector.
            devices: The devices.
            window: The window.

        Returns:
            dict[DeviceId, tuple[float, float]]: In microseconds.

        Raises:
            ValidationError: For too many devices.
        """
        found = self._pings(collector_id, devices, window)
        return {d: (float(min(v for _, v in p)), float(max(v for _, v in p)))
                for d, p in found.items()}  # fmt: skip

    def paths(
        self, collector_id: CollectorId, devices: Sequence[DeviceId], window: TimeWindow
    ) -> dict[DeviceId, tuple[PathStep, ...]]:
        """Return the recent path of each device in 15-minute steps; see the port.

        Args:
            collector_id: The collector.
            devices: The devices.
            window: The window.

        Returns:
            dict[DeviceId, tuple[PathStep, ...]]: One step for each quarter of an hour.

        Raises:
            ValidationError: For too many devices.
        """
        out: dict[DeviceId, tuple[PathStep, ...]] = {}
        for device, pings in self._pings(collector_id, devices, window).items():
            steps, at = [], bucket_start(window.start)
            while at < window.end:
                inside = sorted((t, v) for t, v in pings if at <= t < at + _STEP)
                steps.append(PathStep(at, sum(v for _, v in inside) / len(inside), inside[0][0],
                                      inside[-1][0]) if inside else PathStep(at, None))  # fmt: skip
                at += _STEP
            out[device] = tuple(steps)
        return out


class MemoryVolumeQuery:
    """``VolumeQuery`` over a ``MemoryTelemetryStore``."""

    def __init__(self, store: MemoryTelemetryStore) -> None:
        """Bind the query.

        Args:
            store: The store.

        Returns:
            None

        Raises:
            None
        """
        self._store = store

    def exact_from(self) -> datetime | None:
        """Return the native horizon; see the port.

        Args:
            None

        Returns:
            datetime | None: Where single samples begin.

        Raises:
            None
        """
        return self._store.horizon

    def volumes(
        self, collector_id: CollectorId, interfaces: Sequence[InterfaceId], window: TimeWindow
    ) -> dict[InterfaceId, VolumeCount]:
        """Count the octets of each interface; see the port.

        Args:
            collector_id: The collector.
            interfaces: The interfaces.
            window: The window.

        Returns:
            dict[InterfaceId, VolumeCount]: Every interface asked for.

        Raises:
            None
        """
        store = self._store
        cut = min(max(store.horizon or window.start, window.start), window.end)
        out: dict[InterfaceId, VolumeCount] = {}
        for i in interfaces:
            samples = sorted(
                (o for o in list(store.observations.values())
                 if isinstance(o, InterfaceObservation) and o.interface_id == i
                 and o.collector_id == collector_id
                 and cut - LOOK_BACK <= o.timestamp < window.end),
                key=lambda o: (o.timestamp, str(o.observation_id)),
            )  # fmt: skip
            sides = {Metric.IN_BPS: Tally(), Metric.OUT_BPS: Tally()}
            for o in samples:
                modulus = NARROW if o.counter_family is CounterFamily.LEGACY32 else WIDE
                for counter, rate, tally in zip((o.in_octets, o.out_octets), (o.in_bps, o.out_bps),
                                                sides.values(), strict=True):  # fmt: skip
                    tally.sample(counter, rate, o.sample_elapsed_us, modulus,
                                 counts=o.timestamp >= cut)  # fmt: skip
            for b in list(store.buckets.values()):
                if (b.subject_id, b.collector_id) == (i, collector_id) and b.metric in sides:
                    inside = min(b.bucket_start + _STEP, cut) - max(b.bucket_start, window.start)
                    sides[b.metric].bucket(b.mean, b.valid_count, b.expected_count,
                                           inside // timedelta(microseconds=1))  # fmt: skip
            out[i] = VolumeCount(*(SideCount(t.octets, t.measured_us) for t in sides.values()))
        return out
