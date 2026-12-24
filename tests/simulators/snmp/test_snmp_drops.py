"""Dropped packets read from an agent: asked for, learned as absent, or lost (E.57; SNMP-010).

vakr's real adapter and collectors poll the in-process agent, on a manual
clock, so each value is exact.

Dependencies:
    asyncio; tests.simulators.snmp.simlab.

Example:
    $ uv run pytest tests/simulators/snmp/test_snmp_drops.py
"""

import asyncio
from dataclasses import replace
from datetime import UTC, datetime, timedelta

from tests.simulators.snmp.iosxe_dataset import router
from tests.simulators.snmp.simlab import FAST, changes, lab, samples
from vakr.collectors.snmp import InterfacePlan, PollPlan, SnmpPollResult, poll_device
from vakr.collectors.snmp.poll import snmp_state
from vakr.discovery.mib import IF_COLUMNS
from vakr.domain.enums import SnmpState
from vakr.domain.quality import DISCARD_FLAGS, Quality
from vakr.ports.clock import ManualClock
from vakr.ports.snmp import Oid

UP_UP = (1, 2, 5, 6, 8, 9, 10, 11, 12, 13)
DROPS = (IF_COLUMNS["ifInDiscards"], IF_COLUMNS["ifOutDiscards"])


def _asked(seen: list[tuple[str, tuple[Oid, ...]]]) -> set[int]:
    """List the ports whose drops the agent was asked for.

    Args:
        seen: The agent's requests.

    Returns:
        set[int]: ifIndexes.

    Raises:
        None
    """
    return {oid[-1] for _, oids in seen for oid in oids if oid[:-1] in DROPS}


def test_e57_stage_2_reads_drops_and_two_ports_share_a_request() -> None:
    """E.57 #1, #5, SNMP-017: 13 objects a port, two ports in a request of 30, and exact counts.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """

    async def scenario() -> tuple[SnmpPollResult, SnmpPollResult, list[int]]:
        """Poll twice, 60 s apart.

        Args:
            None

        Returns:
            tuple: Both polls, and the sizes of the first poll's Stage 2 requests.

        Raises:
            None
        """
        c = ManualClock(datetime(2026, 10, 20, tzinfo=UTC), 5_000.0)
        plan = PollPlan(tuple(InterfacePlan(i) for i in (1, 2, 5, 6)))
        async with lab([router(1)], c) as sim:
            device = sim.devices["rtr-sim-001"]
            async with sim.factory.open(sim.target("rtr-sim-001"), FAST) as session:
                first = await poll_device(session, plan, c)
                sizes = [len(oids) for _, oids in device.seen[1:]]
                assert _asked(list(device.seen)) == {1, 2, 5, 6}
                c.advance(timedelta(seconds=60))
                return first, await poll_device(session, plan, c), sizes

    first, second, sizes = asyncio.run(scenario())
    assert sizes == [26, 26]
    one, later = samples(first)[0], samples(second)[0]
    assert one.in_discards == 0  # a measured zero
    assert one.out_discards is not None
    assert later.out_discards == one.out_discards + 2 * 60  # the port drops 2 packets a second
    assert not one.quality & DISCARD_FLAGS


def test_e57_an_agent_without_the_counters_is_learned_and_not_asked_again() -> None:
    """E.57 #3, #4, SNMP-010: "not supported" on the sample, nothing missing, quiet on the device.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """

    async def scenario() -> tuple[SnmpPollResult, SnmpPollResult, set[int], set[int]]:
        """Poll, learn, poll again, then poll after a re-probe.

        Args:
            None

        Returns:
            tuple: The first two polls, and the ports asked for drops in the second and third.

        Raises:
            None
        """
        spec = router(1)
        spec = replace(spec, ports=tuple(replace(p, drops=False) for p in spec.ports))
        c = ManualClock(datetime(2026, 10, 20, tzinfo=UTC), 5_000.0)
        plan = PollPlan(tuple(InterfacePlan(i, discontinuity=False) for i in (1, 2, 5)))
        async with lab([spec], c) as sim:
            device = sim.devices["rtr-sim-001"]
            async with sim.factory.open(sim.target("rtr-sim-001"), FAST) as session:
                first = await poll_device(session, plan, c)
                plan = plan.with_changes(changes(first))
                device.seen.clear()
                second = await poll_device(session, plan, c)
                again = _asked(list(device.seen))
                device.seen.clear()
                await poll_device(session, plan.reprobe(), c)
                return first, second, again, _asked(list(device.seen))

    first, second, again, reprobed = asyncio.run(scenario())
    lacks = Quality.IN_DISCARDS_UNSUPPORTED | Quality.OUT_DISCARDS_UNSUPPORTED
    assert {(x.if_index, x.capability) for x in changes(first)} == {
        (i, name) for i in (1, 2, 5) for name in ("in_discards", "out_discards")
    }
    for result in (first, second):
        for sample in samples(result):
            assert (sample.in_discards, sample.out_discards) == (None, None)  # never 0
            assert (sample.quality, sample.missing) == (lacks, ())
            assert sample.in_octets is not None
        assert result.quality == Quality.NONE  # no lasting warning on the device
        assert snmp_state(result) is SnmpState.RESPONDING
    assert (again, reprobed) == (set(), {1, 2, 5})


def test_e57_one_counter_of_the_two_is_learned_and_the_sample_is_whole() -> None:
    """E.57 #3, SNMP-010: an agent with inbound drops alone gives no lasting warning.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """

    async def scenario() -> tuple[SnmpPollResult, SnmpPollResult, list[Oid]]:
        """Poll an agent that has no ``ifOutDiscards``, learn, and poll again.

        Args:
            None

        Returns:
            tuple: Both polls, and what the second one asked of the two counters.

        Raises:
            None
        """
        c = ManualClock(datetime(2026, 10, 20, tzinfo=UTC), 5_000.0)
        plan = PollPlan((InterfacePlan(2),))
        async with lab([router(1)], c) as sim:
            device = sim.devices["rtr-sim-001"]
            device.remove(DROPS[1])
            async with sim.factory.open(sim.target("rtr-sim-001"), FAST) as session:
                first = await poll_device(session, plan, c)
                device.seen.clear()
                second = await poll_device(session, plan.with_changes(changes(first)), c)
        asked = [oid[:-1] for _, oids in device.seen for oid in oids if oid[:-1] in DROPS]
        return first, second, asked

    first, second, asked = asyncio.run(scenario())
    assert [(x.if_index, x.capability, x.supported) for x in changes(first)] == [
        (2, "out_discards", False)
    ]
    for result in (first, second):
        (sample,) = samples(result)
        assert (sample.in_discards, sample.out_discards) == (0, None)
        assert (sample.missing, sample.quality) == ((), Quality.OUT_DISCARDS_UNSUPPORTED)
        assert result.quality == Quality.NONE  # no "some SNMP fields were missing"
    assert asked == [DROPS[0]]
