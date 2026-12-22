"""One interface's bad value drops that sample only, never the device's Stage 2 (E.44 #21).

On 2026-12-17 a stack's packet total passed 2^64. The observation refused it,
the error left Stage 2 for every interface of the device, and the collector
called itself degraded for a value the device sent. Now each sample is
derived on its own: the bad one is dropped with its reason, the poll is
marked ``MISSING_FIELDS`` (device-side), and nothing counts as collector
trouble (invariant 2).

Dependencies:
    pytest; the SNMP simulator lab; vakr.app.collector.

Example:
    $ uv run pytest tests/unit/app/collector/test_col_bad_sample.py
"""

import asyncio
import logging
from datetime import UTC, datetime

import pytest

from tests.simulators.snmp.iosxe_dataset import router
from tests.simulators.snmp.simlab import lab
from tests.unit.app.collector.col_fakes import iface, make_device, make_target, poll_ctx
from tests.unit.app.collector.test_col_steps import NAME, UP_UP, _plan, snmp_step
from vakr.app.collector import derive
from vakr.app.collector.baselines import BaselineStore
from vakr.app.collector.derive import DeriveContext, RateSettings, derive_all
from vakr.app.collector.plans import PlanBook
from vakr.app.collector.snmp_step import DROPPED
from vakr.app.collector.tally import FaultTally
from vakr.collectors.snmp import InterfaceSample
from vakr.domain.enums import (
    AdminState,
    CounterFamily,
    IfAdminStatus,
    IfOperStatus,
    UptimeContinuity,
)
from vakr.domain.errors import ValidationError
from vakr.domain.ids import CollectorId, DeviceId, PollId, new_id
from vakr.domain.observations import InterfaceObservation
from vakr.domain.quality import Quality
from vakr.logic.capacity import NO_CAPACITY
from vakr.scheduler.steps import StepStatus

AT = datetime(2026, 1, 5, 12, 0, tzinfo=UTC)
TOO_WIDE = (1 << 64) + 79_042_017  # the kind of sum that broke Stage 2 before E.44 #20


def sample(n: int, out_packets: int = 500) -> InterfaceSample:
    """Build an up/up HC sample of interface ``n``.

    Args:
        n: ifIndex, and the seed of its UUID.
        out_packets: The outbound packet total.

    Returns:
        InterfaceSample: The sample.

    Raises:
        None
    """
    return InterfaceSample(
        n, iface(n), AT, 100.0, CounterFamily.HC64, IfAdminStatus.UP, IfOperStatus.UP,
        in_octets=1000, out_octets=2000, in_packets=400, out_packets=out_packets,
        in_errors=0, out_errors=0,
    )  # fmt: skip


def test_e44_one_unstorable_sample_is_dropped_and_the_rest_are_kept() -> None:
    """E.44 #21, invariant 2: good samples are derived, the bad one dropped with its reason.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    store = BaselineStore()
    ctx = DeriveContext(new_id(PollId), new_id(CollectorId), new_id(DeviceId), 60.0,
                        UptimeContinuity.CONTINUOUS, "boot")  # fmt: skip
    samples = (sample(1), sample(2, out_packets=TOO_WIDE), sample(3))
    kept, dropped = derive_all(samples, store, lambda _iid: NO_CAPACITY, ctx)
    assert [o.if_index for o in kept] == [1, 3]
    assert len(dropped) == 1
    assert dropped[0].startswith("ifIndex 2: out_packets must be at most")
    assert store.get(iface(2)) is None  # a refused sample never becomes a baseline
    assert store.get(iface(1)) is not None


def test_e44_a_collector_side_error_is_not_dropped_as_the_device_s() -> None:
    """E.44 #21, invariant 2: only a value the observation refuses is the device's fault.

    A limit that is not positive is the collector's own trouble. It must still
    end Stage 2, so the collector counts it, rather than read as bad device data.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    ctx = DeriveContext(new_id(PollId), new_id(CollectorId), new_id(DeviceId), 60.0,
                        UptimeContinuity.CONTINUOUS, "boot", RateSettings(0.0, 1.1))  # fmt: skip
    with pytest.raises(ValueError, match="must be positive"):
        derive_all((sample(1),), BaselineStore(), lambda _iid: NO_CAPACITY, ctx)


@pytest.mark.parametrize(("state", "listed"), [(AdminState.ENABLED, 1),
                                                (AdminState.MAINTENANCE, 0)])  # fmt: skip
def test_e44_a_bad_value_in_stage2_is_the_device_not_the_collector(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture, state: AdminState,
    listed: int,
) -> None:  # fmt: skip
    """E.44 #21, #13, OBS-002, invariant 2: one bad interface among good ones in a real Stage 2.

    The drop is a device-side problem in the log and the recent problems,
    never collector trouble, and no problem at all in maintenance. Two
    drops in one poll are one problem, logged with the first reason.

    Args:
        monkeypatch: Makes two interfaces' observations refuse their value.
        caplog: Captures the reason's log line.
        state: The device's state.
        listed: Device-side problems expected.

    Returns:
        None

    Raises:
        None
    """
    real = derive.build_interface_observation

    def refuse_5(s: InterfaceSample, *args: object, **kwargs: object) -> InterfaceObservation:
        """Refuse ifIndex 5 and 6 as the observation refused the stack's total.

        Args:
            s: The sample.
            *args: Passed on.
            **kwargs: Passed on.

        Returns:
            InterfaceObservation: The real observation for every other interface.

        Raises:
            ValidationError: For ifIndex 5 and 6.
        """
        if s.if_index in {5, 6}:
            raise ValidationError(f"out_packets must be at most {(1 << 64) - 1}, got {TOO_WIDE}",
                                  field="out_packets")  # fmt: skip
        return real(s, *args, **kwargs)  # ty: ignore[invalid-argument-type]

    monkeypatch.setattr(derive, "build_interface_observation", refuse_5)

    async def scenario() -> PollId:
        """Poll the simulated router once.

        Args:
            None

        Returns:
            PollId: The poll.

        Raises:
            None
        """
        async with lab([router(1)]) as sim:
            device = make_device(1, poll_address="127.0.0.1", credential_ref=NAME,
                                 own_admin_state=state)  # fmt: skip
            plans, tally = PlanBook(), FaultTally(now_us=lambda: 7)
            plans.adopt(device.id, await _plan(sim), device.created_at)
            step, ctx = snmp_step(sim, plans, tally), poll_ctx(make_target(device))
            second = await step.stage2(ctx, await step.stage1(ctx, fallback=False))
            rows = [o for o in second.observations if isinstance(o, InterfaceObservation)]
            assert {o.if_index for o in rows} == UP_UP - {5, 6}
            assert second.status is StepStatus.OK
            assert second.quality & Quality.MISSING_FIELDS
            assert not second.quality & Quality.COLLECTOR_DEGRADED
            assert tally.take_period().total == 0  # no collector-side fault, so not degraded
            assert tally.take_device_period().counts == ({DROPPED: 1} if listed else {})
            assert [(p.device, p.what) for p in tally.problems.latest(7)] == (
                [(device.name, DROPPED)] if listed else []
            )
            return ctx.poll_id

    caplog.set_level(logging.WARNING, logger="vakr.collector")
    poll_id = asyncio.run(scenario())
    lines = [r for r in caplog.records
             if getattr(r, "event_id", "") == "collector.sample_dropped"]  # fmt: skip
    assert [getattr(r, "poll_id", None) for r in lines] == [poll_id] * listed  # SVC-006, E.55
    said = [r.getMessage() for r in lines]
    assert all(f"{DROPPED} on " in s and ": ifIndex 5: out_packets must be at most" in s
               for s in said)  # fmt: skip
