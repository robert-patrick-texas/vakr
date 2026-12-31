"""What the collector says of an incomplete discovery (DISC-008, OBS-002, E.75).

vakr's real runner, adapter and fault tally discover the in-process agent. A
path that loses long answers cuts a table short; everything else is whole.

Dependencies:
    tests.simulators.snmp.simlab: The in-process agent.
    vakr.app.collector: The runner, the tally and the events.

Example:
    $ uv run pytest tests/unit/app/collector/test_col_discovery_events.py
"""

import asyncio
import logging
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from tests.integration.collector.collector_lab import LabInventory, make_root
from tests.simulators.snmp.agent_device import AgentDevice
from tests.simulators.snmp.iosxe_dataset import IP_ADDRESS_ENTRY, router
from tests.simulators.snmp.simlab import FAST, Lab, lab
from tests.simulators.snmp.snmprec import Record
from tests.unit.app.collector.col_fakes import make_device, make_target
from vakr.app.collector.build import build_parts
from vakr.app.collector.discovery_attempt import FAILED, OK, Attempt
from vakr.app.collector.discovery_due import Outcome
from vakr.app.collector.discovery_events import announce
from vakr.app.collector.discovery_manual import ManualDiscoveryRunner
from vakr.app.collector.plans import PlanBook
from vakr.app.collector.service import CollectorService
from vakr.app.collector.tally import FaultTally
from vakr.app.collector.timings import ServiceTimings
from vakr.collectors.snmp.config import SnmpConfig
from vakr.discovery import DiscoveryResult
from vakr.discovery.mib import IF_COLUMNS, IFX_COLUMNS
from vakr.discovery.model import SubtableResult, SubtableStatus, SystemFacts
from vakr.domain.enums import AdminState
from vakr.domain.inventory import Device
from vakr.operations.runs import result_of
from vakr.ports.clock import SystemClock
from vakr.ports.snmp import SnmpError, SnmpErrorKind, SnmpStats

AT = datetime(2026, 10, 20, tzinfo=UTC)
ALIAS, DESCR = IFX_COLUMNS["ifAlias"], IF_COLUMNS["ifDescr"]
SYS_CONTACT, IP_MIB = (1, 3, 6, 1, 2, 1, 1, 4, 0), (1, 3, 6, 1, 2, 1, 4)


def events(caplog: pytest.LogCaptureFixture) -> list[str]:
    """List the event IDs of the discovery runner's lines, oldest first.

    Args:
        caplog: Captured log records.

    Returns:
        list[str]: Such as ``discovery.incomplete``.

    Raises:
        None
    """
    ids = [getattr(r, "event_id", "") for r in caplog.records]
    return [i for i in ids if i.startswith("discovery.")]


def runner_for(sim: Lab, device: Device, tally: FaultTally) -> ManualDiscoveryRunner:
    """Build the collector's runner for one simulated device.

    Args:
        sim: The lab.
        device: The device.
        tally: Takes the problems, as the service wires it.

    Returns:
        ManualDiscoveryRunner: The runner, with the device planned.

    Raises:
        None
    """
    runner = ManualDiscoveryRunner(LabInventory([device]), sim.factory, PlanBook(), SystemClock(),
                                   ServiceTimings(), "lab")  # fmt: skip
    runner.config = SnmpConfig(sim.port, FAST, timedelta(days=1), timedelta(days=7))
    runner.device_fault = tally.device_fault
    runner.replan([make_target(device)])
    return runner


def test_disc_008_three_incomplete_discoveries_say_so_once_and_the_end_once(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """DISC-008, E.75: one warning, a second one when other columns fail, one line at the end.

    The Health page's row counts each run. A manual rediscovery calls the same
    runs partial, and no other one.

    Args:
        caplog: Captured log records.

    Returns:
        None

    Raises:
        None
    """
    caplog.set_level(logging.INFO, logger="vakr.app.collector.discovery")

    async def scenario() -> list[Attempt]:
        """Discover six times: whole, cut three times, cut otherwise, whole.

        Args:
            None

        Returns:
            list[Attempt]: The attempts.

        Raises:
            None
        """
        async with lab([router(1)]) as sim:
            ((name, agent),) = sim.devices.items()
            device = make_device(1, poll_address="127.0.0.1", credential_ref=name)
            runner, target = runner_for(sim, device, tally), make_target(device)
            done = []
            for silent in ((), (ALIAS,), (ALIAS,), (ALIAS,), (ALIAS, DESCR), ()):
                agent.faults.drop_subtrees = silent
                done.append(await runner._discover(target))
            return done

    tally = FaultTally(now_us=lambda: 7)
    done = asyncio.run(scenario())
    assert [d.status for d in done] == [OK] * 6
    assert events(caplog) == ["discovery.incomplete"] * 2 + ["discovery.complete_again"]
    first, second, _ = (r.getMessage() for r in caplog.records)
    assert first.startswith("discovery of dev001 is incomplete, in ifXTable (ifAlias): no answer")
    assert "vakr keeps the values it had" in first
    assert "ifTable (ifDescr), ifXTable (ifAlias)" in second
    assert {(p.device, p.what, p.count) for p in tally.problems.latest(7)} == {
        ("dev001", "discovery incomplete (ifXTable)", 3),
        ("dev001", "discovery incomplete (ifTable, ifXTable)", 1),
    }
    assert tally.take_period().total == 0  # never the collector's trouble (E.44)
    partial = [result_of(d.found, (), 0).partial for d in done if d.found is not None]
    assert partial == [False, True, True, True, True, False]


def no_prefix(agent: AgentDevice) -> None:
    """Take the prefix of each address away, as healthy devices do for some.

    Args:
        agent: The simulated device.

    Returns:
        None

    Raises:
        None
    """
    for oid in [o for o in agent._oids if o[: len(IP_ADDRESS_ENTRY)] == IP_ADDRESS_ENTRY]:
        if oid[len(IP_ADDRESS_ENTRY)] == 5:
            agent.set(Record(oid, "6", "0.0"))


@pytest.mark.parametrize("change", [
    no_prefix, lambda agent: agent.remove(SYS_CONTACT), lambda agent: agent.remove(IP_MIB),
], ids=["no-prefix", "no-contact", "no-addresses"])  # fmt: skip
def test_disc_008_a_healthy_device_is_never_called_incomplete(
    caplog: pytest.LogCaptureFixture, change: Callable[[AgentDevice], None]
) -> None:
    """DISC-008, E.75: missing values, an absent table and a skipped ipAddrTable are normal.

    Args:
        caplog: Captured log records.
        change: What the device lacks.

    Returns:
        None

    Raises:
        None
    """
    caplog.set_level(logging.INFO, logger="vakr.app.collector.discovery")

    async def scenario() -> Attempt:
        """Discover the device once.

        Args:
            None

        Returns:
            Attempt: The attempt.

        Raises:
            None
        """
        async with lab([router(1)]) as sim:
            ((name, agent),) = sim.devices.items()
            change(agent)
            device = make_device(1, poll_address="127.0.0.1", credential_ref=name)
            return await runner_for(sim, device, tally)._discover(make_target(device))

    tally = FaultTally(now_us=lambda: 7)
    done = asyncio.run(scenario())
    assert done.ok
    assert done.found is not None
    assert not result_of(done.found, (), 0).partial
    assert (events(caplog), tally.problems.latest(7)) == ([], [])


def cut(kind: SnmpErrorKind) -> Attempt:
    """Build an answered discovery whose ``ifXTable`` stopped with one kind of error.

    Args:
        kind: The error's kind.

    Returns:
        Attempt: The attempt.

    Raises:
        None
    """
    table = SubtableResult("ifXTable", SubtableStatus.PARTIAL, 9, ("ifAlias",),
                           SnmpError(kind, "why"))  # fmt: skip
    found = DiscoveryResult("x:161", AT, AT, 0.1, SystemFacts(), (), (table,), SnmpStats(1, 1))
    return Attempt(OK, found=found)


def test_obs_002_what_is_not_the_devices_trouble_gets_no_row(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """OBS-002, invariant 2, E.75: our own socket and a maintenance are logged, never listed.

    A discovery that got no result in between changes nothing of what is known.

    Args:
        caplog: Captured log records.

    Returns:
        None

    Raises:
        None
    """
    caplog.set_level(logging.INFO, logger="vakr.app.collector.discovery")
    rows: list[tuple[str, str]] = []
    timeout = cut(SnmpErrorKind.TIMEOUT)

    def tell(outcome: Outcome, done: Attempt, maintenance: bool = False) -> None:
        """Announce one attempt.

        Args:
            outcome: The device's outcomes so far.
            done: The attempt.
            maintenance: Whether the device is in maintenance.

        Returns:
            None

        Raises:
            None
        """
        device = make_device(
            1, **({"own_admin_state": AdminState.MAINTENANCE} if maintenance else {})
        )
        announce(outcome, make_target(device), done, 3600,
                 lambda what, device: rows.append((what, device)))  # fmt: skip

    tell(Outcome(), cut(SnmpErrorKind.TRANSPORT))
    tell(Outcome(), timeout, maintenance=True)
    assert (events(caplog), rows) == (["discovery.incomplete"] * 2, [])
    caplog.clear()
    seen = Outcome()
    for done in (timeout, Attempt(FAILED, "no answer"), timeout):
        tell(seen, done)
    assert events(caplog) == ["discovery.incomplete", "discovery.no_result"]
    assert rows == [("discovery incomplete (ifXTable)", "dev001")] * 2


def test_obs_002_the_service_lists_incomplete_discoveries(tmp_path: Path) -> None:
    """OBS-002, E.75: the running collector's runner tells its own tally.

    Args:
        tmp_path: The relocated install.

    Returns:
        None

    Raises:
        None
    """

    async def scenario() -> None:
        """Build the service, and report a discovery to it.

        Args:
            None

        Returns:
            None

        Raises:
            None
        """
        parts = await build_parts(make_root(tmp_path, 1161))
        service = CollectorService(parts)
        device = make_device(1)
        service.discovery.replan([make_target(device)])
        service.discovery._settle(make_target(device), cut(SnmpErrorKind.TIMEOUT))
        (row,) = service.tally.problems.latest(service.tally.now_us())
        await parts.spool.close()
        await parts.close()
        assert (row.device, row.what) == ("dev001", "discovery incomplete (ifXTable)")

    asyncio.run(scenario())
