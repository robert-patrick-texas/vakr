"""Ports with a status and no counters, as a Catalyst 9300 has them (SNMP-010, E.75).

Its ``VLAN-*`` and ``StackSub-St*`` ports are up and answer no counter of any
width, but they do answer ``ifCounterDiscontinuityTime``. The simulated router's
subinterface and tunnel are made so here. The poll plan is kept as the collector
keeps it, in a ``PlanBook``.

Dependencies:
    asyncio; tests.simulators.snmp.simlab.

Example:
    $ uv run pytest tests/simulators/snmp/test_snmp_no_counters.py
"""

import asyncio
from dataclasses import replace
from datetime import UTC, datetime, timedelta

import pytest

from tests.simulators.snmp.agent_device import AgentDevice
from tests.simulators.snmp.iosxe_dataset import router
from tests.simulators.snmp.simlab import FAST, Lab, changes, lab, samples
from tests.simulators.snmp.snmprec import Record
from tests.unit.app.collector.col_fakes import make_device
from vakr.app.collector.plans import PlanBook
from vakr.app.collector.snmp_parts import stage2_status
from vakr.cli.snmp_poll_report import derive_rates, poll_report
from vakr.collectors.snmp import InterfaceSample, SnmpPollResult, plan_from_discovery, poll_device
from vakr.discovery import discover
from vakr.discovery.mib import IF_COLUMNS, IFX_COLUMNS
from vakr.domain.quality import Quality
from vakr.ports.clock import ManualClock
from vakr.scheduler.steps import StepStatus

BARE = (11, 13)  # Tunnel10 and the subinterface: up/up
TICKS = 1328  # their ifCounterDiscontinuityTime, as a real switch had it
STATUS = {"ifDescr", "ifType", "ifMtu", "ifSpeed", "ifPhysAddress", "ifAdminStatus",
          "ifOperStatus", "ifLastChange", "ifName", "ifHighSpeed", "ifAlias"}  # fmt: skip
COUNTER_COLUMNS = [oid for n, oid in (IF_COLUMNS | IFX_COLUMNS).items() if n not in STATUS]
AT = datetime(2026, 10, 20, tzinfo=UTC)
WEEK = timedelta(days=7)
DEVICE = make_device(1).id
MISSING = ("in_octets", "out_octets", "in_packets", "out_packets", "in_errors", "out_errors")


def strip(device: AgentDevice, ports: tuple[int, ...] = BARE) -> None:
    """Take every counter of some ports away; the status and the discontinuity time stay.

    Args:
        device: The simulated device.
        ports: ifIndexes.

    Returns:
        None

    Raises:
        None
    """
    for column in COUNTER_COLUMNS:
        for index in ports:
            device.remove((*column, index))
    for index in ports:
        device.set(Record((*IFX_COLUMNS["ifCounterDiscontinuityTime"], index), "67", str(TICKS)))


def asked(device: AgentDevice) -> set[int]:
    """List the ports whose counters the agent was asked for, and forget the requests.

    Args:
        device: The simulated device.

    Returns:
        set[int]: ifIndexes.

    Raises:
        None
    """
    found = {oid[-1] for _, oids in device.seen for oid in oids if oid[:-1] in COUNTER_COLUMNS}
    device.seen.clear()
    return found


async def polls(
    sim: Lab, clock: ManualClock, book: PlanBook, count: int
) -> list[tuple[SnmpPollResult, set[int]]]:
    """Poll as the collector does: one minute apart, each poll teaching the next.

    Args:
        sim: The lab.
        clock: Its clock.
        book: The working plans; a device without one is discovered first.
        count: How many polls.

    Returns:
        list: Each poll, and the ports whose counters it asked for.

    Raises:
        None
    """
    ((name, device),) = sim.devices.items()
    done = []
    async with sim.factory.open(sim.target(name), FAST) as session:
        if not book.has(DEVICE):
            book.adopt(DEVICE, plan_from_discovery(await discover(session, clock)), AT)
        for _ in range(count):
            device.seen.clear()
            result = await poll_device(session, book.plan(DEVICE), clock)
            book.learn(DEVICE, changes(result))
            done.append((result, asked(device)))
            clock.advance(timedelta(seconds=60))
    return done


def bare_samples(result: SnmpPollResult) -> list[InterfaceSample]:
    """Return the samples of the bare ports, without the times: taken, and of discontinuity.

    Args:
        result: A poll.

    Returns:
        list[InterfaceSample]: In plan order.

    Raises:
        None
    """
    return [replace(s, sampled_at=AT, sampled_monotonic=0.0, discontinuity_ticks=None)
            for s in samples(result) if s.if_index in BARE]  # fmt: skip


def test_snmp_010_ports_without_counters_cost_no_request_and_keep_their_sample() -> None:
    """SNMP-010, DISC-009, E.75: two polls teach it, and the sample does not change with it.

    The third poll asks for no counter of the two ports, and its samples of them
    have the values, the missing fields and the flags that an answer gave. After
    the re-probe interval vakr asks again.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """

    async def scenario() -> None:
        """Discover, poll four times, then once after the re-probe.

        Args:
            None

        Returns:
            None

        Raises:
            None
        """
        clock, book = ManualClock(AT, 5_000.0), PlanBook()
        async with lab([router(1)], clock) as sim:
            ((_, device),) = sim.devices.items()
            strip(device)
            first, second, third, fourth = await polls(sim, clock, book, 4)
            assert first[1] == second[1] > set(BARE)
            assert third[1] == fourth[1] == first[1] - set(BARE)
            assert third[0].stats.requests < second[0].stats.requests
            assert {s.discontinuity_ticks for s in samples(first[0]) if s.if_index in BARE} == {
                TICKS
            }
            learned = bare_samples(first[0])
            assert [s.if_index for s in learned] == list(BARE)
            for sample in learned:
                assert sample.missing == MISSING
                assert sample.quality == (Quality.MISSING_FIELDS | Quality.IN_DISCARDS_UNSUPPORTED
                                          | Quality.OUT_DISCARDS_UNSUPPORTED)  # fmt: skip
                assert (sample.in_octets, sample.out_errors, sample.in_discards) == (None,) * 3
            for result, _ in (second, third, fourth):
                assert bare_samples(result) == learned
                assert result.quality == first[0].quality
                order = [s.if_index for s in samples(result)]
                assert order == sorted(order)
            assert third[0].stage2 is not None
            assert stage2_status(third[0].stage2) is StepStatus.OK
            assert book.reprobe_expired(AT + WEEK, WEEK) == 1
            ((_, again),) = await polls(sim, clock, book, 1)
            assert again == first[1]

    asyncio.run(scenario())


@pytest.mark.parametrize("fault", ["lost", "one"])
def test_snmp_010_a_lost_answer_or_one_counter_teaches_nothing(fault: str) -> None:
    """SNMP-010, E.75: silence is no answer, and a port with one counter is asked for it.

    Args:
        fault: ``lost``: no counter request is answered; ``one``: the ports have ``ifInErrors``.

    Returns:
        None

    Raises:
        None
    """

    async def scenario() -> None:
        """Poll three times with the fault in place.

        Args:
            None

        Returns:
            None

        Raises:
            None
        """
        clock, book = ManualClock(AT, 5_000.0), PlanBook()
        async with lab([router(1)], clock) as sim:
            ((name, device),) = sim.devices.items()
            strip(device)
            async with sim.factory.open(sim.target(name), FAST) as session:
                book.adopt(DEVICE, plan_from_discovery(await discover(session, clock)), AT)
            if fault == "lost":
                device.faults.drop_subtrees = tuple(COUNTER_COLUMNS)
            else:
                for index in BARE:
                    device.set(Record((*IF_COLUMNS["ifInErrors"], index), "65", "7"))
            for result, ports in await polls(sim, clock, book, 3):
                assert "counters" not in {c.capability for c in changes(result)}
                assert fault == "lost" or ports >= set(BARE)  # silence ends the asking early
            assert all(entry.counters for entry in book.plan(DEVICE).interfaces)
            errors = [s.in_errors for s in bare_samples(result)]
            assert errors == ([None, None] if fault == "lost" else [7, 7])

    asyncio.run(scenario())


def test_snmp_010_a_port_made_again_between_the_stages_is_asked_at_the_next_poll() -> None:
    """SNMP-010, E.75: one poll without any counter is not proof; a real port keeps its data.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """

    async def scenario() -> None:
        """Take a port's counters away for one poll in each two.

        Args:
            None

        Returns:
            None

        Raises:
            None
        """
        clock, book = ManualClock(AT, 5_000.0), PlanBook()
        async with lab([router(1)], clock) as sim:
            ((_, device),) = sim.devices.items()
            await polls(sim, clock, book, 1)
            kept = {o: r for o, r in device._records.items() if o[:-1] in COUNTER_COLUMNS}
            for _ in range(2):
                strip(device, (1,))
                ((gone, _),) = await polls(sim, clock, book, 1)
                assert "counters" in {c.capability for c in changes(gone)}
                for record in kept.values():
                    device.set(record)
                ((back, ports),) = await polls(sim, clock, book, 1)
                assert 1 in ports
                assert samples(back)[0].in_octets is not None

    asyncio.run(scenario())


def test_snmp_010_a_device_with_no_counters_at_all_still_ends_its_poll_well() -> None:
    """SNMP-010, E.75: with nothing left to ask, Stage 2 is no missing answer.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """

    async def scenario() -> None:
        """Poll a router whose ports all lack counters.

        Args:
            None

        Returns:
            None

        Raises:
            None
        """
        clock, book = ManualClock(AT, 5_000.0), PlanBook()
        async with lab([router(1)], clock) as sim:
            ((_, device),) = sim.devices.items()
            strip(device, tuple(range(1, 14)))
            *_, (third, ports) = await polls(sim, clock, book, 3)
        assert ports == set()
        assert third.stage2 is not None
        assert third.stage2.stats.requests == 0
        assert len(samples(third)) == 10
        assert stage2_status(third.stage2) is StepStatus.OK

    asyncio.run(scenario())


@pytest.mark.parametrize("had", [False, True])
def test_rate_003_a_port_without_counters_is_never_called_a_reset(had: bool) -> None:
    """RATE-003, SNMP-010, E.75: nobody reset the counters of a port that has none.

    Args:
        had: False: the ports never had counters, as ``vakr snmp poll --rate-after``
            sees them in its second poll. True: they had them in the first poll, which
            stays the baseline while the collector polls on.

    Returns:
        None

    Raises:
        None
    """

    async def scenario() -> None:
        """Compare the first poll with one that asks the ports for no counter.

        Args:
            None

        Returns:
            None

        Raises:
            None
        """
        clock = ManualClock(AT, 5_000.0)
        async with lab([router(1)], clock) as sim:
            ((name, device),) = sim.devices.items()
            for index in BARE:
                oid = (*IFX_COLUMNS["ifCounterDiscontinuityTime"], index)
                device.set(Record(oid, "67", str(TICKS)))
            if not had:
                strip(device)
            async with sim.factory.open(sim.target(name), FAST) as session:
                found = await discover(session, clock)
                plan = plan_from_discovery(found)
                first = last = await poll_device(session, plan, clock)
                strip(device)
                for _ in range(2 if had else 1):
                    plan = plan.with_changes(changes(last))
                    asked(device)
                    clock.advance(timedelta(seconds=60))
                    last = await poll_device(session, plan, clock)
                assert not asked(device) & set(BARE)
        rates = derive_rates(found, first, last)
        for index in BARE:
            assert Quality.MISSING_FIELDS in rates[index].quality
            assert Quality.BASELINE_DISCONTINUITY not in rates[index].quality
        assert "reset this interface's counters" not in "\n".join(
            poll_report(found, [first, last], "net")
        )

    asyncio.run(scenario())
