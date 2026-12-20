"""The keyword endpoints: list, add, change, remove and try (META-012, SEC-018, DB-003, E.48).

An admin adds a keyword and it counts at once: the interfaces are worked out
again from their stored descriptions, with no SNMP request. Operators can't
read or change keywords. Writes need the CSRF token, are audited, check the
version, and refuse a bad or unsafe pattern with the field and the reason.

Dependencies:
    pytest; fastapi.testclient; tests.unit.api.api_testkit; tests.contract samples.

Example:
    $ uv run pytest tests/unit/api/test_api_keywords.py
"""

from typing import Any

from fastapi.testclient import TestClient

from tests.contract import contract_samples as s
from tests.unit.api.api_testkit import ApiKit
from vakr.domain.enums import InterestClass
from vakr.domain.interfaces import InterfaceAnnotation
from vakr.domain.paging import PageRequest
from vakr.domain.users import Role

KEYWORDS = "/api/v1/keywords"
DESCRIPTIONS = ("shutdown - spare", "WAN to carrier-x", "SHUTDOWN WAN backup", "user port")


def setup() -> tuple[ApiKit, TestClient, dict[str, str]]:
    """Build the app over one device with four described interfaces; sign in an admin.

    Args:
        None

    Returns:
        tuple: The kit, the admin's client, and its CSRF header.

    Raises:
        None
    """
    kit = ApiKit.create()
    with kit.fleet.uow() as uow:
        device = uow.devices.add(s.device("edge1", poll_address="edge1.example.net"))
        for n, text in enumerate(DESCRIPTIONS):
            mark = InterfaceAnnotation(interest=InterestClass.HIGH) if n == 3 else None
            uow.interfaces.add(s.interface(device.id, f"Gi0/0/{n}", if_index=n + 1,
                                           if_alias=text,
                                           annotation=mark or InterfaceAnnotation()))  # fmt: skip
        uow.commit()
    kit.add_user("adam", Role.ADMIN)
    kit.add_user("olivia", Role.OPERATOR)
    client = kit.client()
    assert kit.login(client, "adam").status_code == 200
    csrf = {"X-CSRF-Token": client.get("/api/v1/auth/session").json()["csrf_token"]}
    return kit, client, csrf


def tiers(kit: ApiKit) -> dict[str, tuple[str, bool]]:
    """Return each interface's tier that counts and whether the WAN page lists it.

    Args:
        kit: The kit.

    Returns:
        dict[str, tuple[str, bool]]: By interface name.

    Raises:
        None
    """
    with kit.fleet.uow() as uow:
        found = uow.interfaces.list_page(PageRequest(50)).items
    return {i.if_name: (i.interest.value, i.on_wan_page) for i in found}


def actions(kit: ApiKit) -> list[str]:
    """Return the actions of the audit log, oldest first.

    Args:
        kit: The kit.

    Returns:
        list[str]: Such as ``keyword.create``.

    Raises:
        None
    """
    with kit.fleet.uow() as uow:
        return [e.action for e in uow.audit.list_page(PageRequest(limit=500)).items]


def shutdown(**more: Any) -> dict[str, Any]:
    """Return the body of a contains keyword that ignores.

    Args:
        **more: Fields to add or replace.

    Returns:
        dict[str, Any]: The body.

    Raises:
        None
    """
    return {"text": "shutdown", "match": "contains", "interest": "ignored", **more}


def test_meta012_an_admin_adds_a_keyword_and_it_counts_at_once() -> None:
    """META-012, E.48 #21: Ignored by a contains keyword, without case; only a mark wins.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    kit, admin, csrf = setup()
    made = admin.post(KEYWORDS, json=shutdown(), headers=csrf)
    assert made.status_code == 201, made.text
    assert made.json()["keyword"]["version"] == 1
    assert made.json()["keyword"]["matches"] is None  # ``changed`` says what the save did
    # The samples were stored without keyword values, so the packaged WAN keyword counts too:
    # Gi0/0/0 and Gi0/0/2 say shutdown; Gi0/0/1 and Gi0/0/2 are on the WAN page by WAN.
    assert made.json()["changed"] == 3
    # Gi0/0/2 says WAN and shutdown: shutdown wins, so it is Ignored and off the WAN page.
    assert tiers(kit) == {"Gi0/0/0": ("ignored", False), "Gi0/0/1": ("primary", True),
                          "Gi0/0/2": ("ignored", False), "Gi0/0/3": ("high", False)}  # fmt: skip
    listed = admin.get(KEYWORDS).json()
    assert [(r["source"], r["text"], r["matches"]) for r in listed["rows"]] == [
        ("packaged", "ISP", 0), ("packaged", "WAN", 2), ("packaged", "UPLINK", 0),
        ("database", "shutdown", 2)]  # fmt: skip
    events = actions(kit)
    assert "keyword.create" in events
    assert events.count("interface.ignore") == 2


def test_meta012_the_wan_page_takes_keywords_and_the_mark_takes_it_off() -> None:
    """E.48 #21, #23, #24, #30: a WAN keyword lists it unless Ignored; a mark takes it off.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    kit, admin, csrf = setup()
    assert admin.post(KEYWORDS, json=shutdown(), headers=csrf).status_code == 201
    listed = admin.get("/api/v1/wan-circuits").json()
    # Gi0/0/2 says WAN and shutdown: shutdown wins, so it is off the WAN page (#21).
    assert [r["ref"]["name"] for r in listed["rows"]] == ["Gi0/0/1"]
    with kit.fleet.uow() as uow:
        ids = {i.if_name: i.id for i in uow.interfaces.list_page(PageRequest(50)).items}
    ignored = admin.get(f"/api/v1/interfaces/{ids['Gi0/0/0']}/annotation").json()
    assert (ignored["effective_interest"], ignored["keyword"]) == ("ignored", "shutdown")
    path = f"/api/v1/interfaces/{ids['Gi0/0/1']}/annotation"
    marked = admin.patch(path, json={"version": 2, "not_wan_circuit": True}, headers=csrf)
    assert marked.status_code == 200, marked.text
    assert (marked.json()["not_wan_circuit"], marked.json()["on_wan_page"]) == (True, False)
    listed = admin.get("/api/v1/wan-circuits").json()
    assert listed["rows"] == []
    both = admin.patch(path, json={"version": 3, "wan_circuit": True}, headers=csrf)
    assert both.status_code == 422


def test_meta012_change_and_remove_check_the_version_and_undo_at_once() -> None:
    """DB-003, E.48: a stale version is 409; Match case narrows it; removing it un-ignores.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    kit, admin, csrf = setup()
    kid = admin.post(KEYWORDS, json=shutdown(), headers=csrf).json()["keyword"]["id"]
    stale = admin.patch(f"{KEYWORDS}/{kid}", json=shutdown(version=7), headers=csrf)
    assert stale.status_code == 409
    upper = shutdown(version=1, match_case=True, text="SHUTDOWN")
    exact = admin.patch(f"{KEYWORDS}/{kid}", json=upper, headers=csrf)
    assert exact.status_code == 200, exact.text
    assert exact.json()["keyword"]["version"] == 2
    assert tiers(kit)["Gi0/0/0"] == ("secondary", False)
    gone = admin.delete(f"{KEYWORDS}/{kid}", headers=csrf)
    assert gone.status_code == 200
    assert admin.delete(f"{KEYWORDS}/{kid}", headers=csrf).status_code == 404
    assert [r["source"] for r in admin.get(KEYWORDS).json()["rows"]] == ["packaged"] * 3


def test_sec018_only_admins_with_csrf_and_bounds_hold() -> None:
    """AUTH-001, CFG-005, POLICY-005: operators 403; no CSRF 403; bad or unsafe text 422.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    kit, admin, csrf = setup()
    operator = kit.client()
    assert kit.login(operator, "olivia").status_code == 200
    assert operator.get(KEYWORDS).status_code == 403
    assert admin.post(KEYWORDS, json=shutdown()).status_code == 403
    bad = (
        ({"text": "(a+)+$", "match": "pattern", "tag": "x"}, "text"),
        ({"text": "two words", "match": "word", "tag": "x"}, "text"),
        ({"text": "x", "match": "word"}, "interest"),
        ({"text": "x", "match": "pattern", "match_case": True, "tag": "x"}, "match_case"),
        ({"text": "x" * 65, "match": "contains", "tag": "x"}, "text"),
        ({"text": "x", "match": "word", "tag": "no spaces"}, "tag"),
        ({"text": "x", "match": "word", "interest": "high"}, "interest"),
    )
    for body, field in bad:
        answer = admin.post(KEYWORDS, json=body, headers=csrf)
        assert answer.status_code == 422, (body, answer.text)
        assert field in answer.text, (body, answer.text)
    assert admin.post(KEYWORDS, json=shutdown(), headers=csrf).status_code == 201
    assert admin.post(KEYWORDS, json=shutdown(), headers=csrf).status_code == 409


def test_meta012_try_matches_without_storing() -> None:
    """E.48: the try box answers what a keyword finds, and stores and audits nothing.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    kit, admin, csrf = setup()
    before = len(actions(kit))
    ckt = {"text": "CKT[0-9]+", "match": "pattern", "tag": "ckt"}
    cases = ((shutdown(), "Te1/1 SHUTDOWN"), (shutdown(match_case=True), "Shutdown"),
             (ckt, "ISP ckt42"))  # fmt: skip
    tried = [admin.post(f"{KEYWORDS}/try", json={"keyword": k, "description": d}, headers=csrf)
             for k, d in cases]  # fmt: skip
    assert [t.json() for t in tried] == [{"matched": True, "found": "shutdown"},
                                         {"matched": False, "found": None},
                                         {"matched": True, "found": "ckt42"}]  # fmt: skip
    assert len(actions(kit)) == before
    assert [r["source"] for r in admin.get(KEYWORDS).json()["rows"]] == ["packaged"] * 3
    slow = {"keyword": {"text": "(a|a)*b", "match": "pattern", "tag": "x"}, "description": "a"}
    assert admin.post(f"{KEYWORDS}/try", json=slow, headers=csrf).status_code == 422


def test_meta012_the_device_page_names_the_keyword_that_ignores() -> None:
    """E.48: a device's Ignored list names the keyword; a marked interface names none.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    _kit, admin, csrf = setup()
    assert admin.post(KEYWORDS, json=shutdown(), headers=csrf).status_code == 201
    rows = admin.get("/api/v1/interfaces", params={"limit": 50}).json()["rows"]
    ids = {r["ref"]["name"]: r["ref"]["interface_id"] for r in rows}
    path = f"/api/v1/interfaces/{ids['Gi0/0/1']}/annotation"
    version = admin.get(path).json()["version"]
    mark = {"interest": "ignored", "version": version}
    assert admin.patch(path, json=mark, headers=csrf).status_code == 200
    device = rows[0]["ref"]["device_id"]
    ignored = admin.get(f"/api/v1/devices/{device}/interfaces", params={"interest": "ignored"})
    named = {r["ref"]["name"]: r["ref"]["keyword"] for r in ignored.json()["rows"]}
    assert named == {"Gi0/0/0": "shutdown", "Gi0/0/1": None, "Gi0/0/2": "shutdown"}
    every = admin.get(f"/api/v1/devices/{device}/interfaces").json()["rows"]
    assert {r["ref"]["keyword"] for r in every} == {None}
