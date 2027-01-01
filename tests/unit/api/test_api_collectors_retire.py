"""The collectors for admins through the API: the list, retire, and restore (MPOS-012, E.89).

Dependencies:
    tests.unit.api.test_api_inventory_edits, api_testkit.

Example:
    $ uv run pytest tests/unit/api/test_api_collectors_retire.py
"""

from tests.contract import contract_samples as s
from tests.contract.contract_metadata_operations import operation
from tests.unit.api.test_api_inventory_edits import setup
from vakr.config.node import NodeSettings
from vakr.domain.check_answers import CheckAnswer
from vakr.domain.collector_choice import CollectorMode, chosen
from vakr.domain.collector_retirement import retired
from vakr.domain.operations import OperationKind
from vakr.domain.users import Role
from vakr.inventory.model import DeviceEntry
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

    kit.context.node = NodeSettings(peer_url="https://vakr-west.example.net")
    gone = admin.post(f"{URL}/{west.id}/retire", json={"version": 1})
    assert gone.status_code == 200, gone.text
    assert "still asks https://vakr-west.example.net" in gone.json()["notes"][-1]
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


def test_mpos013_an_admin_sets_what_a_new_device_gets() -> None:
    """MPOS-013, E.90 #2, SEC-006: a device that is added next has it; no answer has a token.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    kit, _, _ = setup()
    west = kit.fleet.add("collectors", s.collector("west"))
    admin, operator = kit.socket_client(Role.ADMIN), kit.socket_client(Role.OPERATOR)
    body = {"version": 1, "mode": "off"}
    assert operator.post(f"{URL}/{west.id}/start", json=body).status_code == 403
    done = admin.post(f"{URL}/{west.id}/start", json=body)
    assert (done.status_code, done.json()["notes"]) == (
        200, ["the devices of today keep what they have"])  # fmt: skip
    assert admin.post(f"{URL}/{west.id}/start", json=body).json()["code"] == "conflict"
    wrong = admin.post(f"{URL}/{west.id}/start", json={"version": 2, "mode": "later"})
    assert wrong.status_code == 422
    row = admin.get(f"{URL}/records").json()["rows"][-1]
    assert (row["name"], row["starts"], row["standing"]) == ("west", "off", "waits")
    made = admin.post("/api/v1/devices", json={"name": "r9", "address": "192.0.2.9"})
    assert made.status_code == 201, made.text
    assert made.json()["collectors_off"] == ["west"]


def test_mpos003_a_peer_refuses_each_change_and_names_the_primary() -> None:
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
    for change in ("retire", "restore", "start"):
        body = {"version": 1} | ({"mode": "off"} if change == "start" else {})
        answer = admin.post(f"{URL}/{east.id}/{change}", json=body)
        assert (answer.status_code, answer.json()["code"]) == (409, "peer_read_only")
        assert primary in answer.json()["message"]


def test_mpos012_old_operations_keep_the_position_of_a_retired_collector() -> None:
    """MPOS-012, E.89 #1: the answer of a check, and a rediscovery in the events of the overview.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    kit, _, _ = setup()
    fleet, now = kit.fleet, kit.fleet.clock.now_utc()
    west = fleet.add("collectors", s.collector("west"))
    device = fleet.device("r1")
    check = operation(device.id, kind=OperationKind.CHECK, requested_at=now).claimed(west.id, now)
    walk = operation(device.id, requested_at=now).claimed(west.id, now)
    with fleet.uow() as uow:
        uow.operations.add(check.succeeded(now, (CheckAnswer(west.id, now, error="silent"),)))
        uow.operations.add(walk.failed(now, "timeout"))
        uow.collectors.update(retired(west, now, now.date(), ()), writer=west.managed_by)
        uow.commit()
    client = kit.socket_client(Role.ADMIN)
    rows = client.get("/api/v1/operations").json()["rows"]
    (answer,) = next(r["answer"] for r in rows if r["kind"] == "check")
    assert answer["position"] == "west"
    feeds = {f["kind"]: f for f in client.get("/api/v1/overview").json()["events"]}
    (event,) = feeds["rediscovery"]["rows"]
    assert event["position"] == "west"


def test_mpos013_the_admin_page_hears_of_a_device_of_the_file() -> None:
    """MPOS-013, E.90 #3: a start mode that stops a device of ``inventory.toml`` is refused.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    kit, _, _ = setup()
    kit.fleet.add("collectors", s.collector("west"))
    filed = DeviceEntry("devices[0]", "f1", "192.0.2.9", collectors_off=("west",))
    kit.context.filed = lambda: (filed,)
    client, east = kit.socket_client(Role.ADMIN), kit.fleet.collectors["east"].id
    said = client.post(f"{URL}/{east}/start", json={"version": 1, "mode": "off"})
    assert (said.status_code, said.json()["code"]) == (409, "refused")
    assert "1 device of inventory.toml: f1; first name east in" in said.json()["message"]
