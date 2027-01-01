"""The collectors for admins through the API: the list, retire, and restore (MPOS-012, E.89).

Dependencies:
    tests.unit.api.test_api_inventory_edits, api_testkit.

Example:
    $ uv run pytest tests/unit/api/test_api_collectors_retire.py
"""

from tests.contract import contract_samples as s
from tests.unit.api.test_api_inventory_edits import setup
from vakr.config.node import NodeSettings
from vakr.domain.collector_choice import CollectorMode, chosen
from vakr.domain.users import Role
from vakr.replication.serving import ObservationSource

URL = "/api/v1/collectors"


def test_mpos012_an_admin_retires_a_collector_and_brings_it_back() -> None:
    """MPOS-012, SEC-006, DB-003: 403 for an operator, 409 with the reason or for a stale version.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    kit, _, _ = setup()
    fleet = kit.fleet
    east, west = fleet.collectors["east"], fleet.add("collectors", s.collector("west"))
    fleet.collectors["west"] = west
    fleet.health(position="west", ago=3600)
    kit.context.observations = ObservationSource(lambda: (east.id,), lambda: None, fleet.uow)
    admin, operator = kit.socket_client(Role.ADMIN), kit.socket_client(Role.OPERATOR)
    assert operator.get(f"{URL}/records").status_code == 403
    assert operator.post(f"{URL}/{west.id}/retire", json={"version": 1}).status_code == 403

    (first, second) = admin.get(f"{URL}/records").json()["rows"]
    assert (first["name"], first["own"]) == ("east", True)
    assert (second["name"], second["own"], second["standing"]) == ("west", False, "silent")
    assert {"devices_on", "devices_ping", "devices_off", "since", "position"} <= set(second)

    own = admin.post(f"{URL}/{east.id}/retire", json={"version": 1})
    assert (own.status_code, own.json()["code"]) == (409, "refused")
    assert "can't retire its own" in own.json()["message"]
    device = fleet.device("r1", collector_choices=chosen((), east.id, CollectorMode.OFF, s.T0))
    left = admin.post(f"{URL}/{west.id}/retire", json={"version": 1})
    assert (left.status_code, "vakr device collector east on r1" in left.json()["message"]) == (
        409, True)  # fmt: skip
    body = {"devices": [str(device.id)], "collector": "east", "mode": "on"}
    assert admin.post("/api/v1/devices/collector", json=body).status_code == 200

    gone = admin.post(f"{URL}/{west.id}/retire", json={"version": 1})
    assert gone.status_code == 200, gone.text
    assert gone.json()["name"].startswith("west (retired 2026-10-20")
    assert [c["name"] for c in admin.get(URL).json()["items"]] == ["east"]
    assert admin.get(URL).json()["page"]["total"] == 1
    row = admin.get(f"{URL}/records").json()["rows"][-1]
    assert (row["standing"], row["devices_on"], row["position"]) == ("retired", None, "west")
    body |= {"collector": "west"}
    assert admin.post("/api/v1/devices/collector", json=body).status_code == 422
    stale = admin.post(f"{URL}/{west.id}/restore", json={"version": 1})
    assert (stale.status_code, stale.json()["code"]) == (409, "conflict")
    back = admin.post(f"{URL}/{west.id}/restore", json={"version": 2})
    assert (back.status_code, back.json()["name"]) == (200, "west")
    assert [c["name"] for c in admin.get(URL).json()["items"]] == ["east", "west"]


def test_mpos003_a_peer_refuses_both_and_names_the_primary() -> None:
    """MPOS-003, MPOS-012: the peer shows the list, and changes nothing.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    kit, _, _ = setup()
    primary = "https://vakr-east.example.com"
    kit.context.node = NodeSettings(role="peer", position="west", primary_url=primary)
    admin, east = kit.socket_client(Role.ADMIN), kit.fleet.collectors["east"]
    assert admin.get(f"{URL}/records").status_code == 200
    for change in ("retire", "restore"):
        answer = admin.post(f"{URL}/{east.id}/{change}", json={"version": 1})
        assert (answer.status_code, answer.json()["code"]) == (409, "peer_read_only")
        assert primary in answer.json()["message"]
