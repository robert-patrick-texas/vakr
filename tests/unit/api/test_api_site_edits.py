"""The site endpoints and bulk device changes (META-006, META-008, META-009, E.37, MPOS-003).

An admin adds, changes, removes, and restores a site, and moves or retires
many devices at once; operators read site records but never change them
(AUTH-001 covers the whole matrix). Refusals use the envelope: 422 by
field, 409 ``managed_by_file`` naming the file, 409 ``conflict`` for a
stale version, 409 ``refused`` for a site that still holds devices, and 409
``peer_read_only`` on a peer. Answers match their declared OpenAPI models.

Dependencies:
    pytest; fastapi.testclient; tests.unit.api.test_api_inventory_edits.

Example:
    $ uv run pytest tests/unit/api/test_api_site_edits.py
"""

import unicodedata
from typing import get_args
from uuid import uuid7

from fastapi.testclient import TestClient

from tests.contract import contract_samples as samples
from tests.unit.api.test_api_inventory_edits import fields_of, setup
from vakr.api.schemas_inventory import Settable
from vakr.api.schemas_sites import BulkOut, SiteRecordOut
from vakr.cli import cmd_device_state
from vakr.config.node import NodeSettings
from vakr.domain.enums import AdminState, DeviceForm
from vakr.domain.interfaces import InterfaceAnnotation
from vakr.domain.paging import PageRequest
from vakr.domain.source import HIRDIR, SETTABLE, FromSource
from vakr.inventory.model import FILE_OWNER
from vakr.inventory.parse_fields import MAX_NAME
from vakr.inventory.upstream import Upstream

SITES, MOVE, RETIRE = "/api/v1/sites", "/api/v1/devices/move", "/api/v1/devices/retire"
STATE = "/api/v1/devices/state"


def test_e37_an_admin_adds_changes_removes_and_restores_a_site() -> None:
    """META-006, META-009, DB-003, SEC-018, E.37: 201, PATCH, 409 refused, move out, DELETE.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    kit, admin, csrf = setup()
    body = {"name": "dal1", "region": "US-South"}
    unknown = admin.post(SITES, json=body, headers=csrf)
    assert unknown.status_code == 422
    assert "no region 'US-South'" in unknown.text
    with kit.fleet.uow() as uow:
        uow.regions.add(samples.region("US-South"))
        uow.commit()
    made = admin.post(SITES, json=body, headers=csrf)
    assert made.status_code == 201, made.text
    out = SiteRecordOut.model_validate(made.json())
    assert out.region is not None
    assert (out.code, out.region.path, out.editable, out.version, out.devices, out.retired) == (
        None, "US-South", True, 1, 0, False)  # fmt: skip
    url = f"{SITES}/{out.id}"
    device = admin.post("/api/v1/devices", json={"name": "edge9", "address": "192.0.2.9",
                                                 "credential": "network-v2c", "site": "dal1"},
                        headers=csrf).json()  # fmt: skip
    operator = kit.client()
    assert kit.login(operator, "olivia").status_code == 200
    assert operator.get(url).json() == {**made.json(), "devices": 1, "changes": []}
    patch = admin.patch(url, json={"version": 1, "time_zone": "America/Chicago"}, headers=csrf)
    assert patch.json()["changes"] == ["time_zone: none -> America/Chicago"]
    stale = admin.patch(url, json={"version": 1, "region": None}, headers=csrf)
    assert (stale.status_code, stale.json()["code"]) == (409, "conflict")
    held = admin.delete(url, params={"version": 2}, headers=csrf)
    assert (held.status_code, held.json()["code"]) == (409, "refused")
    assert "1 device(s)" in held.json()["message"]
    moved = admin.post(MOVE, json={"devices": [device["id"]], "site": None}, headers=csrf)
    assert moved.json() == {"changed": [device["id"]], "unchanged": []}
    gone = admin.delete(url, params={"version": 2}, headers=csrf)
    assert (gone.status_code, gone.json()["retired"]) == (200, True)
    listed = operator.get(SITES).json()["items"]
    assert [(s["name"], s["code"], s["region"]["name"], s["retired"]) for s in listed] == [
        ("dal1", None, "US-South", True)]  # fmt: skip
    back = admin.patch(url, json={"version": 3, "retired": False}, headers=csrf)
    assert (back.json()["retired"], back.json()["changes"]) == (False, ["retired: True -> False"])
    with kit.fleet.uow() as uow:
        audit = [e for e in uow.audit.list_page(PageRequest(50)).items if e.object_type == "site"]
    assert sorted(e.action for e in audit) == ["site.create", "site.retire", "site.update",
                                               "site.update"]  # fmt: skip
    assert {e.actor for e in audit} == {"adam"}
    assert all(e.request_id for e in audit)


def test_meta008_site_refusals_name_each_field() -> None:
    """META-008, API-007, E.37: 422 by field, unknown fields, 409 managed_by_file, 404.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    kit, admin, csrf = setup()
    filed = kit.fleet.add("sites", samples.site("fra1", code="FRA1", managed_by=FILE_OWNER))
    bad = admin.post(SITES, json={"name": "fra1", "time_zone": "Mars/Olympus"}, headers=csrf)
    assert (bad.status_code, fields_of(bad)) == (422, ["body.time_zone"])
    taken = admin.post(SITES, json={"name": "fra1"}, headers=csrf)
    assert (taken.status_code, fields_of(taken)) == (422, ["body.name"])
    assert admin.post(SITES, json={"name": "x", "uuid": "y"}, headers=csrf).status_code == 422
    owned = admin.patch(f"{SITES}/{filed.id}", json={"version": 1, "region": "EU"}, headers=csrf)
    assert (owned.status_code, owned.json()["code"], fields_of(owned)) == (
        409, "managed_by_file", ["body.region"])  # fmt: skip
    assert "inventory.toml" in owned.json()["message"]
    record = admin.get(f"{SITES}/{filed.id}").json()
    assert (record["editable"], record["managed_by_source"]) == (False, "inventory.toml")
    assert admin.delete(f"{SITES}/{filed.id}", headers=csrf).json()["code"] == "managed_by_file"
    assert admin.get(f"{SITES}/00000000-0000-7000-8000-000000000000").status_code == 404


def test_e37_bulk_device_changes_are_all_or_nothing() -> None:
    """E.37, META-008, META-009: the site by field, the file by position, retire many.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    kit, admin, csrf = setup()
    a = kit.fleet.device("a", poll_address="192.0.2.1", credential_ref="network-v2c")
    filed = kit.fleet.device("filed", poll_address="192.0.2.3", managed_by=FILE_OWNER)
    nowhere = admin.post(MOVE, json={"devices": [str(a.id)], "site": "nowhere"}, headers=csrf)
    assert (nowhere.status_code, fields_of(nowhere)) == (422, ["body.site"])
    owned = admin.post(MOVE, json={"devices": [str(a.id), str(filed.id)], "site": None},
                       headers=csrf)  # fmt: skip
    assert (owned.status_code, fields_of(owned)) == (409, ["body.devices[1]"])
    empty = admin.post(RETIRE, json={"devices": []}, headers=csrf)
    assert empty.status_code == 422
    twice = admin.post(RETIRE, json={"devices": [str(a.id), str(a.id)]}, headers=csrf)
    assert twice.status_code == 422
    done = admin.post(RETIRE, json={"devices": [str(a.id)]}, headers=csrf)
    assert BulkOut.model_validate(done.json()).changed == [a.id]
    with kit.fleet.uow() as uow:
        stored = uow.devices.get(a.id)
    assert stored is not None
    assert stored.admin_state is AdminState.RETIRED


def test_meta025_bulk_state_sets_each_device_with_its_audit_record() -> None:
    """META-025, E.44 #6, ADR-040, SEC-018: Ping for two, then the file's device too; Active.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    kit, admin, csrf = setup()
    a = kit.fleet.device("a", poll_address="192.0.2.1", credential_ref="network-v2c")
    b = kit.fleet.device("b", poll_address="192.0.2.2", own_admin_state=AdminState.PING)
    filed = kit.fleet.device("filed", poll_address="192.0.2.3", managed_by=FILE_OWNER)
    both = [str(a.id), str(b.id)]
    done = admin.post(STATE, json={"devices": both, "admin_state": "ping"}, headers=csrf)
    assert done.status_code == 200, done.text
    assert BulkOut.model_validate(done.json()) == BulkOut(changed=[a.id], unchanged=[b.id])
    listed = admin.get("/api/v1/devices", params={"admin_state": "ping"}).json()["rows"]
    assert sorted(r["name"] for r in listed) == ["a", "b"]
    mixed = admin.post(STATE, json={"devices": [*both, str(filed.id)],
                                    "admin_state": "maintenance"}, headers=csrf)  # fmt: skip
    assert BulkOut.model_validate(mixed.json()).changed == [a.id, b.id, filed.id]  # E.45 #3
    retired = admin.post(STATE, json={"devices": both, "admin_state": "retired"}, headers=csrf)
    assert retired.status_code == 422
    back = admin.post(STATE, json={"devices": both, "admin_state": "enabled"}, headers=csrf)
    assert BulkOut.model_validate(back.json()).changed == [a.id, b.id]
    with kit.fleet.uow() as uow:
        states = [d.own_admin_state for d in (uow.devices.get(a.id), uow.devices.get(b.id)) if d]
        audit = [e for e in uow.audit.list_page(PageRequest(50)).items
                 if e.action == "device.update"]  # fmt: skip
    assert states == [AdminState.ENABLED, AdminState.ENABLED]
    assert len(audit) == 6
    assert all("admin_state" in e.summary and e.actor == "adam" for e in audit)


def test_mpos003_a_peer_refuses_site_and_bulk_writes() -> None:
    """MPOS-003, SEC-006: 409 peer_read_only naming the primary; an operator gets 403.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    kit, admin, csrf = setup()
    site = kit.fleet.site("dal1", "DAL1")
    device = kit.fleet.device("edge1", poll_address="192.0.2.10")
    operator: TestClient = kit.client()
    assert kit.login(operator, "olivia").status_code == 200
    token = {"X-CSRF-Token": operator.get("/api/v1/auth/session").json()["csrf_token"]}
    assert operator.post(SITES, json={"name": "x"}, headers=token).status_code == 403
    kit.context.node = NodeSettings("peer", "west", "https://vakr-east.example.net")
    writes = [
        ("POST", SITES, {"name": "x"}),
        ("PATCH", f"{SITES}/{site.id}", {"version": 1, "region": "x"}),
        ("DELETE", f"{SITES}/{site.id}", None),
        ("POST", MOVE, {"devices": [str(device.id)], "site": "dal1"}),
        ("POST", RETIRE, {"devices": [str(device.id)]}),
    ]
    for method, url, body in writes:
        answer = admin.request(method, url, json=body, headers=csrf)
        assert (answer.status_code, answer.json()["code"]) == (409, "peer_read_only"), url
        assert "vakr-east.example.net" in answer.json()["message"]
    assert admin.get(f"{SITES}/{site.id}").status_code == 200


def test_e41_19_a_name_with_a_direction_character_is_refused() -> None:
    """E.41 #19, META-008: 422 for U+202E in a new name; a stored one stays and blocks no edit.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    kit, admin, csrf = setup()
    stored = kit.fleet.add("sites", samples.site(f"dal{chr(0x202E)}1"))
    bad = admin.post(SITES, json={"name": f"fra{chr(0x2067)}1"}, headers=csrf)
    assert (bad.status_code, fields_of(bad)) == (422, ["body.name"])
    assert "U+2067" in bad.text
    assert admin.get(f"{SITES}/{stored.id}").status_code == 200
    there = kit.fleet.add("devices", samples.device("edge9", site_id=stored.id,
                                                    credential_ref="network-v2c"))  # fmt: skip
    kept = admin.patch(f"/api/v1/devices/{there.id}", json={"version": 1, "comment": "x"},
                       headers=csrf)  # fmt: skip
    assert kept.status_code == 200, kept.text  # a reference only names what is stored
    edit = admin.patch(f"{SITES}/{stored.id}", json={"version": 1, "name": stored.name,
                                                     "description": "x"}, headers=csrf)  # fmt: skip
    assert (edit.status_code, edit.json()["name"]) == (200, stored.name), edit.text
    worse = admin.patch(f"{SITES}/{stored.id}", json={"version": 2, "code": f"D{chr(0x202E)}"},
                        headers=csrf)  # fmt: skip
    assert (worse.status_code, fields_of(worse)) == (422, ["body.code"])
    fixed = admin.patch(f"{SITES}/{stored.id}", json={"version": 2, "name": "dal1"}, headers=csrf)
    assert (fixed.status_code, fixed.json()["name"]) == (200, "dal1")


def test_e41_19_a_stored_name_that_hirdir_decides_blocks_no_edit() -> None:
    """E.41 #19, E.43, META-008: an edit judges only the names it gives.

    hirdir decides a device's name and its circuit's carrier, and the pull doesn't check
    them. So a stored U+202E there must not refuse a credential or a tier.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    kit, admin, csrf = setup()
    kit.context.upstream = Upstream("https://hirdir.example.net")
    name = f"edge{chr(0x202E)}1"
    said = FromSource(name, "edge1.example.net", uuid7(), "Example Ops", DeviceForm.STACK,
                      AdminState.ENABLED)  # fmt: skip
    theirs = kit.fleet.device(name, managed_by=HIRDIR, hid=uuid7(), from_source=said)
    note = InterfaceAnnotation(
        is_wan_circuit=True, carrier=f"Example{chr(0x202E)}ISP", circuit_hid=uuid7(),
        carrier_hid=uuid7(), port_bps=10**9,
    )  # fmt: skip
    port = kit.fleet.interface(theirs, "Gi0/0/0", annotation=note)
    body = {"version": 1, "credential": "network-v2c"}
    device = admin.patch(f"/api/v1/devices/{theirs.id}", json=body, headers=csrf)
    assert device.status_code == 200, device.text
    url = f"/api/v1/interfaces/{port.id}/annotation"
    version = admin.get(url).json()["version"]
    tier = admin.patch(url, json={"version": version, "interest": "high"}, headers=csrf)
    assert tier.status_code == 200, tier.text


def test_e49_30_a_name_typed_in_nfd_or_nfc_is_one_name() -> None:
    """E.49 #29, #30, E.50, META-006: NFC is stored and counted; a look-alike space is refused.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    _kit, admin, csrf = setup()
    made = admin.post(SITES, json={"name": unicodedata.normalize("NFD", "Zürich")}, headers=csrf)
    assert (made.status_code, made.json()["name"]) == (201, "Zürich"), made.text
    again = admin.post(SITES, json={"name": "Zürich"}, headers=csrf)
    assert (again.status_code, "is already the name of site" in again.text) == (422, True)
    spaced = admin.post(SITES, json={"name": f"Zürich{chr(0x2009)}2"}, headers=csrf)
    assert (spaced.status_code, fields_of(spaced)) == (422, ["body.name"])
    assert "U+2009 (thin space): use a plain space" in spaced.text
    longest = unicodedata.normalize("NFD", "ü" * MAX_NAME)  # twice as long as sent (E.50)
    taken = admin.post(SITES, json={"name": longest}, headers=csrf)
    assert (taken.status_code, taken.json()["name"]) == (201, "ü" * MAX_NAME), taken.text
    over = admin.post(SITES, json={"name": "ü" * (MAX_NAME + 1)}, headers=csrf)
    assert (over.status_code, fields_of(over)) == (422, ["body.name"])


def test_e44_the_api_and_the_cli_offer_the_same_states() -> None:
    """META-025, E.44 #6: the API's ``Settable`` and the CLI's choices are ``SETTABLE``.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    assert get_args(Settable) == tuple(s.value for s in SETTABLE) == cmd_device_state.STATES
