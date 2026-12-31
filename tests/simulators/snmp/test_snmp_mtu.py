"""Discovery and polling on a path that drops every packet over its MTU (SNMP-017, E.74).

The simulated switch answers in full, and the path loses each answer larger
than an IPv4 packet of 1400 bytes can carry, as an IPsec tunnel does that
drops fragments. Before E.74 the walk of the port descriptions was lost there.

Dependencies:
    tests.simulators.snmp.simlab: The agent and the real adapter.

Example:
    $ uv run pytest tests/simulators/snmp/test_snmp_mtu.py
"""

import asyncio
import ipaddress
from dataclasses import replace

import pytest

from tests.simulators.snmp.iosxe_dataset import IP_ADDRESS_ENTRY, router, switch
from tests.simulators.snmp.simlab import FAST, lab, samples
from tests.simulators.snmp.snmprec import Record
from vakr.collectors.snmp import poll_device
from vakr.collectors.snmp.plan import plan_from_discovery
from vakr.discovery import discover
from vakr.ports.clock import SystemClock

LIMIT = 1372
ALIAS = (1, 3, 6, 1, 2, 1, 31, 1, 1, 1, 18)
SYSTEM = (1, 3, 6, 1, 2, 1, 1)


@pytest.mark.parametrize(("octets", "lost"), [(64, False), (240, True)])
def test_snmp_017_long_port_descriptions_cross_a_path_that_drops_fragments(
    octets: int, lost: bool
) -> None:
    """SNMP-017, DISC-008: every description arrives; only very long ones cost a timeout.

    Args:
        octets: Length of each description after the first 20, which are blank.
        lost: Whether the first long answer is expected to be lost.

    Returns:
        None

    Raises:
        None
    """

    async def scenario() -> None:
        """Discover the switch.

        Args:
            None

        Returns:
            None

        Raises:
            None
        """
        async with lab([switch(1)]) as sim:
            ((name, device),) = sim.devices.items()
            device.faults.path_limit = LIMIT
            async with sim.factory.open(sim.target(name), FAST) as session:
                ports = sorted(
                    i.if_index for i in (await discover(session, SystemClock())).interfaces
                )
                assert len(ports) > 40
                for place, index in enumerate(ports):
                    text = "" if place < 20 else f"{index:06d}".ljust(octets, "x")
                    device.set(Record((*ALIAS, index), "4", text))
                before = session.stats
                found = await discover(session, SystemClock())
                spent = session.stats - before
        assert found.complete
        aliases = [i.if_alias or "" for i in sorted(found.interfaces, key=lambda i: i.if_index)]
        assert [len(a) for a in aliases] == [0] * 20 + [octets] * (len(ports) - 20)
        assert (spent.timeouts, spent.size_reductions) == ((2, 1) if lost else (0, 0))

    asyncio.run(scenario())


@pytest.mark.parametrize(("mtu", "path"), [(1400, 1372), (1280, 1252)])
@pytest.mark.parametrize("ipv4", [25, 0], ids=["ipv4-first", "ipv6-only"])
def test_snmp_017_the_address_table_crosses_a_path_that_drops_fragments(
    ipv4: int, mtu: int, path: int
) -> None:
    """SNMP-017, DISC-006, DISC-008, E.75: IPv6 rows are longer than the IPv4 rows before them.

    A router with 25 IPv4 and 20 IPv6 addresses lost the end of ``ipAddressPrefix``:
    the walk went by its short rows, and asked for 25 of the long ones.

    Args:
        ipv4: IPv4 addresses before the 20 IPv6 addresses.
        mtu: ``snmp.mtu``.
        path: The largest answer that arrives.

    Returns:
        None

    Raises:
        None
    """
    v4 = [ipaddress.ip_interface(f"198.51.100.{n}/24") for n in range(1, ipv4 + 1)]
    v6 = [ipaddress.ip_interface(f"2001:db8:cafe:{n:x}:a8bb:ccff:fe00:{n:x}/64")
          for n in range(240, 260)]  # fmt: skip

    async def scenario() -> None:
        """Discover the router.

        Args:
            None

        Returns:
            None

        Raises:
            None
        """
        async with lab([router(1)]) as sim:
            ((name, device),) = sim.devices.items()
            device.remove(IP_ADDRESS_ENTRY)
            for one in (*v4, *v6):
                packed, net = tuple(one.ip.packed), tuple(one.network.network_address.packed)
                kind = (1 if one.version == 4 else 2, len(packed))
                pointer = (1, 3, 6, 1, 2, 1, 4, 32, 1, 5, 1, *kind, *net, one.network.prefixlen)
                for column, tag, value in ((3, "2", "1"), (4, "2", "1"),
                                           (5, "6", ".".join(map(str, pointer)))):  # fmt: skip
                    device.set(Record((*IP_ADDRESS_ENTRY, column, *kind, *packed), tag, value))
            device.faults.path_limit = path
            async with sim.factory.open(sim.target(name), replace(FAST, mtu=mtu)) as session:
                found = await discover(session, SystemClock())
        assert found.incomplete_tables == ()
        assert (found.stats.timeouts, found.stats.size_reductions) == (0, 0)
        assert set(found.interfaces[0].addresses) >= {str(a) for a in (*v4, *v6)}

    asyncio.run(scenario())


@pytest.mark.parametrize(("mtu", "path"), [(1400, 1372), (1280, 1252)])
def test_snmp_017_polls_and_the_system_group_stay_inside_the_mtu(mtu: int, path: int) -> None:
    """SNMP-017: the largest ``snmp.max_varbinds`` and the four texts of the system group fit.

    Args:
        mtu: ``snmp.mtu``.
        path: The largest answer that arrives.

    Returns:
        None

    Raises:
        None
    """

    async def scenario() -> None:
        """Discover and poll the switch with 100 varbinds a request.

        Args:
            None

        Returns:
            None

        Raises:
            None
        """
        clock = SystemClock()
        async with lab([switch(1)]) as sim:
            ((name, device),) = sim.devices.items()
            for arc in (1, 4, 5, 6):  # sysDescr, sysContact, sysName, sysLocation
                device.set(Record((*SYSTEM, arc, 0), "4", "y" * 255))
            device.faults.path_limit = path
            settings = replace(FAST, max_varbinds=100, max_repetitions=100, mtu=mtu)
            async with sim.factory.open(sim.target(name), settings) as session:
                found = await discover(session, clock)
                device.answer_sizes.clear()
                polled = await poll_device(session, plan_from_discovery(found), clock)
        assert found.complete
        assert len(found.system.sys_location or "") == 255
        assert polled.stats.timeouts == 0
        assert len(samples(polled)) > 10
        assert max(device.answer_sizes) <= path

    asyncio.run(scenario())


def test_snmp_017_a_system_group_that_is_too_big_is_read_in_parts() -> None:
    """SNMP-017, DISC-004: after ``tooBig`` the six values come three at a time, none lost.

    An SNMPv3 device answers so when four long texts pass its ``msgMaxSize``.
    Halving alone stops at five values, which are too many here.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """

    async def scenario() -> None:
        """Discover a switch that takes three values in a GET.

        Args:
            None

        Returns:
            None

        Raises:
            None
        """
        async with lab([switch(1)]) as sim:
            ((name, device),) = sim.devices.items()
            device.set(Record((*SYSTEM, 6, 0), "4", "y" * 255))
            device.faults.too_big_over = 3
            async with sim.factory.open(sim.target(name), replace(FAST, mtu=1280)) as session:
                found = await discover(session, SystemClock())
        assert found.complete
        assert (found.system.sys_location, found.system.sys_name) == (
            "y" * 255,
            f"{name}.example.net",
        )

    asyncio.run(scenario())
