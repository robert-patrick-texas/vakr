"""Custom pages over the API: who makes them, templates, previews, and devices (ADR-041, E.61).

Dependencies:
    pytest; fastapi.testclient; tests.unit.api.api_testkit, tests.unit.query.page_testkit.

Example:
    $ uv run pytest tests/unit/api/test_api_custom_pages.py
"""

import uuid
from typing import Any

import pytest
from fastapi.testclient import TestClient

from tests.unit.api.api_testkit import ApiKit
from tests.unit.query.page_testkit import OPERATOR, PageFleet, page_fleet
from vakr.api.schemas_dashboards import DashboardCreate, DashboardOut
from vakr.dashboards.templates import StandardPage, free_name, template
from vakr.domain.dashboard_kinds import SectionKind
from vakr.domain.dashboards import MAX_NAME_LENGTH
from vakr.domain.paging import PageRequest
from vakr.domain.users import Role

PAGES = "/api/v1/dashboards"
USERS = {"olivia": Role.OPERATOR, "adam": Role.ADMIN, "vera": Role.VIEWER}


def setup() -> tuple[ApiKit, PageFleet]:
    """Build the app over the page fleet, with one account for each role.

    Args:
        None

    Returns:
        tuple[ApiKit, PageFleet]: The app and the fleet.

    Raises:
        None
    """
    fleet = page_fleet()
    kit = ApiKit.create(fleet=fleet.fleet)
    for name, role in USERS.items():
        kit.add_user(name, role)
    return kit, fleet


def signed_in(kit: ApiKit, name: str) -> TestClient:
    """Sign a person in; every request of the client carries the CSRF token.

    Args:
        kit: The app.
        name: The account.

    Returns:
        TestClient: The client.

    Raises:
        None
    """
    client = kit.client()
    assert kit.login(client, name).status_code == 200
    client.headers["X-CSRF-Token"] = client.get("/api/v1/auth/session").json()["csrf_token"]
    return client


def audited(kit: ApiKit) -> list[tuple[str, str]]:
    """List who did what to a page, from the audit log.

    Args:
        kit: The app.

    Returns:
        list[tuple[str, str]]: Actor and action, oldest first.

    Raises:
        None
    """
    with kit.fleet.uow() as uow:
        events = uow.audit.list_page(PageRequest(limit=100)).items
    found = [(e.actor, e.action) for e in events if e.action.startswith("dashboard.")]
    return sorted(found, key=lambda e: e[1])


def test_sec006_operators_make_change_and_delete_pages_that_everyone_sees() -> None:
    """SEC-006, SEC-018, E.61 #17: no page is private or has an owner; a kiosk only reads.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    kit, _ = setup()
    olivia, adam, vera = (signed_in(kit, name) for name in USERS)
    made = olivia.post(PAGES, json={"name": "Night shift"})
    assert made.status_code == 201, made.text
    page = DashboardOut.model_validate(made.json())
    assert (page.created_by, page.about, page.version) == ("olivia", "set", 1)
    own = f"{PAGES}/{page.id}"
    wall = kit.client()
    wall.headers["Authorization"] = f"Bearer {kit.kiosk_token()}"
    for reader in (vera, wall, adam):
        assert reader.get(own).json() == made.json()
        assert [r["name"] for r in reader.get(PAGES).json()["rows"]] == ["Night shift"]
    for reader in (vera, wall):
        for refused in (reader.post(PAGES, json={"name": "x"}), reader.delete(own),
                        reader.patch(own, json={"version": 1, "name": "x"}),
                        reader.post(f"{PAGES}/preview", json={"name": "x"})):  # fmt: skip
            assert (refused.status_code, refused.json()["code"]) == (403, "forbidden")
    changed = adam.patch(own, json={"version": 1, "description": "by the admin"})
    assert changed.json()["updated_by"] == "adam"
    assert olivia.patch(own, json={"version": 1, "name": "late"}).status_code == 409
    assert olivia.delete(own).status_code == 204  # the admin's change does not lock it
    assert audited(kit) == [("olivia", "dashboard.create"), ("olivia", "dashboard.delete"),
                            ("adam", "dashboard.update")]  # fmt: skip


@pytest.mark.parametrize("page", list(StandardPage))
def test_e61_18_a_template_is_the_body_of_a_copy(page: StandardPage) -> None:
    """E.61 #18: an operator posts it as it is, twice, and each copy opens.

    Args:
        page: The standard page.

    Returns:
        None

    Raises:
        None
    """
    kit, fleet = setup()
    olivia = signed_in(kit, "olivia")
    params = {"site": str(fleet.sites["Mesa"].id)} if page is StandardPage.SITE else {}
    names = []
    for _ in range(2):
        body = olivia.get(f"{PAGES}/templates/{page.value}", params=params)
        assert body.status_code == 200, body.text
        DashboardCreate.model_validate(body.json())
        made = olivia.post(PAGES, json=body.json())
        assert made.status_code == 201, made.text
        assert made.json()["widgets"] == body.json()["widgets"]
        names.append(made.json()["name"])
        view = olivia.get(f"{PAGES}/{made.json()['id']}/view")
        assert view.status_code == 200, view.text
        assert [w["kind"] for w in view.json()["widgets"]] == [
            w["kind"] for w in body.json()["widgets"]]  # fmt: skip
    title = {"overview": "Overview", "site": "Mesa", "device": "Device"}[page.value]
    assert names == [f"{title}, copy", f"{title}, copy 2"]


def test_e61_19_the_templates_hold_every_section_of_the_standard_pages() -> None:
    """E.61 #19: a new kind joins a template, or this list of kinds that no standard page has.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    site = page_fleet().sites["Mesa"]
    drafts = [template(StandardPage.OVERVIEW), template(StandardPage.SITE, site),
              template(StandardPage.DEVICE)]  # fmt: skip
    used = {w.kind.value for d in drafts for w in d.widgets}
    only_custom = {"ping_graph", "site_graphs", "bands", "note"}
    assert used == {k.value for k in SectionKind} - only_custom | {"ranking"}


def test_e61_18_a_site_page_needs_its_site_and_no_other_page_takes_one() -> None:
    """E.61 #18: 422 names the field, and an unknown site or page is refused.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    kit, fleet = setup()
    vera, base = signed_in(kit, "vera"), f"{PAGES}/templates"
    mesa = {"site": str(fleet.sites["Mesa"].id)}
    for answer in (vera.get(f"{base}/site"), vera.get(f"{base}/overview", params=mesa)):
        assert answer.status_code == 422
        assert answer.json()["fields"][0]["field"] == "site"
    assert vera.get(f"{base}/site", params={"site": str(uuid.uuid4())}).status_code == 404
    assert vera.get(f"{base}/wall").status_code == 422
    long = "n" * (MAX_NAME_LENGTH + 20)
    assert free_name(long, ()) == "n" * (MAX_NAME_LENGTH - 6) + ", copy"


def test_e61_2_a_page_for_any_device_is_opened_by_the_device_s_address() -> None:
    """E.61 #2, #13 and #14: one page, any device, and the way to the next one.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    kit, fleet = setup()
    olivia = signed_in(kit, "olivia")
    body = {"name": "Router review", "about": "device", "widgets": [
        {"kind": "key_figures", "title": "Figures"},
        {"kind": "interface_table", "title": "Uplinks", "which": "wan_sticky"},
        {"kind": "bands", "title": "Circuits", "look": "three",
         "interfaces": [str(fleet.ports["mesa-core-01 Gi1/0/1"].id)]},
    ]}  # fmt: skip
    page = olivia.post(PAGES, json=body).json()
    assert (page["about"], olivia.get(PAGES).json()["rows"][0]["about"]) == ("device", "device")
    view = f"{PAGES}/{page['id']}/view"

    def opened(name: str) -> dict[str, Any]:
        """Open the page for one device.

        Args:
            name: The device.

        Returns:
            dict[str, Any]: The answer.

        Raises:
            None
        """
        answer = olivia.get(view, params={"device": str(fleet.devices[name].id)})
        assert answer.status_code == 200, answer.text
        return answer.json()

    mesa = opened("mesa-rtr-01")
    assert [mesa[k]["name"] for k in ("previous", "device", "next")] == [
        "mesa-core-01", "mesa-rtr-01", "mesa-rtr-02"]  # fmt: skip
    assert [r["ref"]["name"] for r in mesa["widgets"][1]["interfaces"]] == ["Gi0/0/1", "Gi0/0/0"]
    assert len(mesa["widgets"][2]["interfaces"]) == 1  # a chosen circuit of any device
    assert opened("oak-rtr-01")["widgets"][1]["total"] == 0
    first = olivia.get(view).json()
    assert (first["device"], first["next"]["name"]) == (None, "elm-sw-01")
    assert olivia.get(view, params={"device": str(uuid.uuid4())}).status_code == 404
    plain = olivia.post(PAGES, json={"name": "Set"}).json()["id"]
    refused = olivia.get(f"{PAGES}/{plain}/view",
                         params={"device": str(fleet.devices["oak-rtr-01"].id)})  # fmt: skip
    assert (refused.status_code, refused.json()["fields"][0]["field"]) == (422, "device")
    turned = olivia.patch(f"{PAGES}/{page['id']}", json={"version": 1, "about": "set"})
    assert turned.json()["fields"][0]["field"] == "widgets[0].kind"  # its figures need a device


def test_e61_20_a_preview_makes_the_checks_of_a_save_and_stores_nothing() -> None:
    """E.61 #20: the same answer as ``view``, no page, and no audit record.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    kit, fleet = setup()
    olivia = signed_in(kit, "olivia")
    body = {"name": "Draft", "widgets": [
        {"kind": "devices", "title": "Routers", "look": "map", "per_site": "one",
         "devices": [{"by": "pattern", "text": "*-RTR-*"},
                     {"by": "site", "id": str(fleet.sites["Oak"].id), "without": True}]},
        {"kind": "note", "title": "Note", "text": "<b>plain</b>"},
    ]}  # fmt: skip
    shown = olivia.post(f"{PAGES}/preview", json=body)
    assert shown.status_code == 200, shown.text
    plot, note = shown.json()["widgets"]
    assert [d["name"] for d in plot["selection"]["devices"]] == ["mesa-rtr-01"]
    assert note["text"] == "<b>plain</b>"  # as typed: a page shows it as text
    assert olivia.get(PAGES).json()["rows"] == []
    assert audited(kit) == []
    saved = olivia.post(PAGES, json=body).json()
    again = olivia.get(f"{PAGES}/{saved['id']}/view").json()
    assert again["widgets"] == shown.json()["widgets"]


@pytest.mark.parametrize(
    ("section", "field"),
    [
        ({"kind": "devices", "devices": [{"by": "tag", "id": str(uuid.uuid4())}]},
         "widgets[0].devices[0].id"),
        ({"kind": "devices", "devices": [{"by": "device", "id": str(uuid.uuid4())}]},
         "widgets[0].devices[0].id"),
        ({"kind": "bands", "interfaces": [str(uuid.uuid4())]}, "widgets[0].interfaces"),
        ({"kind": "site_facts", "site_id": str(uuid.uuid4())}, "widgets[0].site_id"),
        ({"kind": "interface_table", "which": "chosen"}, "widgets[0].interfaces"),
        ({"kind": "events", "look": "bars"}, "widgets.0"),
        ({"kind": "devices", "devices": [{"by": "pattern", "text": "a" * 65}]}, "widgets.0"),
    ],
)  # fmt: skip
def test_cfg004_a_section_that_names_nothing_is_refused_by_its_path(
    section: dict[str, Any], field: str
) -> None:
    """CFG-004, E.61 #7: a save and a preview refuse the same, naming the section.

    Args:
        section: A section that can't stand.
        field: Where the answer says the fault is.

    Returns:
        None

    Raises:
        None
    """
    kit, _ = setup()
    olivia = signed_in(kit, "olivia")
    body = {"name": "x", "widgets": [{"title": "t", **section}]}
    for path in (PAGES, f"{PAGES}/preview"):
        answer = olivia.post(path, json=body)
        assert answer.status_code == 422, answer.text
        assert field in answer.json()["fields"][0]["field"], answer.text


def test_e61_20_the_search_offers_terms_with_the_devices_that_they_cover() -> None:
    """E.61 #20: a pattern first, then groups of devices, then single devices.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    kit, fleet = setup()
    vera = signed_in(kit, "vera")

    def rows(**params: Any) -> list[tuple[str, str, int]]:
        """Search.

        Args:
            **params: The query.

        Returns:
            list[tuple[str, str, int]]: Sort, label and count of each term.

        Raises:
            None
        """
        answer = vera.get(f"{PAGES}/choices", params=params)
        assert answer.status_code == 200, answer.text
        return [(r["by"], r["label"], r["devices"]) for r in answer.json()["rows"]]

    assert rows(q="mesa") == [
        ("pattern", "names like mesa*", 3), ("site", "site Mesa (Americas > West)", 3),
        ("device", "device mesa-core-01", 1), ("device", "device mesa-rtr-01", 1),
        ("device", "device mesa-rtr-02", 1)]  # fmt: skip
    assert rows(q="*-rtr-0?") == [("pattern", "names like *-rtr-0?", 3)]
    assert rows(q="americas", limit=2)[1:] == [("region", "region Americas", 4)]
    assert rows(q="example")[1:] == [("operator", "organization Example Org", 1)]
    found = vera.get(f"{PAGES}/choices", params={"q": "example"}).json()["rows"][1]
    assert (found["id"], found["text"]) == (str(OPERATOR), None)
    everything = vera.get(f"{PAGES}/choices", params={"limit": 50}).json()
    assert everything["total"] == len(everything["rows"]) == 14
    assert "device old-rtr-01" not in {r["label"] for r in everything["rows"]}  # retired
    assert {("tag", "tag key", 1), ("group", "group far", 1), ("kind", "kind unknown", 5)} <= set(
        rows(limit=50)
    )
    assert fleet.devices["old-rtr-01"].name == "old-rtr-01"
    assert vera.get(f"{PAGES}/choices", params={"limit": 51}).status_code == 422
