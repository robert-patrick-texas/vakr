"""What changed reads the same on every backend (E.56, DB-004, invariant 2).

Subclass ``ChangesContract`` in an adapter's test module; the adapter's
``conftest.py`` supplies ``telemetry_factory``. A port's newest record, its
last traffic and its device's last SNMP answer come back for a whole page in
one call; a device's answers and losses come back as runs; and a result that
the collector could not make, or made in trouble or in maintenance, says
nothing of the device.

Dependencies:
    pytest; tests.contract.contract_samples; vakr.ports.telemetry.changes.

Example:
    $ uv run pytest tests/contract -k Changes
"""

from datetime import datetime, timedelta
from typing import cast

import pytest

from tests.contract import contract_samples as s
from vakr.domain.enums import IcmpState, IfOperStatus, ObservationType, SnmpState
from vakr.domain.errors import ValidationError
from vakr.domain.ids import BatchId, CollectorId, InterfaceId, new_id
from vakr.domain.observations import IcmpObservation, Observation
from vakr.domain.quality import Quality
from vakr.domain.series import TimeWindow
from vakr.domain.timestamps import to_epoch_us
from vakr.ports.telemetry import TelemetryBackendFactory
from vakr.ports.telemetry.changes import ChangeBackend, ChangeQuery

DAY = TimeWindow(s.T0, s.T0 + timedelta(days=1))
ICMP, SNMP = ObservationType.ICMP, ObservationType.SNMP_DEVICE
GAP_US = 150_000_000
NO_RTT = dict.fromkeys(("min_rtt_us", "avg_rtt_us", "median_rtt_us", "max_rtt_us", "jitter_us"))
LOST = {"rtts_us": (None,) * 5, "state": IcmpState.UNREACHABLE} | NO_RTT


def at(minutes: float) -> datetime:
    """Return a time some minutes after the start of the day.

    Args:
        minutes: Minutes.

    Returns:
        datetime: The time.

    Raises:
        None
    """
    return s.T0 + minutes * s.MINUTE


def us(minutes: float) -> int:
    """Return ``at`` in epoch microseconds.

    Args:
        minutes: Minutes.

    Returns:
        int: The time.

    Raises:
        None
    """
    return to_epoch_us(at(minutes))


def stored(factory: TelemetryBackendFactory, *found: Observation) -> ChangeQuery:
    """Write observations and return the port.

    Args:
        factory: Opens views of one telemetry store.
        *found: The observations.

    Returns:
        ChangeQuery: The port of a new view.

    Raises:
        None
    """
    factory().writer.write_batch(new_id(BatchId), found)
    return cast(ChangeBackend, factory()).changes


class ChangesContract:
    """``ChangeQuery`` for any ``TelemetryBackend``."""

    def test_e56_a_page_of_ports_in_one_read(
        self, telemetry_factory: TelemetryBackendFactory
    ) -> None:
        """E.56 #4 to #6: newest record, newest sample above 0, newest SNMP answer, per collector.

        Args:
            telemetry_factory: Opens views of one telemetry store.

        Returns:
            None

        Raises:
            None
        """
        dev, silent, col = s.device().id, s.device().id, new_id(CollectorId)
        busy, idle, bare = (new_id(InterfaceId) for _ in range(3))
        port = stored(
            telemetry_factory,
            s.sample(dev, busy, col, at(1)),
            s.sample(dev, busy, col, at(2), in_bps=0.0, out_bps=8.0),
            s.sample(dev, busy, col, at(3), in_bps=0.0, out_bps=0.0),
            s.sample(dev, busy, col, at(4), in_bps=None, out_bps=None),
            s.sample(dev, busy, new_id(CollectorId), at(9)),
            s.sample(dev, idle, col, at(1), in_bps=0.0, out_bps=0.0),
            s.status(dev, busy, col, at(1), oper_status=IfOperStatus.UP),
            s.status(dev, busy, col, at(5), baseline=False),
            s.snmp(dev, col, at(6)),
            s.snmp(dev, col, at(7), state=SnmpState.TIMEOUT),
            s.snmp(silent, col, at(6), state=SnmpState.SKIPPED),
        )
        found = port.link_marks(col, [busy, idle, bare], [dev, silent], DAY)
        assert found.answered_us == {dev: us(6)}
        assert {i: (m.ts_us, m.oper_status, m.baseline) for i, m in found.status.items()} == {
            busy: (us(5), 2, False)}  # fmt: skip
        none = port.link_marks(new_id(CollectorId), [busy], [dev], DAY)
        assert (none.status, none.answered_us) == ({}, {})

    def test_e56_the_last_traffic_that_any_collector_saw(
        self, telemetry_factory: TelemetryBackendFactory
    ) -> None:
        """E.56 #6: the newest sample above 0 in the window, over all the collectors named.

        A poll that was not made says nothing of the traffic (invariant 2, E.69).

        Args:
            telemetry_factory: Opens views of one telemetry store.

        Returns:
            None

        Raises:
            None
        """
        dev, east, west = s.device().id, new_id(CollectorId), new_id(CollectorId)
        busy, idle, elsewhere, bare = (new_id(InterfaceId) for _ in range(4))
        port = stored(
            telemetry_factory,
            s.sample(dev, busy, east, at(1)),
            s.sample(dev, busy, east, at(2), in_bps=0.0, out_bps=8.0),
            s.sample(dev, busy, east, at(3), in_bps=0.0, out_bps=0.0),
            s.sample(dev, busy, east, at(4), in_bps=None, out_bps=None),
            s.sample(dev, busy, west, at(1.5)),
            s.sample(dev, idle, east, at(1), in_bps=0.0, out_bps=0.0),
            s.sample(dev, idle, east, at(5), quality=Quality.NOT_ATTEMPTED),
            s.sample(dev, elsewhere, east, at(1)),
            s.sample(dev, elsewhere, west, at(9)),
        )
        ports = [busy, idle, elsewhere, bare]
        assert port.last_traffic([east, west], ports, DAY) == {busy: us(2), elsewhere: us(9)}
        assert port.last_traffic([east], ports, DAY) == {busy: us(2), elsewhere: us(1)}
        late = TimeWindow(at(3), at(20))
        assert port.last_traffic([east, west], ports, late) == {elsewhere: us(9)}
        assert port.last_traffic([new_id(CollectorId)], ports, DAY) == {}

    def test_e56_a_ports_records_with_the_one_before(
        self, telemetry_factory: TelemetryBackendFactory
    ) -> None:
        """E.56 #10: records in the window, oldest first, and the newest one before it.

        Args:
            telemetry_factory: Opens views of one telemetry store.

        Returns:
            None

        Raises:
            None
        """
        dev, col = s.device().id, new_id(CollectorId)
        flapped, quiet, fresh = (new_id(InterfaceId) for _ in range(3))
        port = stored(
            telemetry_factory,
            s.status(dev, flapped, col, at(1), oper_status=IfOperStatus.UP),
            s.status(dev, flapped, col, at(20), baseline=False, quality=Quality.MAINTENANCE),
            s.status(dev, flapped, col, at(25), oper_status=IfOperStatus.UP, baseline=False),
            s.status(dev, quiet, col, at(1)),
            s.status(dev, fresh, col, at(30)),
        )
        window = TimeWindow(at(10), at(40))
        found = port.status_log(col, [flapped, quiet, fresh], window)
        assert set(found) == {flapped, quiet, fresh}
        assert (found[quiet].before is not None, found[quiet].marks) == (True, ())
        before = found[flapped].before
        assert before is not None
        assert before.ts_us == us(1)
        assert [(m.ts_us, m.up_up, m.planned) for m in found[flapped].marks] == [
            (us(20), False, True), (us(25), True, False)]  # fmt: skip
        assert found[fresh].before is None

    def test_mpos007_runs_leave_out_what_says_nothing(
        self, telemetry_factory: TelemetryBackendFactory
    ) -> None:
        """MPOS-007, invariant 2, E.56 #9: trouble says nothing; a pause and a maintenance split.

        Args:
            telemetry_factory: Opens views of one telemetry store.

        Returns:
            None

        Raises:
            None
        """
        dev, well, at_work = s.device().id, s.device().id, s.device().id
        col = new_id(CollectorId)
        port = stored(
            telemetry_factory,
            s.icmp(dev, col, at(0)),
            s.icmp(dev, col, at(1)),
            s.icmp(dev, col, at(2), **LOST, quality=Quality.COLLECTOR_DEGRADED),
            s.icmp(dev, col, at(3), **LOST, quality=Quality.MAINTENANCE),
            s.icmp(dev, col, at(3.5), **LOST | {"state": IcmpState.UNKNOWN}),
            s.icmp(dev, col, at(10), **LOST),
            s.icmp(dev, col, at(11), **LOST),
            s.icmp(dev, col, at(12)),
            s.icmp(well, col, at(1)),
            s.icmp(at_work, col, at(1), **LOST, quality=Quality.MAINTENANCE),
            s.snmp(dev, col, at(1), state=SnmpState.TIMEOUT),
            s.snmp(dev, col, at(2), state=SnmpState.ERROR),
            s.snmp(dev, col, at(3), state=SnmpState.SKIPPED),
        )
        assert port.lossy(ICMP, col, [dev, well, at_work], DAY) == {dev}
        runs = port.reach_runs(ICMP, col, [dev, well], DAY, GAP_US)
        assert [tuple(r) for r in runs[dev]] == [
            (us(0), us(1), True, False), (us(3), us(3), False, True),
            (us(10), us(11), False, False), (us(12), us(12), True, False)]  # fmt: skip
        assert [r.answered for r in runs[well]] == [True]
        by_snmp = port.reach_runs(SNMP, col, [dev], DAY, GAP_US)
        assert [r.answered for r in by_snmp[dev]] == [False, True]

    def test_e56_when_a_device_stopped_answering(
        self, telemetry_factory: TelemetryBackendFactory
    ) -> None:
        """E.56 #11: the newest answer and the first loss after it, in a maintenance too.

        Args:
            telemetry_factory: Opens views of one telemetry store.

        Returns:
            None

        Raises:
            None
        """
        dev, gone, never, col = s.device().id, s.device().id, s.device().id, new_id(CollectorId)
        port = stored(
            telemetry_factory,
            s.icmp(dev, col, at(1), **LOST),
            s.icmp(dev, col, at(2)),
            s.icmp(dev, col, at(3), **LOST, quality=Quality.MAINTENANCE),
            s.icmp(dev, col, at(4), **LOST),
            s.icmp(gone, col, at(5), **LOST),
        )
        found = port.losses(ICMP, col, [dev, gone, never], DAY)
        assert {d: tuple(mark) for d, mark in found.items()} == {
            dev: (us(2), us(3)), gone: (None, us(5))}  # fmt: skip

    def test_e3_the_interval_comes_from_the_polls(
        self, telemetry_factory: TelemetryBackendFactory
    ) -> None:
        """E.3, E.56 #4, #9: the newest poll's interval for a page, the longest one for a window.

        Args:
            telemetry_factory: Opens views of one telemetry store.

        Returns:
            None

        Raises:
            None
        """
        dev, bare, col = s.device().id, s.device().id, new_id(CollectorId)
        port = stored(
            telemetry_factory,
            s.poll(dev, col, at(0), effective_interval_s=300),
            s.poll(dev, col, at(5), effective_interval_s=60),
            s.poll(dev, new_id(CollectorId), at(6), effective_interval_s=900),
        )
        assert port.link_marks(col, [], [dev, bare], DAY).interval_s == {dev: 60}
        assert port.intervals(col, [dev, bare], DAY) == {dev: 300}
        assert port.intervals(col, [dev], TimeWindow(at(1), at(9))) == {dev: 60}
        assert port.intervals(new_id(CollectorId), [dev], DAY) == {}

    def test_ret008_polls_with_loss_are_counted_poll_by_poll(
        self, telemetry_factory: TelemetryBackendFactory
    ) -> None:
        """RET-008, E.56 #14: polls measured, with a lost probe, and without any answer.

        Args:
            telemetry_factory: Opens views of one telemetry store.

        Returns:
            None

        Raises:
            None
        """
        dev, col = s.device().id, new_id(CollectorId)
        clean = {"rtts_us": (1000,) * 5, "state": IcmpState.REACHABLE, "quality": Quality.NONE}
        polls: list[IcmpObservation] = [s.icmp(dev, col, at(n), **clean) for n in range(8)]
        port = stored(
            telemetry_factory, *polls, s.icmp(dev, col, at(8)), s.icmp(dev, col, at(9), **LOST),
            s.icmp(dev, col, at(10), **LOST | {"state": IcmpState.UNKNOWN}),
        )  # fmt: skip
        assert tuple(port.poll_losses(dev, col, DAY)) == (10, 2, 1)
        assert tuple(port.poll_losses(dev, col, TimeWindow(at(8), at(9)))) == (1, 1, 0)
        assert tuple(port.poll_losses(s.device().id, col, DAY)) == (0, 0, 0)

    def test_db004_reachability_comes_from_ping_or_snmp_results(
        self, telemetry_factory: TelemetryBackendFactory
    ) -> None:
        """DB-004: every backend refuses results that say nothing of reachability.

        Args:
            telemetry_factory: Opens views of one telemetry store.

        Returns:
            None

        Raises:
            None
        """
        port = cast(ChangeBackend, telemetry_factory()).changes
        with pytest.raises(ValidationError):
            port.lossy(ObservationType.INTERFACE, new_id(CollectorId), [], DAY)
