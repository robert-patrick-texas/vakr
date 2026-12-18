"""``POST /api/v1/devices/{uuid}/interfaces/tier`` and the Ignored tier in the lists (E.45).

An admin sets one tier on many interfaces of a device, or clears Ignore, all
or nothing (E.45 #20, #21). An operator can't. An Ignored interface leaves
the device's Primary and Other lists, the global list and the graphs, and
shows only when a list asks for ``interest=ignored`` (E.45 #18). Each row
carries the ``ifIndex`` of the last discovery, for display (E.45 #22). A
file's interface and a circuit's are refused by their place in the request.

Dependencies:
    pytest; fastapi.testclient; tests.unit.api.api_testkit.

Example:
    $ uv run pytest tests/unit/api/test_api_interface_tiers.py
"""

import uuid

from tests.unit.api.test_api_inventory_edits import DEVICES, fields_of, setup
from vakr.api.schemas_annotations import TagChangeOut
from vakr.config.node import NodeSettings
from vakr.domain.users import Role
from vakr.inventory.model import FILE_OWNER


def test_meta011_an_admin_ignores_and_takes_back_many_interfaces() -> None:
    """META-011, UI-017, E.45 #18, #20 to #22: the route, the sections, and ``ifIndex``.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    kit, admin, csrf = setup()
    device = kit.fleet.device("edge1", poll_address="192.0.2.10")
    ports = [kit.fleet.interface(device, f"Gi0/0/{n}", if_index=n + 11) for n in range(3)]
    url = f"{DEVICES}/{device.id}/interfaces/tier"
    body = {"interfaces": [str(p.id) for p in ports[1:]], "tier": "ignored"}
    done = admin.post(url, json=body, headers=csrf)
    assert done.status_code == 200, done.text
    assert TagChangeOut.model_validate(done.json()).changed == [p.id for p in ports[1:]]
    listed = admin.get(f"{DEVICES}/{device.id}/interfaces").json()["rows"]
    assert [(r["ref"]["name"], r["if_index"]) for r in listed] == [("Gi0/0/0", 11)]
    ignored = admin.get(f"{DEVICES}/{device.id}/interfaces", params={"interest": "ignored"})
    assert [r["ref"]["name"] for r in ignored.json()["rows"]] == ["Gi0/0/1", "Gi0/0/2"]
    assert ignored.json()["rows"][0]["ref"]["markers"] == ["ignored"]
    page = admin.get(f"/api/v1/interfaces/{ports[1].id}").json()  # its own page still finds it
    assert (page["current"]["ref"]["device"], page["current"]["if_index"]) == ("edge1", 12)
    everywhere = admin.get("/api/v1/interfaces").json()["rows"]
    assert [r["ref"]["name"] for r in everywhere] == ["Gi0/0/0"]
    back = admin.post(url, json={"interfaces": [str(ports[1].id)], "tier": None}, headers=csrf)
    assert back.json() == {"changed": [str(ports[1].id)], "unchanged": []}
    note = admin.get(f"/api/v1/interfaces/{ports[1].id}/annotation").json()
    assert (note["interest"], note["effective_interest"]) == (None, "secondary")


def test_meta008_a_tier_change_refuses_by_place_and_role() -> None:
    """META-008, SEC-006, SEC-011, MPOS-003, E.45 #19, #20: who, how many, and which ones.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    kit, admin, csrf = setup()
    device = kit.fleet.device("edge1", poll_address="192.0.2.10")
    port = kit.fleet.interface(device, "Gi0/0/0", if_index=1)
    claimed = kit.fleet.interface(device, "Gi0/0/9", if_index=9, managed_by=FILE_OWNER)
    url = f"{DEVICES}/{device.id}/interfaces/tier"
    wan = admin.patch(f"/api/v1/interfaces/{port.id}/annotation", headers=csrf,
                      json={"version": 1, "wan_circuit": True})  # fmt: skip
    assert wan.status_code == 200, wan.text
    one = {"interfaces": [str(port.id)], "tier": "ignored"}
    refused = admin.post(url, json=one, headers=csrf)
    assert (refused.status_code, fields_of(refused)) == (422, ["body.interfaces[0]"])
    assert "carries a circuit, so it can't be ignored" in refused.text
    patched = admin.patch(f"/api/v1/interfaces/{port.id}/annotation", headers=csrf,
                          json={"version": 2, "interest": "ignored"})  # fmt: skip
    assert (patched.status_code, fields_of(patched)) == (422, ["body.interest"])
    both = {"interfaces": [str(port.id), str(claimed.id)], "tier": "primary"}
    owned = admin.post(url, json=both, headers=csrf)
    assert (owned.status_code, fields_of(owned)) == (409, ["body.interfaces[1]"])
    assert admin.get(f"/api/v1/interfaces/{port.id}/annotation").json()["interest"] is None
    many = {"interfaces": [str(uuid.uuid4()) for _ in range(1_001)], "tier": "primary"}
    assert admin.post(url, json=many, headers=csrf).status_code == 422
    stranger = admin.post(f"{DEVICES}/{uuid.uuid4()}/interfaces/tier", json=one, headers=csrf)
    assert stranger.status_code == 404
    assert admin.post(url, json=one).status_code == 403  # no CSRF token
    operator = kit.client()
    assert kit.login(operator, "olivia").status_code == 200
    token = {"X-CSRF-Token": operator.get("/api/v1/auth/session").json()["csrf_token"]}
    assert operator.post(url, json=one, headers=token).status_code == 403
    assert kit.socket_client(Role.ADMIN).post(url, json=both).status_code == 409
    kit.context.node = NodeSettings("peer", "west", "https://vakr-east.example.net")
    peer = admin.post(url, json=one, headers=csrf)
    assert (peer.status_code, peer.json()["code"]) == (409, "peer_read_only")
