"""Discover now for many devices over the API: all or none, roles, CSRF (E.48, DISC-010, API-011).

``POST /api/v1/devices/rediscovery`` answers at once with one operation per
device: 202 when it queued any, 200 when every device already waited. One
refused device refuses the whole request with 422 and one field per device,
as the bulk state change does. Operators and admins may ask; viewers and
kiosk displays may not, and a browser needs the CSRF token.

Dependencies:
    pytest; tests.unit.api.api_testkit.

Example:
    $ uv run pytest tests/unit/api/test_api_rediscover_many.py
"""

import uuid

from tests.unit.api.api_testkit import ApiKit
from vakr.domain.enums import AdminState
from vakr.domain.paging import PageRequest
from vakr.domain.users import Role
from vakr.ports.metadata import AuditFilter

URL = "/api/v1/devices/rediscovery"


def test_disc010_e48_operators_queue_many_and_a_second_request_joins() -> None:
    """DISC-010, E.48, API-011: 202 with each new operation; 200 when all already wait.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    kit = ApiKit.create()
    one = kit.fleet.device("core-1.example.net", credential_ref="lab")
    two = kit.fleet.device("core-2.example.net", credential_ref="lab", poll_address="192.0.2.2")
    kit.add_user("olivia", Role.OPERATOR)
    client = kit.client()
    assert kit.login(client, "olivia").status_code == 200
    csrf = {"X-CSRF-Token": client.get("/api/v1/auth/session").json()["csrf_token"]}
    body = {"devices": [str(one.id), str(two.id), str(one.id)]}
    assert client.post(URL, json=body).status_code == 403  # no CSRF token
    asked = client.post(URL, json=body, headers=csrf)
    assert asked.status_code == 202
    queued = asked.json()["queued"]
    assert [q["device_name"] for q in queued] == ["core-1.example.net", "core-2.example.net"]
    assert {q["state"] for q in queued} == {"queued"}
    assert asked.json()["waiting"] == []
    again = client.post(URL, json=body, headers=csrf)
    assert again.status_code == 200
    assert [w["id"] for w in again.json()["waiting"]] == [q["id"] for q in queued]
    with kit.fleet.uow() as uow:
        audit = uow.audit.list_page(PageRequest(), AuditFilter(actor="olivia")).items
    asks = [e for e in audit if e.action == "device.rediscover"]
    assert len(asks) == 2  # one event per request, not one per device
    assert asks[-1].summary.endswith("2 queued, 0 already waiting")
    socket = kit.socket_client(Role.ADMIN)
    assert socket.post(URL, json={"devices": [str(two.id)]}).status_code == 200


def test_disc003_e48_a_refused_device_refuses_all_with_each_reason() -> None:
    """DISC-003, E.48: 422 with ``body.devices[n]`` and the reason of each; nothing queued.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    kit = ApiKit.create()
    good = kit.fleet.device("edge-1.example.net", credential_ref="lab")
    ping = kit.fleet.device("edge-2.example.net", credential_ref="lab", poll_address="192.0.2.2",
                            own_admin_state=AdminState.PING)  # fmt: skip
    socket = kit.socket_client(Role.OPERATOR)
    unknown = uuid.uuid4()
    refused = socket.post(URL, json={"devices": [str(good.id), str(ping.id), str(unknown)]})
    assert refused.status_code == 422
    fields = {f["field"]: f["message"] for f in refused.json()["fields"]}
    assert set(fields) == {"body.devices[1]", "body.devices[2]"}
    assert "Ping state" in fields["body.devices[1]"]
    assert fields["body.devices[2]"] == f"no device {unknown}"
    assert socket.get("/api/v1/operations").json()["page"]["total"] == 0
    too_many = {"devices": [str(uuid.uuid4()) for _ in range(501)]}
    assert socket.post(URL, json=too_many).status_code == 422
    assert socket.post(URL, json={"devices": []}).status_code == 422
    one = {"devices": [str(good.id)]}
    assert kit.socket_client(Role.VIEWER).post(URL, json=one).status_code == 403
    bearer = {"Authorization": f"Bearer {kit.kiosk_token()}"}
    assert kit.client().post(URL, json=one, headers=bearer).status_code == 403
