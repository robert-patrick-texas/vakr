"""ICMP-T05: ``snmp_fallback`` against the SNMP simulator (ICMP-013, ICMP-014, SNMP-013, E.25 #5).

A poll under ``snmp_fallback`` gets 0 of 5 ICMP replies, then makes its one
low-cost Stage 1 request to the in-process SNMP agent, which answers. ICMP
stays failed (``UNREACHABLE``), SNMP is ``RESPONDING``, and the device reads
"ICMP lost, SNMP OK" (E.2 row 5): SNMP proves management reachability, and
never turns the ICMP loss into success. The poll runs through the real
scheduler, the collector's ICMP and SNMP steps, and PySNMP.

Dependencies:
    pytest; tests.simulators.snmp.simlab (the agent, unchanged);
    tests.unit.app.collector.col_fakes (a scripted prober); vakr.scheduler; vakr.logic.status.

Example:
    $ uv run pytest tests/simulators/snmp/test_snmp_fallback_icmp_t05.py
"""

import asyncio
from datetime import timedelta

from tests.simulators.snmp.iosxe_dataset import router
from tests.simulators.snmp.simlab import FAST, lab
from tests.unit.app.collector.col_fakes import ScriptedProber, make_device, make_target, poll_ctx
from vakr.app.collector.baselines import BaselineStore
from vakr.app.collector.icmp_step import CollectorIcmpStep
from vakr.app.collector.plans import PlanBook
from vakr.app.collector.snmp_step import CollectorSnmpStep
from vakr.app.collector.tally import FaultTally
from vakr.collectors.icmp.cycle import IcmpCollector
from vakr.collectors.icmp.settings import IcmpSettings
from vakr.collectors.snmp.config import SnmpConfig
from vakr.domain.enums import IcmpState, ReachabilityStrategy, SnmpState, StatusBucket
from vakr.domain.observations import IcmpObservation, SnmpDeviceObservation
from vakr.logic.status import device_status
from vakr.logic.status_table import StatusEvidence
from vakr.ports.clock import SystemClock
from vakr.scheduler.machine import Phase
from vakr.scheduler.runner import PollProgress, run_poll
from vakr.scheduler.steps import PollSteps, StepStatus

NAME = "rtr-sim-001"
LOST: list[int | str] = [-1] * 5
"""Five probes, no reply (E.1: 0 of 5 is UNREACHABLE)."""


def _now_us() -> int:
    """Return monotonic microseconds for the runner.

    Args:
        None

    Returns:
        int: The time.

    Raises:
        None
    """
    return round(SystemClock().monotonic() * 1e6)


def test_icmp_t05_no_ping_replies_then_snmp_success_stays_icmp_failed_snmp_reachable() -> None:
    """ICMP-T05, ICMP-013: 0/5 ICMP, then the fallback's SNMP answer; ICMP stays failed.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """

    async def scenario() -> PollProgress:
        """Poll the simulated router once under ``snmp_fallback``.

        Args:
            None

        Returns:
            PollProgress: What the poll recorded.

        Raises:
            None
        """
        async with lab([router(1)]) as sim:
            tally = FaultTally()
            icmp = CollectorIcmpStep(IcmpCollector(ScriptedProber(LOST), IcmpSettings()), tally)
            config = SnmpConfig(sim.port, FAST, timedelta(days=1), timedelta(days=7))
            snmp = CollectorSnmpStep(sim.factory, config, PlanBook(), BaselineStore(),
                                     SystemClock(), tally, "boot")  # fmt: skip
            device = make_device(1, poll_address="127.0.0.1", credential_ref=NAME)
            target = make_target(device, ReachabilityStrategy.SNMP_FALLBACK)
            progress = PollProgress()
            await run_poll(poll_ctx(target), PollSteps(icmp, snmp), progress, _now_us)
            return progress

    progress = asyncio.run(scenario())
    assert [s.phase for s in progress.steps] == [Phase.ICMP, Phase.FALLBACK]
    assert all(s.status is StepStatus.OK for s in progress.steps)
    (ping,) = [o for o in progress.observations if isinstance(o, IcmpObservation)]
    (agent,) = [o for o in progress.observations if isinstance(o, SnmpDeviceObservation)]
    assert (ping.state, agent.state) == (IcmpState.UNREACHABLE, SnmpState.RESPONDING)
    evidence = StatusEvidence(ping.state, agent.state, agent.timestamp,
                              strategy=ReachabilityStrategy.SNMP_FALLBACK)  # fmt: skip
    status = device_status(evidence, agent.timestamp)
    assert (status.row, status.label, status.bucket) == (5, "ICMP lost, SNMP OK",
                                                         StatusBucket.ATTENTION)  # fmt: skip
