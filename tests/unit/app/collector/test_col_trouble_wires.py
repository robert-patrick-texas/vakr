"""The parts of E.44 wired together: what the trouble details count, and what not (E.44).

OBS-002, OBS-003, META-025 (E.44 #3, #13): an SNMP fault names its device;
a Stage 2 session failure counts once, though the step raises after it; a
Ping device runs no SNMP step, so its missing SNMP is never a problem; a
Disabled device gets no poll at all. SEC-015 (E.51 #21): a Stage 2 session
that the target guardrails refuse is the device's problem, not a fault.

Dependencies:
    pytest; the SNMP simulator lab; vakr.app.collector; vakr.scheduler.

Example:
    $ uv run pytest tests/unit/app/collector/test_col_trouble_wires.py
"""

import asyncio
from dataclasses import replace

import pytest

from tests.simulators.snmp.iosxe_dataset import router
from tests.simulators.snmp.simlab import lab
from tests.unit.app.collector.col_fakes import CID, make_device, make_target, poll_ctx
from tests.unit.app.collector.test_col_steps import NAME, _plan, snmp_step
from vakr.app.collector.plans import PlanBook
from vakr.app.collector.tally import FaultTally
from vakr.domain.enums import AdminState, ReachabilityStrategy
from vakr.ports.snmp import SnmpError, SnmpErrorKind, SnmpSessionError
from vakr.scheduler.runner import PollProgress, run_poll
from vakr.scheduler.steps import IcmpResult, PollContext, PollSteps, SnmpResult, StepRefusedError
from vakr.scheduler.targets import PollDefaults, target_for


class Refuses:
    """A session factory whose sessions never open, as on a lost socket."""

    def __init__(self, kind: SnmpErrorKind = SnmpErrorKind.TRANSPORT) -> None:
        """Choose why sessions fail.

        Args:
            kind: The collector-side kind of every failure.

        Returns:
            None

        Raises:
            None
        """
        self.kind = kind

    def open(self, target: object, settings: object) -> object:
        """Refuse the session.

        Args:
            target: Ignored.
            settings: Ignored.

        Returns:
            object: Never.

        Raises:
            SnmpSessionError: Always.
        """
        raise SnmpSessionError(SnmpError(self.kind, f"no socket ({target}, {settings})"))


def test_obs002_snmp_faults_name_the_device_and_a_raised_one_counts_once() -> None:
    """OBS-002, E.44 #13: Stage 1's session failure names its device; Stage 2's counts once.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """

    async def scenario() -> None:
        """Fail Stage 1 for want of a credential, then Stage 2's session.

        Args:
            None

        Returns:
            None

        Raises:
            None
        """
        async with lab([router(1)]) as sim:
            plans, tally = PlanBook(), FaultTally(now_us=lambda: 7)
            step = snmp_step(sim, plans, tally)
            bare = make_device(1, poll_address="127.0.0.1", credential_ref=None)
            await step.stage1(poll_ctx(make_target(bare)), fallback=False)
            device = make_device(1, poll_address="127.0.0.1", credential_ref=NAME)
            plans.adopt(device.id, await _plan(sim), device.created_at)
            ctx = poll_ctx(make_target(device))
            first = await step.stage1(ctx, fallback=False)
            step._factory = Refuses()  # ty: ignore[invalid-assignment]
            with pytest.raises(SnmpSessionError) as caught:
                await step.stage2(ctx, first)
            tally.step_error("snmp_stage2", ctx, caught.value)  # as the runner's on_error does
            period = tally.take_period()
            assert dict(period.counts) == {"snmp_session": 1, "snmp_stage2 SnmpSessionError": 1}
            assert list(period.devices) == ["dev001"]
            assert tally.lifetime["snmp_session"] == 2

    asyncio.run(scenario())


def test_sec015_a_stage2_refusal_lists_the_device_and_counts_no_fault() -> None:
    """SEC-015, E.51 #21: Stage 2 refused (a name that now resolves elsewhere) is the device's.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """

    async def scenario() -> None:
        """Answer Stage 1, then refuse Stage 2's session.

        Args:
            None

        Returns:
            None

        Raises:
            None
        """
        async with lab([router(1)]) as sim:
            plans, tally = PlanBook(), FaultTally(now_us=lambda: 7)
            step = snmp_step(sim, plans, tally)
            device = make_device(1, poll_address="127.0.0.1", credential_ref=NAME)
            plans.adopt(device.id, await _plan(sim), device.created_at)
            ctx = poll_ctx(make_target(device))
            first = await step.stage1(ctx, fallback=False)
            step._factory = Refuses(SnmpErrorKind.REFUSED)  # ty: ignore[invalid-assignment]
            with pytest.raises(StepRefusedError):
                await step.stage2(ctx, first)
            assert tally.take_period().total == 0
            assert dict(tally.take_device_period().counts) == {"snmp_refused": 1}

    asyncio.run(scenario())


def test_meta025_a_ping_device_adds_no_snmp_problem_and_disabled_no_poll() -> None:
    """META-025, OBS-002, E.44 #3: a Ping poll runs ICMP alone, so nothing SNMP is listed.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    tally = FaultTally(now_us=lambda: 7)

    class Steps:
        """ICMP answers; an SNMP step fails, so any call to one would be listed."""

        async def icmp(self, ctx: PollContext) -> IcmpResult:
            """Answer every probe.

            Args:
                ctx: The poll.

            Returns:
                IcmpResult: Five of five.

            Raises:
                None
            """
            assert ctx.target.strategy is ReachabilityStrategy.ICMP_ONLY
            return IcmpResult(5, 5)

        async def stage1(self, ctx: PollContext, fallback: bool) -> SnmpResult:
            """Fail.

            Args:
                ctx: The poll.
                fallback: Ignored.

            Returns:
                SnmpResult: Never.

            Raises:
                OSError: Always.
            """
            raise OSError(f"SNMP for {ctx.poll_id} ({fallback})")

        async def stage2(self, ctx: PollContext, stage1: SnmpResult) -> SnmpResult:
            """Fail.

            Args:
                ctx: The poll.
                stage1: Ignored.

            Returns:
                SnmpResult: Never.

            Raises:
                OSError: Always.
            """
            raise OSError(f"SNMP for {ctx.poll_id} ({stage1.status})")

    device = make_device(3, own_admin_state=AdminState.PING,
                         reachability=ReachabilityStrategy.SNMP_ONLY)  # fmt: skip
    target = target_for(device, PollDefaults(), CID)
    assert target is not None
    steps = PollSteps(Steps(), Steps(), tally.step_error)
    asyncio.run(run_poll(poll_ctx(target), steps, PollProgress(), lambda: 0))
    assert tally.take_period().total == 0
    assert tally.problems.latest(7) == []
    stopped = replace(device, own_admin_state=AdminState.DISABLED)
    assert target_for(stopped, PollDefaults(), CID) is None  # no poll, so nothing to list
