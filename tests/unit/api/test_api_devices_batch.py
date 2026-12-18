"""Bulk add: check a list of devices, or add them all or none (META-010, E.45 #27 to #36).

An admin pastes names and poll addresses and gives them shared fields. A
check lists every line's problem and writes nothing; an add writes every
device with its own audit event, or none of them. The checks are those of
``vakr inventory import``; a shared field's problem is named once. Operators
can't add (AUTH-001 covers the whole matrix), and with hirdir as the source
hirdir adds the devices.

Dependencies:
    pytest; fastapi.testclient; tests.unit.api.test_api_inventory_edits.

Example:
    $ uv run pytest tests/unit/api/test_api_devices_batch.py
"""

from typing import Any

from fastapi.testclient import TestClient

from tests.unit.api.api_testkit import ApiKit
from tests.unit.api.test_api_inventory_edits import fields_of, setup
from vakr.api.schemas_devices_batch import DeviceBatchOut
from vakr.domain.paging import PageRequest
from vakr.inventory.upstream import Upstream

BATCH = "/api/v1/devices/batch"


def _lines(*pairs: tuple[str, str]) -> list[dict[str, str]]:
    """Return lines of the body.

    Args:
        *pairs: Names and addresses.

    Returns:
        list[dict[str, str]]: The ``devices`` of a body.

    Raises:
        None
    """
    return [{"name": name, "address": address} for name, address in pairs]


def _names(kit: ApiKit) -> list[str]:
    """Return the names of every stored device.

    Args:
        kit: The app.

    Returns:
        list[str]: Sorted.

    Raises:
        None
    """
    with kit.fleet.uow() as uow:
        return sorted(d.name for d in uow.devices.list_page(PageRequest(100)).items)


def _post(client: TestClient, csrf: dict[str, str], **body: Any) -> Any:
    """Send a bulk add.

    Args:
        client: The caller.
        csrf: Its CSRF header.
        **body: The body.

    Returns:
        Any: The response.

    Raises:
        None
    """
    return client.post(BATCH, json=body, headers=csrf)


def test_meta010_a_check_names_every_line_problem_and_writes_nothing() -> None:
    """META-010, CONF-008, E.45 #28, #29: in use, twice, no address, bad address, a shared field.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    kit, admin, csrf = setup()
    taken = {"name": "core-1.example.net", "address": "192.0.2.1", "credential": "network-v2c"}
    assert admin.post("/api/v1/devices", json=taken, headers=csrf).status_code == 201
    lines = _lines(("edge-1.example.net", "192.0.2.11"), ("core-1.example.net", "192.0.2.12"),
                   ("edge-1.example.net", "192.0.2.13"), ("edge-3.example.net", "not an address!"),
                   ("edge-4.example.net", ""), ("edge-5.example.net", "192.0.2.1"),
                   ("edge-6.example.net", "2001:db8::6"),
                   ("edge-7.example.net", "192.0.2.11"))  # fmt: skip
    answer = _post(admin, csrf, check_only=True, devices=lines, site="nowhere",
                   credential="network-v2c")  # fmt: skip
    assert answer.status_code == 200, answer.text
    out = DeviceBatchOut.model_validate(answer.json())
    assert out.added == 0
    assert all(d.id is None for d in out.devices)
    assert [p.field for p in out.problems] == [
        "body.site", "body.devices[1].name", "body.devices[2].name", "body.devices[3].address",
        "body.devices[4].address", "body.devices[5].address",
        "body.devices[7].address"]  # fmt: skip
    said = {p.field: p.message for p in out.problems}
    assert "already in use" in said["body.devices[1].name"]
    assert "devices[0]" in said["body.devices[2].name"]
    assert "devices[0]" in said["body.devices[7].address"]
    assert "core-1.example.net" in said["body.devices[5].address"]
    assert _names(kit) == ["core-1.example.net"]


def test_meta010_an_add_writes_every_device_with_its_audit_record() -> None:
    """META-010, SEC-018, E.45 #27, #31, #32: 201, the shared fields, one event each.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    kit, admin, csrf = setup()
    lines = _lines(("edge-1.example.net", "192.0.2.11"), ("edge-2.example.net", "2001:db8::2"))
    clean = _post(admin, csrf, check_only=True, devices=lines, credential="network-v2c")
    assert (clean.json()["problems"], _names(kit)) == ([], [])
    answer = _post(admin, csrf, devices=lines, credential="network-v2c", tags=["lab"],
                   groups=["edge"], admin_state="maintenance", interval="2m",
                   reachability="icmp_only", comment="added in bulk")  # fmt: skip
    assert answer.status_code == 201, answer.text
    out = DeviceBatchOut.model_validate(answer.json())
    assert (out.added, out.problems, out.warnings) == (2, [], [])
    assert [d.name for d in out.devices] == ["edge-1.example.net", "edge-2.example.net"]
    record = admin.get(f"/api/v1/devices/{out.devices[1].id}/record").json()
    assert (record["name"], record["address"], record["credential"]) == (
        "edge-2.example.net", "2001:db8::2", "network-v2c")  # fmt: skip
    assert (record["tags"], record["groups"], record["own_admin_state"]) == (
        ["lab"], ["edge"], "maintenance")  # fmt: skip
    assert (record["source_admin_state"], record["maintenance"]) == (None, True)  # E.45 #35
    assert (record["interval"], record["reachability"], record["comment"]) == (
        "120s", "icmp_only", "added in bulk")  # fmt: skip
    assert (record["managed_by"], record["editable"]) == ("api", True)
    with kit.fleet.uow() as uow:
        events = uow.audit.list_page(PageRequest(50)).items
    ours = [e for e in events if e.action.startswith("inventory.import")]
    made = sorted((e.action, e.actor, e.summary.split(":")[0]) for e in ours)
    assert made == [("inventory.import", "adam", "bulk add"),
                    ("inventory.import.device.create", "adam", "edge-1.example.net"),
                    ("inventory.import.device.create", "adam", "edge-2.example.net")]  # fmt: skip
    assert len({e.request_id for e in ours}) == 1  # AUDIT-001: the one request
    assert ours[0].request_id not in (None, "-")
    again = _post(admin, csrf, devices=lines, credential="network-v2c")
    assert (again.status_code, fields_of(again)) == (
        422, ["body.devices[0].name", "body.devices[1].name"])  # fmt: skip


def test_meta010_one_bad_line_adds_none() -> None:
    """META-010, DB-002, E.45 #28, #29: all or none; a warning about a shared field is named once.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    kit, admin, csrf = setup()
    lines = _lines(("edge-1.example.net", "192.0.2.11"), ("edge-2.example.net", "192.0.2.300"))
    refused = _post(admin, csrf, devices=lines, credential="nope")
    assert refused.status_code == 422, refused.text
    assert fields_of(refused) == ["body.credential", "body.devices[1].address"]
    assert _names(kit) == []
    lines = _lines(("edge-1.example.net", "192.0.2.11"), ("edge-2.example.net", "192.0.2.12"))
    warned = _post(admin, csrf, devices=lines)
    assert warned.status_code == 201, warned.text
    assert [w["field"] for w in warned.json()["warnings"]] == ["body.credential"]
    assert _names(kit) == ["edge-1.example.net", "edge-2.example.net"]


def test_e45_a_shared_field_problem_still_checks_each_line() -> None:
    """META-010, E.45 #29: a bad interval is named once, and a name in use still shows.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    kit, admin, csrf = setup()
    taken = {"name": "core-1.example.net", "address": "192.0.2.1", "credential": "network-v2c"}
    assert admin.post("/api/v1/devices", json=taken, headers=csrf).status_code == 201
    lines = _lines(("core-1.example.net", "192.0.2.11"), ("edge-2.example.net", "192.0.2.12"))
    answer = _post(admin, csrf, check_only=True, devices=lines, interval="1s")
    assert answer.status_code == 200, answer.text
    assert [p["field"] for p in answer.json()["problems"]] == ["body.interval",
                                                               "body.devices[0].name"]  # fmt: skip
    refused = _post(admin, csrf, devices=lines, interval="1s")
    assert fields_of(refused) == ["body.devices[0].name", "body.interval"]  # sorted
    assert _names(kit) == ["core-1.example.net"]


def test_e45_the_limit_the_role_and_hirdir() -> None:
    """E.45 #30, #33, AUTH-001, META-020: 500 lines at most, admins only, hirdir adds.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    kit, admin, csrf = setup()
    many = [{"name": f"e{n}", "address": f"192.0.2.{n % 250 + 1}"} for n in range(501)]
    assert _post(admin, csrf, check_only=True, devices=many).status_code == 422
    assert _post(admin, csrf, check_only=True, devices=[]).status_code == 422
    unknown = _post(admin, csrf, devices=_lines(("e1", "192.0.2.1")), discovery_interval="1h")
    assert (unknown.status_code, fields_of(unknown)) == (422, ["body.discovery_interval"])
    operator = kit.client()
    assert kit.login(operator, "olivia").status_code == 200
    token = {"X-CSRF-Token": operator.get("/api/v1/auth/session").json()["csrf_token"]}
    assert _post(operator, token, devices=_lines(("e1", "192.0.2.1"))).status_code == 403
    kit.context.upstream = Upstream("https://hirdir.example.net")
    for check_only in (True, False):
        there = _post(admin, csrf, check_only=check_only, devices=_lines(("e1", "192.0.2.1")))
        assert (there.status_code, there.json()["code"]) == (409, "refused")
        assert "hirdir adds the devices" in there.json()["message"]
    assert _names(kit) == []
