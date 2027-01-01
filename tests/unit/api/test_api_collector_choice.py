"""The choice of a collector through the API, and the two filters about it (MPOS-009, E.88).

Dependencies:
    tests.unit.api.test_api_inventory_edits, test_api_device_filters, api_testkit.

Example:
    $ uv run pytest tests/unit/api/test_api_collector_choice.py
"""

from dataclasses import replace
from typing import Any

import pytest

from tests.unit.api.api_testkit import ApiKit
from tests.unit.api.test_api_device_filters import names
from tests.unit.api.test_api_inventory_edits import fields_of, setup
from vakr.client.status import list_query
from vakr.domain.collector_choice import CollectorChoice, CollectorMode
from vakr.domain.enums import AdminState, IcmpState, SnmpState
from vakr.domain.users import Role
from vakr.inventory.model import FILE_OWNER
from vakr.query import DeviceListRequest

COLLECTOR = "/api/v1/devices/collector"


def test_mpos009_an_operator_sets_it_and_a_viewer_does_not() -> None:
    """MPOS-009, ADR-042 #3, SEC-006: 200, 403 for a viewer, 409 for a file, 422 by field.

    An operator changes no retired device, as for the state (ADR-040); an admin does.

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
    filed = kit.fleet.device("f1", poll_address="192.0.2.2", managed_by=FILE_OWNER)
    gone = kit.fleet.device("g1", poll_address="192.0.2.3", credential_ref="network-v2c",
                            own_admin_state=AdminState.RETIRED)  # fmt: skip
    viewer, operator = kit.client(), kit.client()
    for client, name in ((viewer, "vera"), (operator, "olivia")):
        assert kit.login(client, name).status_code == 200
    headers = [{"X-CSRF-Token": c.get("/api/v1/auth/session").json()["csrf_token"]}
               for c in (viewer, operator)]  # fmt: skip
    body = {"devices": [str(ours.id)], "collector": "east", "mode": "ping"}
    assert viewer.post(COLLECTOR, json=body, headers=headers[0]).status_code == 403
    done = operator.post(COLLECTOR, json=body, headers=headers[1])
    assert (done.status_code, done.json()) == (
        200, {"changed": [str(ours.id)], "unchanged": []})  # fmt: skip
    record = operator.get(f"/api/v1/devices/{ours.id}/record").json()
    assert (record["collectors_ping_only"], record["collectors_off"]) == (["east"], [])
    for change, status, field in (
        ({"devices": [str(filed.id)]}, 409, "body.devices[0]"),
        ({"devices": [str(gone.id)]}, 422, "body.devices[0].admin_state"),
        ({"mode": "off"}, 422, "body.devices[0].collectors_off"),
        ({"collector": "north"}, 422, "collector"),
        ({"mode": "on again"}, 422, "body.mode"),
    ):
        refused = operator.post(COLLECTOR, json=body | change, headers=headers[1])
        assert (refused.status_code, fields_of(refused)) == (status, [field]), refused.text
    admin = kit.socket_client(Role.ADMIN)
    done = admin.post(COLLECTOR, json=body | {"devices": [str(gone.id)]})
    assert (done.status_code, done.json()["changed"]) == (200, [str(gone.id)])


def test_mpos009_the_two_filters_find_what_is_so_and_what_is_set() -> None:
    """MPOS-009, 12.3, E.88 #7: a stopped, old or Off collector is no proof of "does not reach".

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    kit = ApiKit.create(positions=("east", "west"))
    fleet = kit.fleet
    west = fleet.collectors["west"].id
    for position in ("east", "west"):
        fleet.health(position=position)
    silent: dict[str, Any] = {"icmp": IcmpState.UNREACHABLE, "snmp": SnmpState.TIMEOUT}
    cases: tuple[tuple[str, CollectorMode | None, AdminState, dict[str, Any]], ...] = (
        ("both", None, AdminState.ENABLED, {}),
        ("east-only", None, AdminState.ENABLED, silent),
        ("east-pings", CollectorMode.PING, AdminState.ENABLED, silent),
        ("west-off", CollectorMode.OFF, AdminState.ENABLED, silent),
        ("west-old", None, AdminState.ENABLED, {"ago": 900}),
        ("stopped", None, AdminState.DISABLED, silent),
    )
    for name, mode, state, seen in cases:
        choices = () if mode is None else (CollectorChoice(west, mode, fleet.clock.now_utc()),)
        device = fleet.device(name, collector_choices=choices, own_admin_state=state)
        fleet.poll(device, position="east")
        fleet.poll(device, position="west", **seen)
    client = kit.socket_client(Role.OPERATOR)
    assert sorted(names(client, reached_by_one="true")) == ["east-only", "east-pings"]
    assert sorted(names(client, not_on_everywhere="true")) == ["east-pings", "west-off"]
    assert names(client, reached_by_one="true", not_on_everywhere="true") == ["east-pings"]
    assert len(names(client)) == 6


@pytest.mark.parametrize("name", ["reached_by_one", "not_on_everywhere"])
def test_mpos009_the_command_line_asks_the_api_for_the_same_list(name: str) -> None:
    """TUI-003, E.88 #7: the client over the socket leaves no filter out.

    Args:
        name: The filter.

    Returns:
        None

    Raises:
        None
    """
    assert (name, "true") in list_query(replace(DeviceListRequest(), **{name: True}))
    assert name not in dict(list_query(DeviceListRequest()))
