"""Current-state semantics: DB-005, STATE-003/004, TIME-005, OBS-001, DB-007.

Subclass ``TelemetryStateContract`` in an adapter's test module; the
adapter's ``conftest.py`` supplies ``telemetry_factory``.

Dependencies:
    pytest; tests.contract.contract_samples; vakr.ports.telemetry.

Example:
    $ uv run pytest tests/contract -k TelemetryState
"""

import itertools
from datetime import timedelta

import pytest

from tests.contract import contract_samples as s
from vakr.domain.enums import Freshness, IcmpState, PollExecution
from vakr.domain.errors import ValidationError
from vakr.domain.ids import BatchId, CollectorId, DeviceId, InterfaceId, new_id
from vakr.domain.observations import IcmpObservation, Observation
from vakr.domain.paging import PageRequest
from vakr.domain.quality import Quality
from vakr.domain.series import Metric, TimeWindow
from vakr.domain.state import DEFAULT_FRESHNESS
from vakr.ports.telemetry import TelemetryBackendFactory


def _not_attempted(device: DeviceId, col: CollectorId, minutes: int) -> IcmpObservation:
    """Build an ICMP record of a poll the collector never made (invariant 2).

    Args:
        device: The device.
        col: The collector.
        minutes: Minutes after ``T0``.

    Returns:
        IcmpObservation: The record, flagged ``NOT_ATTEMPTED``.

    Raises:
        None
    """
    return s.icmp(device, col, s.T0 + minutes * s.MINUTE, rtts_us=(None,) * 5,
                  state=IcmpState.UNKNOWN, quality=Quality.NOT_ATTEMPTED, min_rtt_us=None,
                  avg_rtt_us=None, median_rtt_us=None, max_rtt_us=None, jitter_us=None)  # fmt: skip


class TelemetryStateContract:
    """Current state and collector health for any ``TelemetryBackend``."""

    def test_db005_device_state_is_latest_valid_evidence(
        self, telemetry_factory: TelemetryBackendFactory
    ) -> None:
        """DB-005, STATE-003, E.3: latest non-skipped evidence, with age, freshness, and quality.

        Args:
            telemetry_factory: Opens views of one telemetry store.

        Returns:
            None

        Raises:
            None
        """
        dev, col, other = s.device().id, new_id(CollectorId), new_id(CollectorId)
        newest = s.icmp(dev, col, s.T0 + s.MINUTE)
        snmp = s.snmp(dev, col, s.T0 + timedelta(seconds=30), quality=Quality.RETRIED)
        missed = s.poll(dev, col, s.T0 + 2 * s.MINUTE, execution=PollExecution.NOT_ATTEMPTED,
                        started_at=None, completed_at=None, quality=Quality.NOT_ATTEMPTED,
                        effective_interval_s=120)  # fmt: skip
        rows = [s.icmp(dev, col, s.T0), newest, _not_attempted(dev, col, 2), snmp, missed,
                s.icmp(dev, other, s.T0 + 5 * s.MINUTE)]  # fmt: skip
        telemetry_factory().writer.write_batch(new_id(BatchId), rows)
        current = telemetry_factory().current
        state = current.device_state(dev, col, now=s.T0 + 3 * s.MINUTE)
        assert state is not None
        assert (state.icmp, state.snmp, state.poll) == (newest, snmp, missed)
        assert (state.observed_at, state.age) == (s.T0 + s.MINUTE, 2 * s.MINUTE)
        assert (state.collector_id, state.effective_interval_s) == (col, 120)
        assert state.quality == newest.quality | Quality.RETRIED
        rule = DEFAULT_FRESHNESS  # TIME-006: the query layer judges age and interval with it
        assert rule.judge(state.age, state.effective_interval_s) is Freshness.FRESH
        edge = current.device_state(dev, col, now=s.T0 + s.MINUTE + timedelta(seconds=300))
        late = current.device_state(dev, col, now=s.T0 + s.MINUTE + timedelta(seconds=301))
        assert edge is not None
        assert rule.judge(edge.age, edge.effective_interval_s) is Freshness.FRESH
        assert late is not None
        assert rule.judge(late.age, late.effective_interval_s) is Freshness.STALE
        assert current.device_state(s.device().id, col, now=s.T0) is None
        with pytest.raises(ValidationError):
            current.device_state(dev, col, now=s.T0.replace(tzinfo=None))

    def test_db005_ties_and_missing_evidence(
        self, telemetry_factory: TelemetryBackendFactory
    ) -> None:
        """DB-005, OBS-002: equal timestamps pick the larger UUID; skipped polls are not evidence.

        Args:
            telemetry_factory: Opens views of one telemetry store.

        Returns:
            None

        Raises:
            None
        """
        dev, idle, col = s.device().id, s.device().id, new_id(CollectorId)
        twins = [s.icmp(dev, col, s.T0) for _ in range(3)]
        telemetry_factory().writer.write_batch(
            new_id(BatchId), [*twins, _not_attempted(idle, col, 0)]
        )
        current = telemetry_factory().current
        state = current.device_state(dev, col, now=s.T0)
        assert state is not None
        assert state.icmp == max(twins, key=lambda o: o.observation_id)
        assert state.poll is None
        assert state.snmp is None
        assert state.effective_interval_s == 60
        assert current.device_state(idle, col, now=s.T0) is None
        assert current.interface_state(new_id(InterfaceId), col, now=s.T0) is None

    def test_db005_interface_states_and_listings(
        self, telemetry_factory: TelemetryBackendFactory
    ) -> None:
        """DB-005, API-005: interface state uses its poll's interval; listings page by ID.

        Args:
            telemetry_factory: Opens views of one telemetry store.

        Returns:
            None

        Raises:
            None
        """
        dev, col = s.device().id, new_id(CollectorId)
        i1, i2 = sorted([new_id(InterfaceId), new_id(InterfaceId)], key=str)
        slow = s.poll(dev, col, s.T0, effective_interval_s=300)
        fresh = s.sample(dev, i1, col, s.T0, poll_id=slow.poll_id)
        skipped = s.sample(dev, i1, col, s.T0 + s.MINUTE, quality=Quality.NOT_ATTEMPTED)
        others = [s.icmp(d, col, s.T0) for d in sorted((s.device().id for _ in range(2)), key=str)]
        rows = [slow, fresh, skipped, s.sample(dev, i2, col, s.T0), s.icmp(dev, col, s.T0), *others]
        backend = telemetry_factory()
        backend.writer.write_batch(new_id(BatchId), rows)
        state = backend.current.interface_state(i1, col, now=s.T0 + timedelta(seconds=700))
        assert state is not None
        assert state.observation == fresh
        assert (state.device_id, state.effective_interval_s) == (dev, 300)
        assert DEFAULT_FRESHNESS.judge(state.age, 300) is Freshness.FRESH
        first = backend.current.interface_states(dev, col, PageRequest(limit=1), now=s.T0)
        rest = backend.current.interface_states(
            dev, col, PageRequest(cursor=first.next_cursor), now=s.T0
        )
        assert [x.interface_id for x in (*first.items, *rest.items)] == [i1, i2]
        assert first.total == 2
        assert rest.items[0].effective_interval_s == 60
        devices = backend.current.device_states(col, PageRequest(limit=2), now=s.T0)
        more = backend.current.device_states(col, PageRequest(cursor=devices.next_cursor), now=s.T0)
        ids = [x.device_id for x in (*devices.items, *more.items)]
        assert ids == sorted([dev, *(o.device_id for o in others)], key=str)
        assert devices.total == 3

    def test_e60_18_all_states_at_once_are_the_states_one_by_one(
        self, telemetry_factory: TelemetryBackendFactory
    ) -> None:
        """E.60 #18, STATE-001, STATE-004, DB-005: the hard cases, for two collectors.

        Args:
            telemetry_factory: Opens views of one telemetry store.

        Returns:
            None

        Raises:
            None
        """
        east, west, now = new_id(CollectorId), new_id(CollectorId), s.T0 + 10 * s.MINUTE
        devices = [s.device().id for _ in range(9)]
        tied, late, silent, no_snmp, no_ping, idle, poll_only, both, west_only = devices
        # Four results of one time: the larger UUID counts.
        rows: list[Observation] = [s.icmp(tied, east, s.T0) for _ in range(4)]
        rows += [s.snmp(tied, east, s.T0) for _ in range(4)]
        rows += [s.poll(tied, east, s.T0, effective_interval_s=n) for n in (60, 120, 300)]
        missed = {"execution": PollExecution.NOT_ATTEMPTED, "started_at": None,
                  "completed_at": None, "quality": Quality.NOT_ATTEMPTED}  # fmt: skip
        # The collector did not poll: the older ping holds, and the poll record says so.
        rows += [s.icmp(late, east, s.T0), s.snmp(late, east, s.T0), _not_attempted(late, east, 5),
                 s.snmp(late, east, s.T0 + 5 * s.MINUTE, quality=Quality.NOT_ATTEMPTED),
                 s.poll(late, east, s.T0),
                 s.poll(late, east, s.T0 + 5 * s.MINUTE, **missed)]  # fmt: skip
        for days in (2, 5):  # silent for two days, in tables of their own
            at = s.T0 - timedelta(days=days)
            rows += [s.icmp(silent, east, at), s.snmp(silent, east, at), s.poll(silent, east, at)]
        rows += [s.icmp(no_snmp, east, s.T0), s.poll(no_snmp, east, s.T0)]
        rows += [s.snmp(no_ping, east, s.T0 - timedelta(days=1)), s.icmp(both, east, s.T0)]
        rows += [_not_attempted(idle, east, 0), s.poll(poll_only, east, s.T0)]
        rows += [s.icmp(both, west, s.T0 + s.MINUTE), s.icmp(west_only, west, s.T0)]
        telemetry_factory().writer.write_batch(new_id(BatchId), rows)
        current = telemetry_factory().current
        for col, having in ((east, {tied, late, silent, no_snmp, no_ping, both}),
                            (west, {both, west_only})):  # fmt: skip
            found = current.all_device_states(col, now=now, limit=100)
            alone = [current.device_state(d, col, now=now) for d in sorted(devices, key=str)]
            assert list(found) == [state for state in alone if state is not None]
            assert {state.device_id for state in found} == having
            assert found[:1] == current.all_device_states(col, now=now, limit=1)
            if col == east:
                held = next(state for state in found if state.device_id == late)
                assert held.icmp is not None
                assert held.icmp.timestamp == s.T0
                assert held.poll is not None
                assert held.poll.execution is PollExecution.NOT_ATTEMPTED
        assert current.all_device_states(new_id(CollectorId), now=now, limit=9) == ()
        with pytest.raises(ValidationError):
            current.all_device_states(east, now=now.replace(tzinfo=None), limit=9)

    def test_e61_25_the_ports_of_many_devices_are_the_states_one_by_one(
        self, telemetry_factory: TelemetryBackendFactory
    ) -> None:
        """E.61 #25, STATE-001, STATE-004, DB-005: ties, skipped polls, intervals, and the bound.

        Args:
            telemetry_factory: Opens views of one telemetry store.

        Returns:
            None

        Raises:
            None
        """
        east, west, now = new_id(CollectorId), new_id(CollectorId), s.T0 + 10 * s.MINUTE
        one, two, idle = (s.device().id for _ in range(3))
        tied, late, old, seen_west = sorted((new_id(InterfaceId) for _ in range(4)), key=str)
        other, skipped, lost = (new_id(InterfaceId) for _ in range(3))
        slow = s.poll(one, east, s.T0, effective_interval_s=300)
        before = s.poll(one, east, s.T0 - timedelta(days=2), effective_interval_s=120)
        rows: list[Observation] = [s.sample(one, tied, east, s.T0) for _ in range(4)]
        rows += [slow, before, s.sample(one, late, east, s.T0, poll_id=slow.poll_id),
                 s.sample(one, late, east, s.T0 + s.MINUTE, quality=Quality.NOT_ATTEMPTED),
                 s.sample(one, old, east, before.timestamp, poll_id=before.poll_id),
                 s.sample(one, seen_west, west, s.T0), s.sample(two, other, east, s.T0),
                 s.sample(two, skipped, east, s.T0, quality=Quality.NOT_ATTEMPTED)]  # fmt: skip
        telemetry_factory().writer.write_batch(new_id(BatchId), rows)
        current = telemetry_factory().current
        ports = {one: [seen_west, old, tied, late, lost], two: [skipped, other], idle: [lost]}
        for col, having in ((east, {tied, late, old, other}), (west, {seen_west})):
            found = current.interface_states_of(ports, col, now=now, most=100)
            assert found == {i: current.interface_state(i, col, now=now) for i in having}
        found = current.interface_states_of(ports, east, now=now, most=100)
        assert (found[late].effective_interval_s, found[old].effective_interval_s) == (300, 120)
        # A bound counts every port of the device that has a state, asked for or not.
        assert set(current.interface_states_of({one: [late, old]}, east, now=now, most=2)) == {late}
        assert current.interface_states_of({two: [tied]}, east, now=now, most=9) == {}
        assert current.interface_states_of({}, east, now=now, most=9) == {}
        assert current.interface_states_of(ports, new_id(CollectorId), now=now, most=9) == {}
        with pytest.raises(ValidationError):
            current.interface_states_of(ports, east, now=now.replace(tzinfo=None), most=9)

    def test_e66_the_rates_of_many_devices_are_those_of_their_states(
        self, telemetry_factory: TelemetryBackendFactory
    ) -> None:
        """E.66 #1, DB-005, invariants 1 and 2: the same samples, and a missing rate is not 0.

        Args:
            telemetry_factory: Opens views of one telemetry store.

        Returns:
            None

        Raises:
            None
        """
        east, west, now = new_id(CollectorId), new_id(CollectorId), s.T0 + 10 * s.MINUTE
        shapes = ((1.0, 2.0), (None, 2.0), (1.0, None), (0.0, None), (0.0, 0.0), (None, None))
        ports = {s.device().id: [new_id(InterfaceId) for _ in range(9)] for _ in range(2)}
        rows: list[Observation] = []
        for device, mine in ports.items():
            for port, (inbound, outbound) in zip(mine, shapes, strict=False):  # three have none
                rows += [s.sample(device, port, east, s.T0, in_bps=inbound, out_bps=outbound),
                         s.sample(device, port, east, s.T0 - timedelta(days=2)),
                         s.sample(device, port, east, s.T0 + s.MINUTE, in_bps=9.0,
                                  quality=Quality.NOT_ATTEMPTED)]  # fmt: skip
            # Three samples with one time: the largest UUID is the newest.
            rows += [s.sample(device, mine[-1], east, s.T0, in_bps=float(n)) for n in range(3)]
            rows.append(s.sample(device, mine[0], west, s.T0, in_bps=7.0))
        telemetry_factory().writer.write_batch(new_id(BatchId), rows)
        current = telemetry_factory().current
        one, two = ports
        asked = (ports, {one: ports[one][::2]}, {one: ports[two]}, {s.device().id: ports[one]}, {})
        for col, some, most in itertools.product((east, west), asked, (0, 1, 4, 100)):
            states = current.interface_states_of(some, col, now=now, most=most)
            rates = {i: (x.observation.in_bps, x.observation.out_bps) for i, x in states.items()}
            assert current.interface_rates_of(some, col, most=most) == rates
        found = current.interface_rates_of(ports, east, most=100)
        assert tuple(found[i] for i in ports[one][:6]) == shapes
        assert len(found) == 14
        assert current.interface_rates_of(ports, new_id(CollectorId), most=9) == {}

    def test_obs001_collector_health_latest(
        self, telemetry_factory: TelemetryBackendFactory
    ) -> None:
        """OBS-001, OBS-003: the newest health snapshot per collector.

        Args:
            telemetry_factory: Opens views of one telemetry store.

        Returns:
            None

        Raises:
            None
        """
        col = new_id(CollectorId)
        snaps = [s.health(col, s.T0 + m * s.MINUTE) for m in (1, 3, 2)]
        telemetry_factory().writer.write_batch(new_id(BatchId), snaps)
        health = telemetry_factory().collector_health
        assert health.latest(col) == snaps[1]
        assert health.latest(new_id(CollectorId)) is None
        assert (health.known(col), health.known(new_id(CollectorId))) == (True, False)
        s.expire(telemetry_factory(), s.T0 + timedelta(days=60))
        assert (health.latest(col), health.known(col)) == (None, True)  # MPOS-013

    def test_db007_no_row_ids_in_state_or_series(
        self, telemetry_factory: TelemetryBackendFactory
    ) -> None:
        """DB-007, API-002: state and series read models expose UUIDs only.

        Args:
            telemetry_factory: Opens views of one telemetry store.

        Returns:
            None

        Raises:
            None
        """
        dev, iface, col = s.device().id, new_id(InterfaceId), new_id(CollectorId)
        rows = [s.icmp(dev, col, s.T0), s.poll(dev, col, s.T0), s.sample(dev, iface, col, s.T0)]
        backend = telemetry_factory()
        backend.writer.write_batch(new_id(BatchId), rows)
        window = TimeWindow(s.T0, s.T0 + s.MINUTE)
        s.assert_no_row_ids(backend.current.device_states(col, PageRequest(), now=s.T0))
        s.assert_no_row_ids(backend.current.interface_states(dev, col, PageRequest(), now=s.T0))
        s.assert_no_row_ids(backend.query.interface_series(iface, col, Metric.IN_BPS, window))
