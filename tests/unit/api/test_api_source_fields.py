"""What the API says of records from hirdir, and how it finds them (META-016, META-020, CFG-020).

Every answer gives vakr's own ``id`` and, where there is one, the ``hid``; a
device is found by either. Lists filter by operator and by a circuit's key.
A record says which of its fields hirdir decides (blueprint E.43).

Dependencies:
    pytest, fastapi.testclient; tests.unit.api.api_testkit.

Example:
    $ uv run pytest tests/unit/api/test_api_source_fields.py
"""

from dataclasses import dataclass
from typing import Any
from uuid import UUID, uuid7

import pytest
from fastapi.testclient import TestClient

from tests.contract import contract_samples as samples
from tests.unit.api.api_testkit import ApiKit
from vakr.domain.enums import AdminState, DeviceForm
from vakr.domain.interfaces import InterfaceAnnotation
from vakr.domain.inventory import Device
from vakr.domain.source import HIRDIR, FromSource
from vakr.domain.users import Role
from vakr.inventory.upstream import Upstream
from vakr.inventory.validate import Checks

HID, OPERATOR, CIRCUIT, CARRIER = uuid7(), uuid7(), uuid7(), uuid7()


@dataclass(slots=True)
class Served:
    """An API over one device of hirdir's and one of vakr's own.

    Attributes:
        kit: The stores and the app.
        client: A client with the admin role, over the socket.
        theirs: The device from hirdir, with a circuit on ``Gi0/0/0``.
        mine: vakr's own device, which nobody operates.
        port: The interface with hirdir's circuit.
    """

    kit: ApiKit
    client: TestClient
    theirs: Device
    mine: Device
    port: UUID


@pytest.fixture
def served() -> Served:
    """Build the API.

    Args:
        None

    Returns:
        Served: The stores, a client, and the records.

    Raises:
        None
    """
    kit = ApiKit.create()
    kit.context.inventory_checks = lambda: Checks(frozenset({"network-v2c"}))
    kit.context.upstream = Upstream("https://hirdir.example.net")
    fleet = kit.fleet
    region = fleet.add("regions", samples.region("Americas", managed_by=HIRDIR, hid=uuid7()))
    site = fleet.add("sites", samples.site("Alpha", code="exa", region_id=region.id,
                                           managed_by=HIRDIR, hid=uuid7()))  # fmt: skip
    said = FromSource("edge1", "edge1.example.net", OPERATOR, "Example Ops", DeviceForm.STACK,
                      AdminState.DISABLED)  # fmt: skip
    theirs = fleet.device("edge1", managed_by=HIRDIR, hid=HID, from_source=said, site_id=site.id)
    mine = fleet.device("lab1", poll_address="192.0.2.50")
    note = InterfaceAnnotation(is_wan_circuit=True, carrier="Example ISP", circuit_type="Satellite",
                               circuit_hid=CIRCUIT, carrier_hid=CARRIER)  # fmt: skip
    port = fleet.interface(theirs, "Gi0/0/0", annotation=note)
    fleet.interface(mine, "Gi0/0/1")
    return Served(kit, kit.socket_client(Role.ADMIN), theirs, mine, port.id)


def rows(client: TestClient, path: str, **params: Any) -> list[str]:
    """List the devices that a list answers with.

    Args:
        client: The client.
        path: The list, below ``/api/v1``.
        **params: Query parameters.

    Returns:
        list[str]: Device names, sorted.

    Raises:
        None
    """
    answer = client.get(f"/api/v1/{path}", params=params)
    assert answer.status_code == 200, answer.text
    found = answer.json()["rows"]
    return sorted(r["name"] if "name" in r else r["ref"]["device"] for r in found)


def test_meta016_a_record_has_both_keys_and_both_states(served: Served) -> None:
    """META-016, META-021: the device's record says what hirdir gave, and which state counts.

    Args:
        served: The API.

    Returns:
        None

    Raises:
        None
    """
    record = served.client.get(f"/api/v1/devices/{served.theirs.id}/record").json()
    assert {k: record[k] for k in ("id", "hid", "hostname", "fqdn", "operator_hid", "operator",
                                   "form", "admin_state", "own_admin_state", "source_admin_state",
                                   "editable", "closed_fields")} == {
        "id": str(served.theirs.id), "hid": str(HID), "hostname": "edge1",
        "fqdn": "edge1.example.net", "operator_hid": str(OPERATOR), "operator": "Example Ops",
        "form": "stack", "admin_state": "disabled", "own_admin_state": "enabled",
        "source_admin_state": "disabled", "editable": True,
        "closed_fields": ["address", "name", "retired", "site"],
    }  # fmt: skip
    own = served.client.get(f"/api/v1/devices/{served.mine.id}/record").json()
    assert (own["hid"], own["source_admin_state"], own["closed_fields"]) == (None, None, [])


def test_meta016_sites_regions_and_interfaces_have_their_keys(served: Served) -> None:
    """META-016, E.43: a site, a region and a circuit give ``hid`` in lists and in records.

    Args:
        served: The API.

    Returns:
        None

    Raises:
        None
    """
    get = served.client.get
    for kind in ("sites", "regions"):
        (listed,) = get(f"/api/v1/{kind}").json()["items"]
        record = get(f"/api/v1/{kind}/{listed['id']}").json()
        assert UUID(listed["hid"]).version == 7
        assert (record["hid"], record["editable"]) == (listed["hid"], True)
        assert "name" in record["closed_fields"]
    port = get(f"/api/v1/interfaces/{served.port}").json()["interface"]
    assert (port["circuit_hid"], port["carrier_hid"], port["circuit_type"]) == (
        str(CIRCUIT), str(CARRIER), "Satellite")  # fmt: skip
    note = get(f"/api/v1/interfaces/{served.port}/annotation").json()
    assert note["closed_fields"] == [
        "carrier", "carrier_circuit_id", "circuit_type", "down_mbps", "enterprise_circuit_id",
        "not_wan_circuit", "port_mbps", "up_mbps", "wan_circuit"]  # fmt: skip
    (wan,) = get("/api/v1/wan-circuits").json()["rows"]
    assert wan["ref"]["circuit_hid"] == str(CIRCUIT)


def test_meta016_a_device_is_found_by_its_hid(served: Served) -> None:
    """META-016: the list's filter and the lookup take the key, in capitals too.

    Args:
        served: The API.

    Returns:
        None

    Raises:
        None
    """
    assert rows(served.client, "devices", hid=str(HID)) == ["edge1"]
    assert rows(served.client, "devices", hid=str(uuid7())) == []
    for key in (str(HID), str(HID).upper(), str(served.theirs.id), "edge1"):
        found = served.client.get("/api/v1/device-lookup", params={"key": key})
        assert found.json()["row"]["device_id"] == str(served.theirs.id)
    ended = served.kit.fleet.device(
        "old1", poll_address="192.0.2.60", managed_by=HIRDIR, hid=uuid7(),
        from_source=FromSource(admin_state=AdminState.RETIRED))  # fmt: skip
    assert rows(served.client, "devices", hid=str(ended.hid)) == ["old1"]  # as the lookup does
    served.kit.fleet.device("new1", poll_address="192.0.2.61", managed_by=HIRDIR, hid=ended.hid)
    assert rows(served.client, "devices", hid=str(ended.hid)) == ["new1"]  # the one in use
    facts = dict(served.client.get(f"/api/v1/devices/{served.theirs.id}").json()["facts"])
    assert facts["Admin state"]["text"] == "disabled (by hirdir)"
    assert (facts["Operator"]["text"], facts["FQDN"]["text"]) == (
        "Example Ops", "edge1.example.net")  # fmt: skip
    own = dict(served.client.get(f"/api/v1/devices/{served.mine.id}").json()["facts"])
    assert "Operator" not in own  # without hirdir nothing changes (META-017)


def test_meta016_lists_filter_by_operator_and_by_circuit(served: Served) -> None:
    """E.43 #22: an operator's label is compared whole, without regard to case.

    Args:
        served: The API.

    Returns:
        None

    Raises:
        None
    """
    for path in ("devices", "interfaces", "wan-circuits"):
        assert rows(served.client, path, operator="example ops") == ["edge1"]
        assert rows(served.client, path, operator="Example") == []
        assert rows(served.client, path, circuit_hid=str(CIRCUIT)) == ["edge1"]
        assert rows(served.client, path, circuit_hid=str(uuid7())) == []
    assert rows(served.client, "devices") == ["edge1", "lab1"]
    choices = served.client.get("/api/v1/devices", params={"hid": str(uuid7())}).json()
    assert choices["operators"] == ["Example Ops"]  # whatever the filter left in view


def test_cfg020_a_refusal_names_hirdir_and_each_field(served: Served) -> None:
    """CFG-020, META-020: 409 ``managed_by_file``, as for a file, but the words name hirdir.

    Args:
        served: The API.

    Returns:
        None

    Raises:
        None
    """
    url = f"/api/v1/devices/{served.theirs.id}"
    answer = served.client.patch(url, json={"version": 1, "name": "x", "comment": "y"})
    body = answer.json()
    assert (answer.status_code, body["code"]) == (409, "managed_by_file")
    why = ("hirdir decides what this would change, so change it there, at "
           f"https://hirdir.example.net/groups/{HID} (META-020)")  # fmt: skip
    assert body["message"] == f"device edge1: {why}"
    assert [(f["field"], f["message"]) for f in body["fields"]] == [
        ("body.name", "managed by hirdir")]  # fmt: skip


def test_cfg020_the_session_says_who_adds_records_and_where_their_pages_are(served: Served) -> None:
    """META-020, E.43 #16, #23: one answer, from which the web UI leaves out and links.

    Args:
        served: The API.

    Returns:
        None

    Raises:
        None
    """
    source = served.client.get("/api/v1/auth/session").json()["inventory_source"]
    assert source["name"] == "hirdir"
    row = next(r for r in served.client.get("/api/v1/devices").json()["rows"] if r["hid"])
    assert (row["source"], row["form"]) == ("hirdir", "stack")
    page = source["pages"][row["form"]] + row["hid"]
    assert page == f"https://hirdir.example.net/groups/{HID}"
    mine = next(r for r in served.client.get("/api/v1/devices").json()["rows"] if not r["hid"])
    assert (mine["source"], mine["form"]) == (None, None)
    wall = {"Authorization": f"Bearer {served.kit.kiosk_token()}"}
    kiosk = served.kit.client().get("/api/v1/auth/session", headers=wall).json()
    assert (kiosk["kind"], kiosk["inventory_source"]) == ("kiosk", None)
    served.kit.context.upstream = None
    assert served.client.get("/api/v1/auth/session").json()["inventory_source"] is None


def test_cfg020_nothing_is_added_beside_hirdir(served: Served) -> None:
    """E.43 #16: 409 ``refused``, with what to do in hirdir.

    Args:
        served: The API.

    Returns:
        None

    Raises:
        None
    """
    for path, body in (("devices", {"name": "r9", "address": "192.0.2.99"}),
                       ("sites", {"name": "fra1"}), ("regions", {"name": "EMEA"})):  # fmt: skip
        answer = served.client.post(f"/api/v1/{path}", json=body)
        assert (answer.status_code, answer.json()["code"]) == (409, "refused")
        assert answer.json()["message"].startswith(f"hirdir adds the {path}")
        assert "tick vakr's box on" in answer.json()["message"]


def test_cfg020_every_refusal_links_to_hirdir(served: Served) -> None:
    """META-020, E.43 #20, #23: a retirement, a move, and a change of the circuit too.

    Args:
        served: The API.

    Returns:
        None

    Raises:
        None
    """
    device, port = f"/api/v1/devices/{served.theirs.id}", f"/api/v1/interfaces/{served.port}"
    chosen = {"devices": [str(served.theirs.id)]}
    for method, path, body, page in (
        ("DELETE", device, None, f"groups/{HID}"),
        ("POST", "/api/v1/devices/move", {**chosen, "site": None}, f"groups/{HID}"),
        ("POST", "/api/v1/devices/retire", chosen, f"groups/{HID}"),
        ("PATCH", f"{port}/annotation", {"version": 1, "carrier": "x"}, f"circuits/{CIRCUIT}"),
    ):
        answer = served.client.request(method, path, json=body)
        assert answer.status_code == 409, path
        assert f"there, at https://hirdir.example.net/{page} " in answer.json()["message"], path
