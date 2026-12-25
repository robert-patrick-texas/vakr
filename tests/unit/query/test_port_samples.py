"""One answer reads the ports of all devices at once, and tells how far a store in trouble goes.

Dependencies:
    pytest; tests.unit.query.query_testkit.

Example:
    $ uv run pytest tests/unit/query/test_port_samples.py
"""

from typing import Any

import pytest

from tests.unit.query.history_testkit import catalog
from tests.unit.query.query_testkit import NOW, Fleet
from vakr.adapters.memory.telemetry_state import MemoryCurrentStateQuery
from vakr.domain.errors import StorageError
from vakr.domain.ids import DeviceId
from vakr.domain.interfaces import Interface
from vakr.query.catalog_order import InterfaceListRequest
from vakr.query.interface_sorts import InterfaceSort
from vakr.query.port_samples import SeenPorts


def _fleet() -> tuple[Fleet, list[Interface]]:
    """Build three devices with two ports each, all with samples.

    Args:
        None

    Returns:
        tuple[Fleet, list[Interface]]: The fleet, and the ports in the order of the devices.

    Raises:
        None
    """
    fleet, ports = Fleet(), []
    for name in ("sw1", "sw2", "sw3"):
        device = fleet.device(name)
        fleet.poll(device)
        for n in (1, 2):
            ports.append(fleet.interface(device, f"Gi1/0/{n}", if_type=6, if_high_speed=1000))
            fleet.sample(ports[-1], in_bps=5e6, out_bps=4e6)
    return fleet, ports


@pytest.mark.parametrize("sort", InterfaceSort)
def test_e61_25_a_list_reads_all_devices_at_once(
    monkeypatch: pytest.MonkeyPatch, sort: InterfaceSort
) -> None:
    """E.61 #25, 12.9: the number of reads does not grow with the network, in any order.

    Args:
        monkeypatch: Counts the reads, and refuses the read of one device.
        sort: The order.

    Returns:
        None

    Raises:
        None
    """
    fleet, ports = _fleet()
    asked: list[int] = []
    real = MemoryCurrentStateQuery.interface_states_of

    def counted(self: MemoryCurrentStateQuery, found: Any, *args: Any, **kwargs: Any) -> Any:
        """Note how many ports one read asks for, then read.

        Args:
            self: The query.
            found: The ports, by device.
            *args: The collector.
            **kwargs: The time and the bound.

        Returns:
            Any: What it returns.

        Raises:
            None
        """
        asked.append(sum(map(len, found.values())))
        return real(self, found, *args, **kwargs)

    monkeypatch.setattr(MemoryCurrentStateQuery, "interface_states_of", counted)
    monkeypatch.delattr(MemoryCurrentStateQuery, "interface_states")
    view = catalog(fleet).interface_list(InterfaceListRequest(sort=sort))
    assert (len(view.rows), asked) == (len(ports), [len(ports)])
    assert all(r.current.in_rate.value == 5e6 for r in view.rows)


def test_e61_25_a_damaged_sample_costs_the_devices_after_it(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """E.61 #25, invariant 2: values up to the device that can't be read, and the reason.

    Args:
        monkeypatch: Damages one device's samples.

    Returns:
        None

    Raises:
        None
    """
    fleet, ports = _fleet()
    east, bad = fleet.collectors["east"].id, ports[2].device_id
    real = MemoryCurrentStateQuery.interface_states

    def together(*_args: Any, **_kwargs: Any) -> Any:
        """Fail, as one damaged row makes the read of all fail.

        Args:
            *_args: The query, the ports and the collector.
            **_kwargs: The time and the bound.

        Returns:
            Any: Never.

        Raises:
            StorageError: Always.
        """
        raise StorageError("a stored sample is not valid", retryable=False)

    def alone(self: MemoryCurrentStateQuery, device: DeviceId, *args: Any, **kwargs: Any) -> Any:
        """Read one device, unless it is the damaged one.

        Args:
            self: The query.
            device: The device.
            *args: The collector and the page.
            **kwargs: The time.

        Returns:
            Any: Its states.

        Raises:
            StorageError: For the damaged one.
        """
        return together() if device == bad else real(self, device, *args, **kwargs)

    monkeypatch.setattr(MemoryCurrentStateQuery, "interface_states_of", together)
    monkeypatch.setattr(MemoryCurrentStateQuery, "interface_states", alone)
    seen = SeenPorts()
    for _ in range(2):  # the second time from memory
        found, why = seen.read(fleet.telemetry, ports, east, NOW, 100)
        assert (set(found), why) == (
            {ports[0].id, ports[1].id},
            "telemetry unreadable: a stored sample is not valid",
        )
    assert seen.read(fleet.telemetry, ports[:2], east, NOW, 100)[1] is None
    assert SeenPorts().read(None, ports, east, NOW, 100) == ({}, "no telemetry database yet")
