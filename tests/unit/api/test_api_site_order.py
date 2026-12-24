"""``POST /api/v1/sites/{uuid}/devices/order`` and the display settings (UI-005, SEC-006, E.60).

An operator arranges the devices of a site with numbers and key marks, all or
nothing, and the device list follows: the worst first, then the key devices, the
numbers and the names. A change that rests on an old order is refused. The
display settings are read by everybody and changed by an admin.

Dependencies:
    pytest; fastapi.testclient; tests.unit.api.api_testkit.

Example:
    $ uv run pytest tests/unit/api/test_api_site_order.py
"""

import json
import uuid
from typing import Any

from fastapi.testclient import TestClient

from tests.unit.api.api_testkit import ApiKit
from tests.unit.api.test_api_inventory_edits import DEVICES, fields_of, setup
from vakr.config.node import NodeSettings
from vakr.domain.inventory import Device, Site
from vakr.domain.paging import PageRequest
from vakr.domain.users import Role
from vakr.inventory.edits.site_order import MAX_ORDER_DEVICES
from vakr.inventory.model import FILE_OWNER
from vakr.ports.metadata import AuditFilter

DISPLAY = "/api/v1/settings/display"


def order(new: dict[Any, Any], seen: dict[Any, int | None], key: tuple[Any, ...] = (),
          seen_key: tuple[Any, ...] = ()) -> dict[str, Any]:  # fmt: skip
    """Build the body of an order change.

    Args:
        new: Each device UUID with its number.
        seen: The numbers that the page showed.
        key: The key devices after the change.
        seen_key: The key devices that the page showed.

    Returns:
        dict[str, Any]: The body.

    Raises:
        None
    """
    return {"devices": {str(i): n for i, n in new.items()}, "key": [str(i) for i in key],
            "seen": {str(i): n for i, n in seen.items()},
            "seen_key": [str(i) for i in seen_key]}  # fmt: skip


def arranged() -> tuple[ApiKit, Site, list[Device], TestClient, dict[str, str]]:
    """Build a site with four devices, one of them owned by a file, and sign in an operator.

    Args:
        None

    Returns:
        tuple: The kit, the site, its devices, the operator's client, and its CSRF header.

    Raises:
        None
    """
    kit, _, _ = setup()
    site = kit.fleet.site("Dallas", "DAL1")
    devices = [kit.fleet.device(f"sw{n}", poll_address=f"192.0.2.{n}", site_id=site.id,
                                **({"managed_by": FILE_OWNER} if n == 3 else {}))
               for n in (1, 2, 3, 10)]  # fmt: skip
    client = kit.client()
    assert kit.login(client, "olivia").status_code == 200
    csrf = {"X-CSRF-Token": client.get("/api/v1/auth/session").json()["csrf_token"]}
    return kit, site, devices, client, csrf


def test_e60_20_an_operator_arranges_a_site_and_the_list_follows() -> None:
    """UI-005, SEC-006, SEC-018, E.60 #20 to #23: marks, numbers, names; audit; no version moves.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    kit, site, (sw1, sw2, sw3, sw10), operator, csrf = arranged()
    url = f"/api/v1/sites/{site.id}/devices/order"
    assert [r["name"] for r in operator.get(DEVICES).json()["rows"]] == ["sw1", "sw2", "sw3",
                                                                        "sw10"]  # fmt: skip
    asked = order({sw10.id: 5, sw3.id: None, sw2.id: 9, sw1.id: None},
                  dict.fromkeys((sw1.id, sw2.id, sw3.id, sw10.id)), key=(sw3.id,))  # fmt: skip
    done = operator.post(url, json=asked, headers=csrf)
    assert done.status_code == 200, done.text
    assert done.json() == {"changed": [str(sw10.id), str(sw3.id), str(sw2.id)],
                           "unchanged": [str(sw1.id)]}  # fmt: skip
    for query in ({}, {"site": str(site.id)}, {"sort": "ours"}):
        rows = operator.get(DEVICES, params=query).json()["rows"]
        assert [(r["name"], r["place"], r["key_device"]) for r in rows] == [
            ("sw3", None, True), ("sw10", 5, False), ("sw2", 9, False), ("sw1", None, False)
        ]  # fmt: skip
    named = operator.get(DEVICES, params={"sort": "name"}).json()["rows"]
    assert [r["name"] for r in named] == ["sw1", "sw2", "sw3", "sw10"]
    row = operator.get(f"{DEVICES}/{sw3.id}").json()["row"]
    assert (row["place"], row["key_device"]) == (None, True)
    with kit.fleet.uow() as uow:
        assert uow.devices.get(sw3.id) == sw3  # the record, its version and its owner stay
        events = uow.audit.list_page(PageRequest(), AuditFilter(actor="olivia")).items
    assert sorted(e.summary for e in events if e.action == "device.order") == [
        "sw10 at Dallas: no number -> 5",
        "sw2 at Dallas: no number -> 9",
        "sw3 at Dallas: no number -> no number, key device",
    ]


def test_e60_21_an_old_order_is_refused_whole_and_a_moved_device_has_no_place() -> None:
    """E.60 #21, #22, DB-003: 409 names each device that differs; a place holds at its site.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    kit, site, (sw1, sw2, _, _), operator, csrf = arranged()
    url = f"/api/v1/sites/{site.id}/devices/order"
    first = order({sw1.id: 1, sw2.id: 2}, {sw1.id: None, sw2.id: None})
    assert operator.post(url, json=first, headers=csrf).status_code == 200
    stale = operator.post(url, json=order({sw2.id: 7}, {sw2.id: 2, sw1.id: None}), headers=csrf)
    assert (stale.status_code, stale.json()["code"]) == (409, "conflict")
    assert fields_of(stale) == [f"body.seen.{sw1.id}"]
    marked = order({sw2.id: 7}, {sw2.id: 2}, seen_key=(sw2.id,))  # the page showed a mark
    assert operator.post(url, json=marked, headers=csrf).status_code == 409
    fresh = operator.post(url, json=order({sw2.id: 7}, {sw2.id: 2}, key=(sw2.id,)), headers=csrf)
    assert fresh.json()["changed"] == [str(sw2.id)]
    other = kit.fleet.site("Austin", "AUS1")
    admin = kit.client()
    assert kit.login(admin, "adam").status_code == 200
    token = {"X-CSRF-Token": admin.get("/api/v1/auth/session").json()["csrf_token"]}
    moved = admin.post(f"{DEVICES}/move", json={"devices": [str(sw2.id)], "site": "AUS1"},
                       headers=token)  # fmt: skip
    assert moved.status_code == 200, moved.text
    rows = {r["name"]: r for r in operator.get(DEVICES).json()["rows"]}
    assert (rows["sw2"]["place"], rows["sw2"]["key_device"]) == (None, False)
    assert rows["sw1"]["place"] == 1
    gone = operator.post(url, json=order({sw1.id: 4, sw2.id: 1}, {sw1.id: 1, sw2.id: None}),
                         headers=csrf)  # fmt: skip
    assert (gone.status_code, gone.json()["code"]) == (409, "conflict")
    assert gone.json()["message"] == "sw2 is not at Dallas; read the site again, then change it"
    assert fields_of(gone) == [f"body.seen.{sw2.id}"]  # the page can name it, and drop it
    there = operator.post(f"/api/v1/sites/{other.id}/devices/order",
                          json=order({sw2.id: 3}, {sw2.id: None}), headers=csrf)  # fmt: skip
    assert there.status_code == 200, there.text


def test_e60_21_an_order_refuses_by_role_range_and_size() -> None:
    """SEC-006, SEC-011, SEC-019, MPOS-003, E.60 #21: who, what, and how many.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    kit, site, (sw1, sw2, _, _), operator, csrf = arranged()
    url = f"/api/v1/sites/{site.id}/devices/order"
    for number in (-1, 1_000_001, "5", 2.0):
        bad = operator.post(url, json=order({sw1.id: number}, {sw1.id: None}), headers=csrf)
        assert bad.status_code == 422, number
    for body in (order({sw1.id: 1}, {sw2.id: None}),  # seen lacks the device
                 order({sw1.id: 1}, {sw1.id: None}, key=(sw2.id,)),  # a mark without a number
                 order({}, {}), {"devices": {str(sw1.id): 1}}):  # fmt: skip
        assert operator.post(url, json=body, headers=csrf).status_code == 422, body
    full = order({uuid.uuid4(): 100_000 + n for n in range(MAX_ORDER_DEVICES)}, {})
    full["seen"] = full["devices"]
    assert len(json.dumps(full)) < 64 * 1024  # the largest change fits in api.max_body_bytes
    assert operator.post(url, json=full, headers=csrf).status_code == 404  # no such devices
    more = {str(uuid.uuid4()): 1 for _ in range(MAX_ORDER_DEVICES + 1)}
    assert operator.post(url, json={"devices": more, "seen": more}, headers=csrf).status_code in (
        413, 422)  # fmt: skip
    twice = f'{{"devices": {{"{sw1.id}": 1, "{str(sw1.id).upper()}": 2}}, "seen": {{}}}}'
    sent = {**csrf, "Content-Type": "application/json"}
    assert operator.post(url, content=twice, headers=sent).status_code == 422
    one = order({sw1.id: 1}, {sw1.id: None})
    assert operator.post(f"/api/v1/sites/{uuid.uuid4()}/devices/order", json=one,
                         headers=csrf).status_code == 404  # fmt: skip
    assert operator.post(url, json=one).status_code == 403  # no CSRF token
    kit.add_user("vera", Role.VIEWER)
    viewer = kit.client()
    assert kit.login(viewer, "vera").status_code == 200
    token = {"X-CSRF-Token": viewer.get("/api/v1/auth/session").json()["csrf_token"]}
    assert viewer.post(url, json=one, headers=token).status_code == 403
    kit.context.node = NodeSettings(role="peer", position="west",
                                    primary_url="https://vakr-east.example.net")  # fmt: skip
    peer = operator.post(url, json=one, headers=csrf)
    assert (peer.status_code, peer.json()["code"]) == (409, "peer_read_only")


def test_e60_19_everybody_reads_the_display_settings_and_an_admin_changes_them() -> None:
    """E.60 #19, SEC-006, SEC-018, DB-003: defaults, a change with its version, audit, roles.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    kit, admin, csrf = setup()
    start = {"moves": "large", "shadows": "12", "version": 1, "updated_at": None}
    assert admin.get(DISPLAY).json() == start
    done = admin.patch(DISPLAY, json={"version": 1, "moves": "5ms"}, headers=csrf)
    assert done.status_code == 200, done.text
    assert {**done.json(), "updated_at": None} == {**start, "moves": "5ms", "version": 2}
    assert done.json()["updated_at"] is not None
    stale = admin.patch(DISPLAY, json={"version": 1, "shadows": "all"}, headers=csrf)
    assert (stale.status_code, stale.json()["code"]) == (409, "conflict")
    same = admin.patch(DISPLAY, json={"version": 2, "moves": "5ms"}, headers=csrf)
    assert same.json() == done.json()  # nothing changed, so no new version
    for body in ({"version": 2, "moves": "7ms"}, {"version": 2, "most": "5"}, {"moves": "5ms"}):
        assert admin.patch(DISPLAY, json=body, headers=csrf).status_code == 422, body
    operator = kit.client()
    assert kit.login(operator, "olivia").status_code == 200
    token = {"X-CSRF-Token": operator.get("/api/v1/auth/session").json()["csrf_token"]}
    assert operator.get(DISPLAY).json() == done.json()
    assert operator.patch(DISPLAY, json={"version": 2, "moves": "10ms"},
                          headers=token).status_code == 403  # fmt: skip
    with kit.fleet.uow() as uow:
        events = uow.audit.list_page(PageRequest(), AuditFilter(actor="adam")).items
    assert [e.summary for e in events if e.action == "settings.display"] == [
        "moves that count: large -> 5ms; most shadows: 12 -> 12"]  # fmt: skip
