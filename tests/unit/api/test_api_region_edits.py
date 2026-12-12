"""The region write endpoints: META-014, META-008, META-009, MPOS-003, SEC-018, E.41.

Dependencies:
    pytest; tests.unit.api kits; ``vakr.api.schemas_regions``.

Example:
    $ uv run pytest tests/unit/api/test_api_region_edits.py
"""

from tests.contract import contract_samples as samples
from tests.unit.api.test_api_inventory_edits import fields_of, setup
from vakr.api.schemas_regions import RegionRecordOut
from vakr.config.node import NodeSettings
from vakr.domain.paging import PageRequest
from vakr.domain.references import MAX_REFERENCE
from vakr.inventory.model import FILE_OWNER

REGIONS, SITES = "/api/v1/regions", "/api/v1/sites"


def test_meta014_an_admin_adds_moves_removes_and_restores_a_region() -> None:
    """META-014, META-009, DB-003, SEC-018: 201, PATCH, 409 conflict and refused, DELETE, restore.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    kit, admin, csrf = setup()
    top = admin.post(REGIONS, json={"name": "Americas", "code": "AM"}, headers=csrf)
    assert top.status_code == 201, top.text
    made = admin.post(REGIONS, json={"name": "Central", "parent": "AM"}, headers=csrf)
    out = RegionRecordOut.model_validate(made.json())
    assert out.parent is not None
    assert (str(out.parent.id), out.path) == (top.json()["id"], "Americas > Central")
    assert (out.editable, out.version, out.sites, out.regions) == (True, 1, 0, 0)
    url = f"{REGIONS}/{out.id}"
    moved = admin.patch(url, json={"version": 1, "parent": None}, headers=csrf)
    assert (moved.json()["parent"], moved.json()["changes"]) == (
        None, ["parent: Americas -> none"])  # fmt: skip
    stale = admin.patch(url, json={"version": 1, "code": "C"}, headers=csrf)
    assert (stale.status_code, stale.json()["code"]) == (409, "conflict")
    assert admin.post(SITES, json={"name": "dal1", "region": "Central"}, headers=csrf).is_success
    held = admin.delete(url, params={"version": 2}, headers=csrf)
    assert (held.status_code, held.json()["code"]) == (409, "refused")
    assert "1 site(s) and 0 region(s)" in held.json()["message"]
    site = admin.get(SITES).json()["items"][0]["id"]
    assert admin.delete(f"{SITES}/{site}", headers=csrf).is_success
    assert admin.delete(url, params={"version": 2}, headers=csrf).json()["retired"] is True
    back = admin.patch(url, json={"version": 3, "retired": False}, headers=csrf)
    assert (back.json()["retired"], back.json()["version"]) == (False, 4)
    with kit.fleet.uow() as uow:
        events = [e for e in uow.audit.list_page(PageRequest(50)).items
                  if e.object_type == "region"]  # fmt: skip
    assert sorted(e.action for e in events) == ["region.create", "region.create", "region.retire",
                                                "region.update", "region.update"]  # fmt: skip
    assert {e.actor for e in events} == {"adam"}
    assert all(e.request_id for e in events)


def test_api004_region_refusals_name_each_field() -> None:
    """API-004, META-008, E.41: 422 by field, 404, and 409 for a region the file manages.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    kit, admin, csrf = setup()
    filed = kit.fleet.add("regions", samples.region("EMEA", managed_by=FILE_OWNER))
    for body, field in (
        ({"name": "emea"}, "body.name"),
        ({"name": "a > b"}, "body.name"),
        ({"name": "x", "parent": "Nowhere"}, "body.parent"),
        ({"name": "x", "parent": "p" * (MAX_REFERENCE + 1)}, "body.parent"),
        ({"name": "x", "code": "c" * 41}, "body.code"),
        ({"name": "x", "uuid": str(filed.id)}, "body.uuid"),
    ):
        answer = admin.post(REGIONS, json=body, headers=csrf)
        assert (answer.status_code, fields_of(answer)) == (422, [field]), answer.text
    owned = admin.patch(f"{REGIONS}/{filed.id}", json={"version": 1, "code": "E"}, headers=csrf)
    assert (owned.status_code, owned.json()["code"], fields_of(owned)) == (
        409, "managed_by_file", ["body.code"])  # fmt: skip
    missing = f"{REGIONS}/{samples.region().id}"
    assert admin.patch(missing, json={"version": 1}, headers=csrf).status_code == 404
    assert admin.delete(missing, headers=csrf).status_code == 404


def test_mpos003_a_peer_refuses_region_writes() -> None:
    """MPOS-003: 409 ``peer_read_only`` naming the primary; nothing is stored.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    kit, admin, csrf = setup()
    region = kit.fleet.add("regions", samples.region())
    kit.context.node = NodeSettings("peer", "west", "https://vakr-east.example.net")
    for method, url, body in (
        ("POST", REGIONS, {"name": "x"}),
        ("PATCH", f"{REGIONS}/{region.id}", {"version": 1, "code": "x"}),
        ("DELETE", f"{REGIONS}/{region.id}", None),
    ):
        answer = admin.request(method, url, json=body, headers=csrf)
        assert (answer.status_code, answer.json()["code"]) == (409, "peer_read_only")
    with kit.fleet.uow() as uow:
        assert uow.regions.list_page(PageRequest()).items == (region,)
