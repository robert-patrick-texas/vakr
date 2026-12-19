"""Which reads of the hardware count for the report to hirdir (E.46 #39, #59, META-023).

A read counts while the device has the address and the hirdir key that it had
when the read began. A rename, a change of state and a pull that changes
hirdir's declared fields keep the hardware in the report. A new key or a new
address holds it back until a new read: that is new hardware, or may be.

Dependencies:
    pytest; tests.unit.inventory.test_source_hardware: the stored sets and the report.

Example:
    $ uv run pytest tests/unit/inventory/test_report_hardware_counts.py
"""

import asyncio
from dataclasses import replace
from datetime import timedelta
from typing import Any
from uuid import UUID

import pytest

from tests.simulators.snmp.hardware_dataset import ROUTER_PID, hardware_records
from tests.unit.discovery.objset_session import RecordSession
from tests.unit.inventory.source_small import H, device
from tests.unit.inventory.test_source_hardware import SEEN_AT, report, write_sets
from tests.unit.query.query_testkit import NOW, Fleet
from vakr.app.collector.discovery_sets import read_sets
from vakr.discovery.model import DiscoveryResult, SubtableResult, SubtableStatus, SystemFacts
from vakr.domain.enums import AdminState, DeviceForm
from vakr.domain.hardware import DeclaredHardware
from vakr.domain.ids import CollectorId, new_id
from vakr.domain.inventory import Device
from vakr.domain.ownership import API_MANAGED, ManagedBy
from vakr.domain.source import HIRDIR, FromSource
from vakr.inventory.service_sets import SetReadingService
from vakr.inventory.source.kept import stamp
from vakr.policy.rules_parse import parse_policy
from vakr.ports.clock import ManualClock

NEW_ADDRESS = "192.0.2.44"


def _joined(fleet: Fleet) -> Device:
    """Add hirdir's device 1, which hirdir manages, changed an hour ago.

    Args:
        fleet: The stores.

    Returns:
        Device: The device.

    Raises:
        None
    """
    return fleet.device("r1", hid=UUID(H(1)), poll_address="192.0.2.1", managed_by=HIRDIR,
                        created_at=NOW - timedelta(hours=2),
                        updated_at=NOW - timedelta(hours=1))  # fmt: skip


def _change(fleet: Fleet, one: Device, writer: ManagedBy = HIRDIR, **fields: Any) -> Device:
    """Change a device in the store now, as an apply of hirdir's plan or a person would.

    Args:
        fleet: The stores.
        one: The device.
        writer: Who changes it: hirdir's pull, or a person through the API.
        **fields: The fields to change.

    Returns:
        Device: The stored device.

    Raises:
        None
    """
    with fleet.uow() as uow:
        stored = uow.devices.update(replace(one, updated_at=NOW, **fields), writer=writer)
        uow.commit()
    return stored


def _pid(fleet: Fleet, number: int = 1, address: str = "192.0.2.1") -> Any:
    """Return the PID and the moment that the report's row gives.

    Args:
        fleet: The stores.
        number: hirdir's device in the bundle.
        address: Its address in the bundle.

    Returns:
        Any: ``(observed_pid, hardware_observed_at)``, each ``None`` when left out.

    Raises:
        None
    """
    (row,) = report(fleet, device(number, "r1", address))["items"]
    return row.get("observed_pid"), row.get("hardware_observed_at")


@pytest.mark.parametrize(("writer", "fields"), [
    (HIRDIR, {"name": "r1-renamed"}),
    (API_MANAGED, {"own_admin_state": AdminState.MAINTENANCE}),
    (HIRDIR, {"from_source": FromSource(form=DeviceForm.SINGLE, hardware=DeclaredHardware(
        vendor="Cisco", pid="C8300-1N1S-4T2X"))}),
], ids=["rename", "state", "pull"])  # fmt: skip
def test_e46_a_change_that_keeps_the_hardware_keeps_it_in_the_report(
    writer: ManagedBy, fields: dict
) -> None:
    """E.46 #39, META-023: a change just now that keeps the address and the key keeps the read.

    Before, any change hid the hardware until a read that ended two minutes after it,
    and discovery runs a day apart: hirdir never got it.

    Args:
        writer: Who makes the change.
        fields: The change.

    Returns:
        None

    Raises:
        None
    """
    fleet = Fleet()
    one = _joined(fleet)
    write_sets(fleet, one, "router")
    _change(fleet, one, writer, **fields)
    assert _pid(fleet) == (ROUTER_PID, stamp(SEEN_AT))


@pytest.mark.parametrize(("fields", "number", "address"), [
    ({"hid": UUID(H(2))}, 2, "192.0.2.1"),
    ({"poll_address": NEW_ADDRESS}, 1, NEW_ADDRESS),
], ids=["key", "address"])  # fmt: skip
def test_e46_a_new_key_or_address_holds_the_hardware_until_a_new_read(
    fields: dict, number: int, address: str
) -> None:
    """E.46 #39, E.43 #31: what vakr read before may be the old hardware; a new read counts.

    Args:
        fields: The change: hirdir's new key, or a new address.
        number: hirdir's device in the bundle after the change.
        address: Its address there.

    Returns:
        None

    Raises:
        None
    """
    fleet = Fleet()
    one = _joined(fleet)
    write_sets(fleet, one, "router")
    now = _change(fleet, one, **fields)
    assert _pid(fleet, number, address) == (None, None)
    write_sets(fleet, now, "router", at=NOW + timedelta(minutes=1))
    assert _pid(fleet, number, address) == (ROUTER_PID, stamp(NOW + timedelta(minutes=1)))


def test_e46_a_read_that_began_before_the_change_does_not_count() -> None:
    """E.46 #39, #59: a discovery that polled the old address and ended after the change.

    The collector polls the device as it knew it when discovery began. Its reads
    keep that address, so they don't count once the device has another, however
    late they end.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    fleet = Fleet()
    old = _joined(fleet)
    _change(fleet, old, poll_address=NEW_ADDRESS)
    clock = ManualClock(NOW + timedelta(minutes=5))
    service = SetReadingService(fleet.uow, new_id(CollectorId), parse_policy({}), clock)
    system = SystemFacts("Cisco IOS XE", "1.3.6.1.4.1.9.1.2694", 1, "", "r1", "Lab")
    table = SubtableResult("system", SubtableStatus.COMPLETE, 5)
    found = DiscoveryResult("192.0.2.1:161", NOW, NOW, 0.1, system, (), (table,))
    session = RecordSession(hardware_records("router"))
    asyncio.run(read_sets(service, session, clock, timedelta(days=7), old, found))
    assert _pid(fleet, 1, NEW_ADDRESS) == (None, None)
