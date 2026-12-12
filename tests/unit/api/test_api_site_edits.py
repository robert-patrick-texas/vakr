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

from fastapi.testclient import TestClient

from tests.contract import contract_samples as samples
from tests.unit.api.test_api_inventory_edits import fields_of, setup
from vakr.api.schemas_sites import BulkOut, SiteRecordOut
from vakr.config.node import NodeSettings
from vakr.domain.enums import AdminState
from vakr.domain.paging import PageRequest
from vakr.inventory.model import FILE_OWNER

SITES, MOVE, RETIRE = "/api/v1/sites", "/api/v1/devices/move", "/api/v1/devices/retire"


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
