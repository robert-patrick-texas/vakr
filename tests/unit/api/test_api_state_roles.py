"""Who sets a device's state through the API: viewer, operator, admin (SEC-006, META-026, ADR-040).

An operator sets vakr's own state of any device, one with ``PATCH`` or many
with ``POST /api/v1/devices/state``, and changes no other field but the notes
(``test_api_note_roles.py``): every other write answers 403. A viewer, like a
kiosk display, changes nothing. Only an admin takes up a retired device
again. Each change is audited with its actor (SEC-018). ``test_api_authz.py``
covers every route; this covers the rules inside the state routes.

Dependencies:
    pytest; tests.unit.api.test_api_inventory_edits.

Example:
    $ uv run pytest tests/unit/api/test_api_state_roles.py
"""

from tests.unit.api.test_api_inventory_edits import fields_of, setup
from vakr.domain.enums import AdminState
from vakr.domain.paging import PageRequest
from vakr.domain.source import HIRDIR, FromSource
from vakr.domain.users import Role
from vakr.inventory.model import FILE_OWNER

STATE = "/api/v1/devices/state"


def test_sec006_an_operator_sets_any_devices_state_and_nothing_else() -> None:
    """SEC-006, META-026, E.45 #3, #5, SEC-018: state on every source; 403 for anything else.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    kit, _, _ = setup()
    kit.add_user("vera", Role.VIEWER)
    ours = kit.fleet.device("a1", poll_address="192.0.2.1", credential_ref="network-v2c")
    filed = kit.fleet.device("f1", poll_address="192.0.2.2", managed_by=FILE_OWNER,
                             from_source=FromSource(admin_state=AdminState.ENABLED))  # fmt: skip
    theirs = kit.fleet.device("h1", poll_address="192.0.2.3", managed_by=HIRDIR,
                              from_source=FromSource(admin_state=AdminState.DISABLED))  # fmt: skip
    operator = kit.client()
    assert kit.login(operator, "olivia").status_code == 200
    csrf = {"X-CSRF-Token": operator.get("/api/v1/auth/session").json()["csrf_token"]}
    every = [str(d.id) for d in (ours, filed, theirs)]
    done = operator.post(STATE, json={"devices": every, "admin_state": "maintenance"},
                         headers=csrf)  # fmt: skip
    assert (done.status_code, done.json()["changed"]) == (200, every)
    one = operator.patch(f"/api/v1/devices/{filed.id}",
                         json={"version": 2, "admin_state": "ping"}, headers=csrf)  # fmt: skip
    assert one.status_code == 200, one.text
    record = one.json()
    assert (record["own_admin_state"], record["source_admin_state"], record["admin_state"],
            record["maintenance"]) == ("ping", "enabled", "ping", False)  # fmt: skip
    more = operator.patch(f"/api/v1/devices/{ours.id}",
                          json={"version": 2, "admin_state": "ping", "name": "x"},
                          headers=csrf)  # fmt: skip
    assert (more.status_code, more.json()["message"]) == (
        403, "this needs the admin role: name")  # fmt: skip
    for method, url, body in (("POST", "/api/v1/devices/move", {"devices": every, "site": None}),
                              ("POST", "/api/v1/devices/retire", {"devices": every}),
                              ("DELETE", f"/api/v1/devices/{ours.id}", None)):  # fmt: skip
        assert operator.request(method, url, json=body, headers=csrf).status_code == 403
    with kit.fleet.uow() as uow:
        audit = [e for e in uow.audit.list_page(PageRequest(50)).items
                 if e.action == "device.update"]  # fmt: skip
        hirdir = uow.devices.get(theirs.id)
    assert len(audit) == 4
    assert {e.actor for e in audit} == {"olivia"}
    assert hirdir is not None
    assert (hirdir.admin_state, hirdir.in_maintenance) == (AdminState.DISABLED, True)


def test_sec006_a_viewer_sets_nothing_and_an_operator_never_restores_a_retired_device() -> None:
    """SEC-006, META-026, E.45 #3, #6: 403 for a viewer; 422 for an operator's retired device.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    kit, admin, admin_csrf = setup()
    kit.add_user("vera", Role.VIEWER)
    gone = kit.fleet.device("r1", poll_address="192.0.2.9", credential_ref="network-v2c",
                            own_admin_state=AdminState.RETIRED)  # fmt: skip
    body = {"devices": [str(gone.id)], "admin_state": "enabled"}
    viewer, operator = kit.client(), kit.client()
    for client, name in ((viewer, "vera"), (operator, "olivia")):
        assert kit.login(client, name).status_code == 200
    headers = [{"X-CSRF-Token": c.get("/api/v1/auth/session").json()["csrf_token"]}
               for c in (viewer, operator)]  # fmt: skip
    refused = viewer.post(STATE, json=body, headers=headers[0])
    assert (refused.status_code, refused.json()["message"]) == (403, "this needs the operator role")
    patch = viewer.patch(f"/api/v1/devices/{gone.id}", json={"version": 1, "admin_state": "ping"},
                         headers=headers[0])  # fmt: skip
    assert patch.status_code == 403
    held = operator.post(STATE, json=body, headers=headers[1])
    assert (held.status_code, fields_of(held)) == (422, ["body.devices[0].admin_state"])
    restore = {"version": 1, "admin_state": "enabled"}
    one = operator.patch(f"/api/v1/devices/{gone.id}", json=restore, headers=headers[1])
    assert (one.status_code, fields_of(one)) == (422, ["body.admin_state"])
    back = admin.post(STATE, json=body, headers=admin_csrf)
    assert back.json()["changed"] == [str(gone.id)]
