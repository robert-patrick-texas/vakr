"""Asking for a check over the API: who may, what is refused, and the answers (MPOS-011, E.85).

The request answers at once; ``CollectorOperations`` on the same store then
moves the operation as a collector does. The talk between two nodes is in
``tests/unit/app/collector/test_col_checks.py``.

Dependencies:
    pytest; tests.unit.api.api_testkit; vakr.operations.

Example:
    $ uv run pytest tests/unit/api/test_api_checks.py
"""

import uuid
from datetime import timedelta
from typing import Any

from fastapi.testclient import TestClient

from tests.contract.contract_samples import T0
from tests.unit.api.api_testkit import ApiKit
from vakr.config.node import NodeSettings
from vakr.domain.check_answers import CheckAnswer, PingAnswer, SnmpAnswer
from vakr.domain.enums import AdminState
from vakr.domain.users import Role
from vakr.operations import CollectorOperations

CHECK = "/api/v1/devices/check"


def operator(kit: ApiKit) -> tuple[TestClient, dict[str, str]]:
    """Sign in an operator and return the client with its CSRF header.

    Args:
        kit: The kit.

    Returns:
        tuple: The client and ``{"X-CSRF-Token": ...}``.

    Raises:
        None
    """
    kit.add_user("olivia", Role.OPERATOR)
    client = kit.client()
    assert kit.login(client, "olivia").status_code == 200
    csrf = client.get("/api/v1/auth/session").json()["csrf_token"]
    return client, {"X-CSRF-Token": csrf}


def test_mpos011_a_check_answers_at_once_and_ends_with_each_collectors_answer() -> None:
    """MPOS-011, API-011: 202 at once, on a peer too; then one answer for each collector.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    kit = ApiKit.create(positions=("east", "west"))
    kit.context.node = NodeSettings("peer", "west", "https://vakr-east.example.net")
    off = kit.fleet.device("off1", own_admin_state=AdminState.DISABLED)
    client, csrf = operator(kit)
    asked = client.post(CHECK, json={"devices": [str(off.id)]}, headers=csrf)
    assert asked.status_code == 202
    (op,) = asked.json()["queued"]
    assert (op["kind"], op["state"], op["target_id"], op["answer"]) == ("check", "queued", None, [])
    again = client.post(CHECK, json={"devices": [str(off.id)]}, headers=csrf)
    assert (again.status_code, again.json()["waiting"][0]["id"]) == (200, op["id"])
    east, west = (kit.fleet.collectors[name].id for name in ("east", "west"))
    runs = CollectorOperations(kit.fleet.uow, kit.fleet.clock, west)
    claimed = runs.claim(runs.pending()[0])
    assert claimed is not None
    seen = SnmpAnswer(61_000, name="off1", uptime_ticks=100)
    runs.finish(claimed, (CheckAnswer(west, T0, PingAnswer(1, 60_000), seen),
                          CheckAnswer(east, T0, error="the other node can't be reached")),
                None)  # fmt: skip
    done: Any = client.get(f"/api/v1/operations/{op['id']}").json()
    assert (done["state"], done["result"], done["error"]) == ("succeeded", None, None)
    assert [a["position"] for a in done["answer"]] == ["west", "east"]
    assert done["answer"][0]["ping"] == {"sent": 1, "rtt_us": 60_000, "error": None}
    assert done["answer"][0]["snmp"]["name"] == "off1"
    assert done["answer"][1]["ping"] is None
    assert done["answer"][1]["error"] == "the other node can't be reached"
    # The page reads each kind alone, and a check is no rediscovery on the overview.
    kinds = {k: client.get("/api/v1/operations", params={"kind": k}).json()["page"]["total"]
             for k in ("check", "rediscovery")}  # fmt: skip
    assert kinds == {"check": 1, "rediscovery": 0}
    feeds = {f["kind"]: f for f in client.get("/api/v1/overview").json()["events"]}
    assert feeds["rediscovery"]["rows"] == []


def test_mpos011_checks_are_followed_by_their_ids_behind_many_newer_ones() -> None:
    """MPOS-011, E.85: what other people ask for since hides no check from the one who follows it.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    kit = ApiKit.create()
    devices = [str(kit.fleet.device(f"edge{n}", poll_address=f"192.0.2.{n + 1}").id)
               for n in range(22)]  # fmt: skip
    client, csrf = operator(kit)

    def asked(ids: list[str]) -> list[str]:
        """Ask for a check, a second after the last one.

        Args:
            ids: The devices.

        Returns:
            list[str]: The operations.

        Raises:
            None
        """
        kit.fleet.clock.advance(timedelta(seconds=1))
        made = client.post(CHECK, json={"devices": ids}, headers=csrf).json()["queued"]
        return [op["id"] for op in made]

    mine = asked(devices[:2])
    asked(devices[2:])
    newest = client.get("/api/v1/operations", params={"kind": "check", "limit": 14}).json()
    assert not {op["id"] for op in newest["rows"]} & set(mine)
    found = client.get("/api/v1/operations", params={"id": [*reversed(mine), str(uuid.uuid4())]})
    assert [op["id"] for op in found.json()["rows"]] == [*reversed(mine)]
    assert found.json()["rows"][0]["device_name"] == "edge1"
    assert found.json()["page"] == {"limit": 100, "total": 2, "next_cursor": None}
    many = [str(uuid.uuid4()) for _ in range(101)]
    assert client.get("/api/v1/operations", params={"id": many}).status_code == 422


def test_mpos011_a_refusal_names_each_device_and_an_unknown_collector() -> None:
    """E.85: all or none, 100 at most, never for a retired device, and a known collector only.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    kit = ApiKit.create()
    core = kit.fleet.device("core1")
    gone = kit.fleet.device("gone1", poll_address="192.0.2.9",
                            own_admin_state=AdminState.RETIRED)  # fmt: skip
    client, csrf = operator(kit)

    def ask(**body: object) -> Any:
        """Ask for a check.

        Args:
            **body: The request.

        Returns:
            Any: The response.

        Raises:
            None
        """
        return client.post(CHECK, json=body, headers=csrf)

    refused = ask(devices=[str(core.id), str(gone.id)])
    assert refused.status_code == 422
    assert [f["field"] for f in refused.json()["fields"]] == ["body.devices[1]"]
    assert "gone1 is retired" in refused.json()["fields"][0]["message"]
    assert ask(devices=[str(uuid.uuid4()) for _ in range(101)]).status_code == 422
    unknown = ask(devices=[str(core.id)], collector="wset")
    assert unknown.status_code == 422
    assert "no collector 'wset'; vakr knows" in unknown.json()["message"]
    assert client.get("/api/v1/operations").json()["page"]["total"] == 0
    only = ask(devices=[str(core.id)], collector="East").json()
    assert only["queued"][0]["target_id"] == str(kit.fleet.collectors["east"].id)
