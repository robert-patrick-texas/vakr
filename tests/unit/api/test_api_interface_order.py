"""``POST /api/v1/devices/{uuid}/interfaces/order``: the number that orders interfaces (E.49).

An operator or an admin sets a number on many interfaces of one device, or
clears it, all or nothing (E.49 #12). The number orders the interfaces inside
their tier, after sticky and WAN circuits, on the device's lists (E.42 #4).
Each row carries its number. A viewer and a kiosk can't set it; a file's
interface is refused by its place in the request; a peer refuses every write.
Each changed interface gets one audit event, and the number has one range
(E.49 #13).

Dependencies:
    pytest; fastapi.testclient; tests.unit.api.api_testkit.

Example:
    $ uv run pytest tests/unit/api/test_api_interface_order.py
"""

import json
import uuid

from tests.unit.api.test_api_inventory_edits import DEVICES, fields_of, setup
from vakr.api.middleware_parts import ORDER_BODY_BYTES
from vakr.config.node import NodeSettings
from vakr.domain.enums import InterestClass
from vakr.domain.interfaces import InterfaceAnnotation
from vakr.domain.paging import PageRequest
from vakr.domain.users import Role
from vakr.inventory.model import FILE_OWNER
from vakr.ports.metadata import AuditFilter


def body(*pairs: tuple[object, object]) -> dict[str, object]:
    """Build an order change from interface and number pairs.

    Args:
        *pairs: Each interface UUID with its number.

    Returns:
        dict[str, object]: The body.

    Raises:
        None
    """
    return {"interfaces": {str(i): n for i, n in pairs}}


def test_life007_an_operator_numbers_interfaces_and_the_lists_follow() -> None:
    """LIFE-007, LIFE-T03, SEC-006, SEC-018, E.49 #9, #11, #12: numbers, order, audit.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    kit, _, _ = setup()
    device = kit.fleet.device("edge1", poll_address="192.0.2.10")
    ports = [kit.fleet.interface(device, f"Gi0/0/{n}", if_index=n + 1) for n in range(4)]
    kit.fleet.interface(device, "Gi0/0/9", if_index=9,
                        annotation=InterfaceAnnotation(sticky=True))  # fmt: skip
    kit.fleet.interface(device, "Te1/1/1", if_index=20,
                        annotation=InterfaceAnnotation(interest=InterestClass.HIGH))  # fmt: skip
    operator = kit.client()
    assert kit.login(operator, "olivia").status_code == 200
    csrf = {"X-CSRF-Token": operator.get("/api/v1/auth/session").json()["csrf_token"]}
    url = f"{DEVICES}/{device.id}/interfaces/order"
    asked = body((ports[3].id, 1), (ports[2].id, 2), (ports[0].id, None))
    done = operator.post(url, json=asked, headers=csrf)
    assert done.status_code == 200, done.text
    assert done.json() == {"changed": [str(ports[3].id), str(ports[2].id)],
                           "unchanged": [str(ports[0].id)]}  # fmt: skip
    rows = operator.get(f"{DEVICES}/{device.id}/interfaces").json()["rows"]
    assert [(r["ref"]["name"], r["display_rank"]) for r in rows] == [
        ("Te1/1/1", None),  # High priority leads
        ("Gi0/0/9", None),  # sticky leads its tier, numbered or not
        ("Gi0/0/3", 1), ("Gi0/0/2", 2),  # then the numbers
        ("Gi0/0/0", None), ("Gi0/0/1", None),  # then natural order
    ]  # fmt: skip
    detail = operator.get(f"{DEVICES}/{device.id}").json()["interfaces"]
    assert [r["name"] for r in detail] == [r["ref"]["name"] for r in rows]  # the TUI's order
    clear = body((ports[3].id, None))
    assert operator.post(url, json=clear, headers=csrf).json()["changed"] == [str(ports[3].id)]
    with kit.fleet.uow() as uow:
        events = uow.audit.list_page(PageRequest(), AuditFilter(actor="olivia")).items
    lines = sorted(e.summary for e in events if e.action == "interface.annotate")
    assert lines == ["edge1 Gi0/0/2: display_rank: none -> 2",
                     "edge1 Gi0/0/3: display_rank: 1 -> none",
                     "edge1 Gi0/0/3: display_rank: none -> 1"]  # fmt: skip
    note = operator.get(f"/api/v1/interfaces/{ports[2].id}/annotation").json()
    patched = operator.patch(f"/api/v1/interfaces/{ports[2].id}/annotation", headers=csrf,
                             json={"version": note["version"], "sticky": True})  # fmt: skip
    assert patched.status_code == 403  # the other annotation fields stay with admins


def test_e49_9_the_high_priority_page_puts_the_number_before_the_device() -> None:
    """E.49 #9, DASH-001: the cross-device lists keep today's rule: the number, then the device.

    The High-priority page, the kiosk and the dashboards' selections read the
    same list, so one check covers them.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    kit, admin, csrf = setup()
    high = InterfaceAnnotation(interest=InterestClass.HIGH)
    for name in ("sw10", "sw2"):
        device = kit.fleet.device(name, poll_address=f"192.0.2.{len(name)}")
        ports = [kit.fleet.interface(device, f"Gi0/0/{n}", if_index=n + 1, annotation=high)
                 for n in range(2)]  # fmt: skip
        numbered = body((ports[1].id, 1), (ports[0].id, 2))
        url = f"{DEVICES}/{device.id}/interfaces/order"
        assert admin.post(url, json=numbered, headers=csrf).status_code == 200
    rows = admin.get("/api/v1/high-priority").json()["rows"]
    assert [(r["ref"]["device"], r["ref"]["name"]) for r in rows] == [
        ("sw2", "Gi0/0/1"), ("sw10", "Gi0/0/1"),
        ("sw2", "Gi0/0/0"), ("sw10", "Gi0/0/0")]  # fmt: skip


def test_e49_12_an_order_change_refuses_by_place_role_and_range() -> None:
    """META-008, SEC-006, SEC-011, MPOS-003, E.49 #11 to #13, E.50: who, how many, which, range.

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
    other = kit.fleet.interface(kit.fleet.device("edge2", poll_address="192.0.2.11"), "Gi0/0/0")
    url = f"{DEVICES}/{device.id}/interfaces/order"

    both = body((port.id, 5), (claimed.id, 6))
    owned = admin.post(url, json=both, headers=csrf)
    assert (owned.status_code, fields_of(owned)) == (409, ["body.interfaces[1]"])
    listed = admin.get(f"{DEVICES}/{device.id}/interfaces").json()["rows"]
    assert {r["display_rank"] for r in listed} == {None}
    for number in (-1, 1_000_001, "5", 2.0):
        bad = admin.post(url, json=body((port.id, number)), headers=csrf)
        assert bad.status_code == 422, number
    top = admin.post(url, json=body((port.id, 1_000_000)), headers=csrf)
    assert top.status_code == 200, top.text
    many = body(*((uuid.uuid4(), 1_000_000) for _ in range(1_000)))
    assert len(json.dumps(many)) < 64 * 1024  # 1,000 fit in api.max_body_bytes (E.30)
    assert admin.post(url, json=many, headers=csrf).status_code == 404  # none is of edge1
    more = body(*((uuid.uuid4(), 1) for _ in range(1_001)))
    assert admin.post(url, json=more, headers=csrf).status_code == 422
    assert admin.post(url, json={"interfaces": {}}, headers=csrf).status_code == 422
    for twice in (
        f'{{"interfaces": {{"{port.id}": 1, "{port.id}": 2}}}}',
        f'{{"interfaces": {{"{port.id}": 1, "{str(port.id).upper()}": 2}}}}',
    ):
        sent = {**csrf, "Content-Type": "application/json"}
        refused = admin.post(url, content=twice, headers=sent)
        assert refused.status_code == 422, twice  # E.50: before anything is saved
        assert f"interface {port.id} is named twice" in refused.text
    assert admin.post(url, json=body((other.id, 1)), headers=csrf).status_code == 404
    stranger = admin.post(f"{DEVICES}/{uuid.uuid4()}/interfaces/order", json=body((port.id, 1)),
                          headers=csrf)  # fmt: skip
    assert stranger.status_code == 404
    assert admin.post(url, json=body((port.id, 1))).status_code == 403  # no CSRF token
    kit.add_user("vera", Role.VIEWER)
    viewer = kit.client()
    assert kit.login(viewer, "vera").status_code == 200
    token = {"X-CSRF-Token": viewer.get("/api/v1/auth/session").json()["csrf_token"]}
    assert viewer.post(url, json=body((port.id, 1)), headers=token).status_code == 403
    kiosk = {"Authorization": f"Bearer {kit.kiosk_token()}"}
    assert kit.client().post(url, json=body((port.id, 1)), headers=kiosk).status_code == 403
    assert kit.socket_client(Role.OPERATOR).post(url, json=body((port.id, 2))).status_code == 200
    kit.context.node = NodeSettings("peer", "west", "https://vakr-east.example.net")
    peer = admin.post(url, json=body((port.id, 3)), headers=csrf)
    assert (peer.status_code, peer.json()["code"]) == (409, "peer_read_only")


def test_e56_18_an_order_never_replaces_another_persons_without_a_word() -> None:
    """E.56 #18, DB-003: the numbers seen must still be stored, or nothing changes.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    kit, admin, csrf = setup()
    device = kit.fleet.device("edge1", poll_address="192.0.2.10")
    one, two, three = (kit.fleet.interface(device, f"Gi0/0/{n}", if_index=n) for n in (1, 2, 3))
    url = f"{DEVICES}/{device.id}/interfaces/order"
    page = {str(p.id): None for p in (one, two, three)}
    first = admin.post(url, json=body((one.id, 1), (two.id, 2)) | {"seen": page}, headers=csrf)
    assert first.status_code == 200, first.text
    # Another person read the same page before that change.
    late = admin.post(url, json=body((three.id, 1), (one.id, 2)) | {"seen": page}, headers=csrf)
    assert (late.status_code, late.json()["code"]) == (409, "conflict")
    assert fields_of(late) == sorted(f"body.seen.{p.id}" for p in (one, two))
    assert late.json()["message"].startswith("someone else changed the order of edge1 (Gi0/0/1 and")
    rows = admin.get(f"{DEVICES}/{device.id}/interfaces").json()["rows"]
    assert {r["ref"]["name"]: r["display_rank"] for r in rows} == {
        "Gi0/0/1": 1, "Gi0/0/2": 2, "Gi0/0/3": None}  # fmt: skip
    again = {r["ref"]["interface_id"]: r["display_rank"] for r in rows}
    done = admin.post(url, json=body((three.id, 1), (one.id, 2)) | {"seen": again}, headers=csrf)
    assert done.status_code == 200, done.text
    assert admin.post(url, json=body((one.id, 9)), headers=csrf).status_code == 200  # as before
    foreign = body((one.id, 1)) | {"seen": {str(uuid.uuid4()): None}}
    assert admin.post(url, json=foreign, headers=csrf).status_code == 404


def test_e56_18_a_full_change_with_every_number_seen_fits() -> None:
    """E.56 #18, SEC-019: 1,000 numbers with 1,000 seen pass; only this route takes so much.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    kit, admin, csrf = setup()
    device = kit.fleet.device("edge1", poll_address="192.0.2.10")
    url = f"{DEVICES}/{device.id}/interfaces/order"
    full = {str(uuid.uuid4()): 1_000_000 for _ in range(1_000)}
    whole = {"interfaces": full, "seen": full}
    assert 64 * 1024 < len(json.dumps(whole)) < ORDER_BODY_BYTES
    # Read and understood: none of the 1,000 is an interface of edge1.
    assert admin.post(url, json=whole, headers=csrf).status_code == 404
    room = {**csrf, "Content-Type": "application/json"}
    beyond = admin.post(url, content=b" " * (ORDER_BODY_BYTES + 1), headers=room)
    assert (beyond.status_code, beyond.json()["code"]) == (413, "body_too_large")
    assert str(ORDER_BODY_BYTES) in beyond.json()["message"]
    other = admin.post(f"{DEVICES}/{device.id}/interfaces/tier", json=whole, headers=csrf)
    assert (other.status_code, "api.max_body_bytes" in other.json()["message"]) == (413, True)
