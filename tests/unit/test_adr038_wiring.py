"""ADR-038 phase 1a's parts, wired together (DISC-002, POLICY-003, META-001, META-023, CFG-025).

Each part has its own tests. These check the joins between them: discovery's
reads of object sets feed the hardware view (the API, the CLI and the device
page), the device list, the CSV export, the first match and the report to
hirdir, each through ``device_hardware``; the facts that object sets match
on carry what hirdir's pull declares; the system test with hirdir asks
hirdir for the columns that the report sends; and the hardware route takes
the roles of the device routes.

Dependencies:
    tests.simulators.snmp.hardware_dataset: The simulator's hardware shapes.
    tests.unit.discovery.objset_session: An SNMP session over those records.
    tests.unit.query.query_testkit, tests.unit.inventory: Stores and bundles.
    tests.system.hirdir: The fleet's expected lines and ``inv.py hardware``.

Example:
    $ uv run pytest tests/unit/test_adr038_wiring.py
"""

import asyncio
from datetime import timedelta
from pathlib import Path
from typing import Any, cast
from uuid import UUID

import pytest
from fastapi.routing import APIRoute

from tests.simulators.snmp.hardware_dataset import (
    PID,
    ROUTER_PID,
    ROUTER_SERIAL,
    STACK_SERIALS,
    hardware_records,
)
from tests.system.hirdir import inv
from tests.system.hirdir.fleet import PLAIN, ROUTER, write_seen
from tests.unit.api.test_api_authz import LEVELS
from tests.unit.discovery.objset_session import RecordSession
from tests.unit.inventory.source_small import device, doc
from tests.unit.inventory.source_worlds import World
from tests.unit.query.query_testkit import NOW, Fleet
from vakr.api import routes_devices, routes_hardware
from vakr.app.collector.discovery_sets import read_sets
from vakr.discovery.model import DiscoveryResult, SubtableResult, SubtableStatus, SystemFacts
from vakr.domain.ids import CollectorId, new_id
from vakr.domain.inventory import Device
from vakr.domain.object_sets import STACKWISE_SET
from vakr.domain.observed_identity import HARDWARE_SETS
from vakr.inventory.export_data import load_export
from vakr.inventory.planning import device_context
from vakr.inventory.reads import all_devices
from vakr.inventory.service_sets import SetReadingService
from vakr.inventory.source.report_hardware import GROUPS, seen_columns
from vakr.inventory.source.seen import stored_sets
from vakr.inventory.source.stored import load_stored
from vakr.policy.rules_parse import parse_policy
from vakr.ports.clock import ManualClock
from vakr.ports.metadata import MetadataUnitOfWorkFactory
from vakr.query import DeviceListRequest
from vakr.query.hardware import read_hardware

SYS_NAME = "core-1.example.net"
HID = UUID("0193a8e2-6c1f-7a10-8b2c-3d4e5f000010")
"""The device's key in hirdir: the report counts a read made with it (E.46 #39)."""


def _discover(factory: MetadataUnitOfWorkFactory, dev: Device, shape: str,
              policy: dict[str, Any] | None = None) -> None:  # fmt: skip
    """Read a device's object sets as the primary's discovery does, from a hardware shape.

    Args:
        factory: The metadata store.
        dev: The device.
        shape: A shape of ``hardware_records``.
        policy: The collection rules; none when left out.

    Returns:
        None

    Raises:
        None
    """
    clock = ManualClock(NOW)
    service = SetReadingService(factory, new_id(CollectorId), parse_policy(policy or {}), clock)
    system = SystemFacts("Cisco IOS XE", "1.3.6.1.4.1.9.1.2694", 1, "", SYS_NAME, "Lab")
    table = SubtableResult("system", SubtableStatus.COMPLETE, 5)
    found = DiscoveryResult("192.0.2.10:161", NOW, NOW, 0.1, system, (), (table,))
    session = RecordSession(hardware_records(shape))
    asyncio.run(read_sets(service, session, clock, timedelta(days=7), dev, found))


def _report(factory: MetadataUnitOfWorkFactory, dev: Device, entity: str) -> dict[str, Any]:
    """Return what the report to hirdir says of a device's hardware, as the CLI reads it.

    Args:
        factory: The metadata store.
        dev: The device.
        entity: ``items`` or ``device_groups``.

    Returns:
        dict[str, Any]: hirdir's columns.

    Raises:
        None
    """
    with factory() as uow:
        stored = stored_sets(uow, [dev.id], HARDWARE_SETS)
    return seen_columns(stored.get(dev.id, {}), entity, dev)


@pytest.mark.parametrize(("shape", "pid", "serial"), [
    ("stack3", PID, STACK_SERIALS[1]),  # the active switch's
    ("router", ROUTER_PID, ROUTER_SERIAL),
    ("none", None, None),
])  # fmt: skip
def test_disc002_discovery_feeds_every_reader_of_the_hardware(
    shape: str, pid: str | None, serial: str | None
) -> None:
    """DISC-002, META-001, META-010, META-019, META-023: one derivation behind every reader.

    Args:
        shape: The hardware that the device reports.
        pid: The PID that each reader is to show.
        serial: The serial number that each reader is to show.

    Returns:
        None

    Raises:
        None
    """
    fleet = Fleet()
    dev = fleet.device("core-1", hid=HID)
    _discover(fleet.uow, dev, shape)
    view = read_hardware(fleet.uow, "core-1")  # the API, ``vakr device hardware``, the page
    assert view is not None
    assert (view.identity.pid, view.identity.serial_number) == (pid, serial)
    (row,) = fleet.queries().device_list(DeviceListRequest()).rows
    assert row.observed_pid is not None
    assert row.observed_serial_number is not None
    assert (row.observed_pid.value, row.observed_serial_number.value) == (pid, serial)
    with fleet.uow() as uow:
        observed = load_export(uow, "all").observed[dev.id]
        assert load_stored(uow).sys_names == {dev.id: SYS_NAME}  # the first match (E.43 #8)
    assert (observed["observed_pid"], observed["observed_serial_number"]) == (pid, serial)
    item = _report(fleet.uow, dev, "items")
    assert (item.get("observed_pid"), item.get("observed_serial_number")) == (pid, serial)
    members = _report(fleet.uow, dev, GROUPS).get("observed_members", [])
    assert [(m["position"], m["serial_number"]) for m in members] == [
        (m.switch_number, m.serial_number) for m in view.members]  # fmt: skip


def test_policy003_object_sets_match_on_what_the_pull_declares() -> None:
    """POLICY-003, POLICY-004, META-018: hirdir's declared fields reach the facts of a set.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    world = World()
    declared: dict[str, Any] = {"vendor": "Cisco", "pid": PID, "kind": "hardware", "type": "switch",
                "function": "access", "form": "stack"}  # fmt: skip
    world.apply(doc(devices=[device(1, "sw-1", "192.0.2.11", **declared),
                             device(2, "sw-2", "192.0.2.12", form="stack")]))  # fmt: skip
    with world.uow() as uow:
        found = {d.name: d for d in all_devices(uow)}
        facts = device_context(uow, found["sw-1"]).hardware
    assert (facts.type, facts.function, facts.pid, facts.form) == ("switch", "access", PID, "stack")
    rule = {"name": "access", "match": {"function": ["access"]},
            "object_sets_exclude": [STACKWISE_SET]}  # fmt: skip
    policy = {"interface_policy": {"rules": [rule]}}
    for name in found:
        _discover(world.uow, found[name], "stack3", policy)
    with world.uow() as uow:
        stored = uow.inventory_values.sets([d.id for d in found.values()])
    assert STACKWISE_SET not in stored[found["sw-1"].id]  # declared access: left out
    assert STACKWISE_SET in stored[found["sw-2"].id]  # no function declared: read


class _Hirdir:
    """hirdir's API as ``inv.py hardware`` asks it, holding what one report row gave."""

    def __init__(self, route: str, record: dict[str, Any]) -> None:
        """Hold one record.

        Args:
            route: ``/items`` or ``/device-groups``.
            record: The columns that the report sent.

        Returns:
            None

        Raises:
            None
        """
        self.route, self.record = route, record

    def find(self, _name: str) -> tuple[str, dict[str, Any]]:
        """Return the record, whatever the name.

        Args:
            _name: The device's name.

        Returns:
            tuple[str, dict[str, Any]]: The route and the record.

        Raises:
            None
        """
        return self.route, self.record


@pytest.mark.parametrize(("name", "shape", "entity"), [
    (ROUTER.name, "router", "items"),
    ("lab-stk-01", "stack3", GROUPS),
    (PLAIN.name, "none", "items"),
])  # fmt: skip
def test_cfg025_the_system_test_reads_the_columns_the_report_sends(
    name: str, shape: str, entity: str, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """CFG-025, META-023: ``inv.py hardware`` on the report's columns prints ``seen/NAME``.

    Args:
        name: The device in the fleet of the system test.
        shape: The hardware that the simulator gives it.
        entity: The file of the report that its row goes in.
        tmp_path: Where the fleet's expected lines are written.
        capsys: What ``inv.py`` prints.

    Returns:
        None

    Raises:
        None
    """
    fleet = Fleet()
    dev = fleet.device(name, hid=HID)
    _discover(fleet.uow, dev, shape)
    route = "/items" if entity == "items" else "/device-groups"
    inv.hardware(cast("inv.Hirdir", _Hirdir(route, _report(fleet.uow, dev, entity))), name)
    write_seen(tmp_path, "lab-stk-01")
    assert capsys.readouterr().out == (tmp_path / name).read_text()


def _guards(route: APIRoute) -> set[object]:
    """Return what a route depends on: its caller's role and the services.

    Args:
        route: The route.

    Returns:
        set[object]: The callables of its dependencies.

    Raises:
        None
    """
    return {d.call for d in route.dependant.dependencies}


def test_auth001_the_hardware_route_takes_the_device_routes_roles() -> None:
    """AUTH-001, ADR-040: every role that reads a device reads its hardware and changes, no other.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    device_route = next(r for r in routes_devices.router.routes if isinstance(r, APIRoute)
                        and r.path == "/devices/{device_uuid}"
                        and "GET" in (r.methods or ()))  # fmt: skip
    routes = routes_hardware.router.routes
    assert len(routes) == 2  # the view and its history (E.46 #63)
    for route in routes:
        assert isinstance(route, APIRoute)
        assert _guards(route) == _guards(device_route)
        level = LEVELS[("GET", f"/api/v1{route.path}")]
        assert level == LEVELS[("GET", "/api/v1/devices/{device_uuid}")]
