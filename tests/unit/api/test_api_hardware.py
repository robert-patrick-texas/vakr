"""``GET /api/v1/devices/{uuid}/hardware`` and the observed values in the device list (ADR-038).

Every role that reads a device reads its hardware and its changes. A missing
value is ``null`` and ``reasons`` names why (DISC-008); the device list gives
the observed vendor, PID and serial number as readings (E.46 #44 to #53, #63,
#65).

Dependencies:
    pytest, fastapi.testclient; tests.unit.api.api_testkit, tests.unit.query.hardware_testkit.

Example:
    $ uv run pytest tests/unit/api/test_api_hardware.py
"""

from datetime import UTC, datetime
from uuid import UUID, uuid7

import pytest

from tests.simulators.snmp.hardware_dataset import PID, SOFTWARE, STACK_CODE, STACK_SERIALS
from tests.unit.api.api_testkit import ApiKit
from tests.unit.query.hardware_testkit import declared_stack, store_hardware
from vakr.domain.enums import DeviceForm
from vakr.domain.ids import DeviceId
from vakr.domain.source import HIRDIR, FromSource
from vakr.domain.users import Role


@pytest.fixture
def kit() -> ApiKit:
    """Build an API over a stack from hirdir and a device with no ENTITY-MIB.

    Args:
        None

    Returns:
        ApiKit: The kit.

    Raises:
        None
    """
    kit = ApiKit.create()
    said = FromSource("stack1", form=DeviceForm.STACK, hardware=declared_stack(STACK_SERIALS, PID))
    stack = kit.fleet.device("stack1", managed_by=HIRDIR, hid=uuid7(), from_source=said)
    store_hardware(kit.fleet.uow, stack.id, "stack3")
    store_hardware(kit.fleet.uow, kit.fleet.device("r1").id, "none")
    return kit


def _id(kit: ApiKit, name: str) -> str:
    """Return a device's UUID.

    Args:
        kit: The kit.
        name: The device.

    Returns:
        str: Its UUID.

    Raises:
        None
    """
    with kit.fleet.uow() as uow:
        found = uow.devices.get_by_name(name)
    assert found is not None
    return str(found.id)


@pytest.mark.parametrize("role", [Role.VIEWER, Role.OPERATOR, Role.ADMIN])
def test_meta001_every_role_reads_a_stack_s_hardware(kit: ApiKit, role: Role) -> None:
    """META-001, SEC-006, ADR-038: the members, the forms, both sides, and no difference.

    Args:
        kit: The API.
        role: The caller's role.

    Returns:
        None

    Raises:
        None
    """
    answer = kit.socket_client(role).get(f"/api/v1/devices/{_id(kit, 'stack1')}/hardware")
    assert answer.status_code == 200
    body = answer.json()
    assert (body["source"], body["form"], body["observed_form"]) == ("hirdir", "stack", "stack")
    assert [(m["switch_number"], m["role"], m["active"]) for m in body["members"]] == [
        (1, "master", True), (2, "standby", False), (3, "member", False)]  # fmt: skip
    assert body["identity"]["serial_number"] == STACK_SERIALS[1]
    assert body["identity"]["vendor"] is None
    assert body["identity"]["reasons"] == {"vendor": "blank"}
    assert (body["identity"]["enterprise_number"], body["identity"]["chassis_number"]) == (9, 9)
    assert body["maker"] == {
        "name": "Cisco", "source": "built_in", "confirmed": True, "reasons": {},
        "note": "from the SNMP ID, confirmed by the chassis"}  # fmt: skip
    assert body["identity"]["software"] == SOFTWARE
    assert body["entries"][1]["vendor_type"] == STACK_CODE
    assert body["declared"]["members"][1]["serial_number"] == STACK_SERIALS[2]
    assert body["differences"] == []
    assert body["entries"][0]["entity_class"] == "stack"


def test_disc008_no_entity_mib_is_null_with_a_reason(kit: ApiKit) -> None:
    """DISC-008, invariant 1: null and the reason, never an empty string or a zero.

    Args:
        kit: The API.

    Returns:
        None

    Raises:
        None
    """
    body = kit.socket_client(Role.VIEWER).get(f"/api/v1/devices/{_id(kit, 'r1')}/hardware").json()
    assert (body["entries"], body["members"], body["observed_form"]) == ([], [], None)
    assert body["reasons"] == {"entries": "unsupported", "observed_form": "unsupported"}
    assert body["identity"]["pid"] is None
    assert body["identity"]["reasons"]["pid"] == "unsupported"
    assert body["declared"]["serial_number"] is None
    assert "" not in body["system"].values()


def test_api_an_unknown_device_is_404(kit: ApiKit) -> None:
    """API-003: an unknown device answers 404, and a kiosk display may read it too.

    Args:
        kit: The API.

    Returns:
        None

    Raises:
        None
    """
    answer = kit.socket_client(Role.VIEWER).get(f"/api/v1/devices/{uuid7()}/hardware")
    assert answer.status_code == 404
    assert answer.json()["code"] == "not_found"
    token = kit.kiosk_token()
    shown = kit.client().get(f"/api/v1/devices/{_id(kit, 'r1')}/hardware",
                             headers={"Authorization": f"Bearer {token}"})  # fmt: skip
    assert shown.status_code == 200


def test_e46_the_device_list_carries_the_observed_values(kit: ApiKit) -> None:
    """E.46, ADR-038 decision 1: observed vendor, PID and serial number on each row.

    Args:
        kit: The API.

    Returns:
        None

    Raises:
        None
    """
    rows = kit.socket_client(Role.VIEWER).get("/api/v1/devices").json()["rows"]
    found = {r["name"]: r for r in rows}
    assert found["stack1"]["observed_pid"]["value"] == PID
    assert found["stack1"]["observed_serial_number"]["text"] == STACK_SERIALS[1]
    named = {"text": "Cisco", "value": "Cisco", "reason": None, "stale": False}
    assert found["stack1"]["observed_vendor"] == named  # its own maker's name is blank (E.76)
    assert found["r1"]["observed_pid"]["reason"] == "not supported"


def test_meta001_a_stack_s_ports_carry_the_interface_name_or_a_reason(kit: ApiKit) -> None:
    """META-001, invariant 6, E.46 #65: a port is named by its interface, for display only.

    Args:
        kit: The API.

    Returns:
        None

    Raises:
        None
    """
    with kit.fleet.uow() as uow:
        stack = uow.devices.get_by_name("stack1")
    assert stack is not None
    kit.fleet.interface(stack, "StackPort1/1", if_index=63)
    body = kit.socket_client(Role.VIEWER).get(f"/api/v1/devices/{stack.id}/hardware").json()
    ports = body["stack_ports"]
    assert ports[0] == {"if_index": 63, "interface": "StackPort1/1", "member": 1, "state": "up",
                        "reasons": {}}  # fmt: skip
    assert ports[-1]["interface"] is None
    assert ports[-1]["reasons"] == {"interface": "not_found", "member": "not_found"}


@pytest.mark.parametrize("role", [Role.VIEWER, Role.OPERATOR, Role.ADMIN])
def test_e46_every_role_reads_the_changes_newest_first(kit: ApiKit, role: Role) -> None:
    """E.46 #8, #63, SEC-006: the history route answers each change; 404 for no device.

    Args:
        kit: The API.
        role: The caller's role.

    Returns:
        None

    Raises:
        None
    """
    stack = _id(kit, "stack1")
    later = datetime(2026, 12, 2, tzinfo=UTC)
    store_hardware(kit.fleet.uow, DeviceId(UUID(stack)), "stack_missing", at=later)
    back = datetime(2026, 12, 3, tzinfo=UTC)  # the member comes back
    store_hardware(kit.fleet.uow, DeviceId(UUID(stack)), "stack3", at=back)
    client = kit.socket_client(role)
    body = client.get(f"/api/v1/devices/{stack}/hardware/history").json()
    assert (body["device_id"], body["name"]) == (stack, "stack1")
    assert body["changes"][0]["changed_at"] == "2026-12-03T00:00:00Z"  # newest first
    found = {(c["set_name"], c["object_name"], c["row_index"]): c for c in body["changes"]
             if c["changed_at"] == "2026-12-02T00:00:00Z"}  # fmt: skip
    went = found[("entity-physical", "serial_num", "3000")]
    assert (went["old_value"], went["new_value"]) == (STACK_SERIALS[3], None)
    assert (went["source"], went["changed_at"]) == ("discovery", "2026-12-02T00:00:00Z")
    quiet = client.get(f"/api/v1/devices/{_id(kit, 'r1')}/hardware/history").json()
    assert quiet["changes"] == []
    assert client.get(f"/api/v1/devices/{uuid7()}/hardware/history").status_code == 404
