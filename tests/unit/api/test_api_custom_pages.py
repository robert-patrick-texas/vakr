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
from vakr.dashboards.service import DashboardService
from vakr.dashboards.templates import StandardPage, free_name, template
from vakr.domain.dashboard_kinds import SectionKind
from vakr.domain.dashboard_sections import Section
from vakr.domain.dashboard_widgets import Widget
from vakr.domain.dashboards import MAX_NAME_LENGTH, Dashboard, UnreadableDashboard
from vakr.domain.ids import DashboardId, new_id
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
                        reader.patch(own, json={"version": 1, "name": "x"})):  # fmt: skip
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


STANDARD = {
    StandardPage.OVERVIEW: [
        "counts", "attention/names", "devices/squares", "wan_circuits", "high_priority", "ranking",
        "ranking", "events", "health", "browse",
    ],
    StandardPage.SITE: [
        "site_facts", "wan_circuits", "devices/strips", "devices/dots", "devices/squares",
    ],
    StandardPage.DEVICE: [
        "head", "key_figures", "ping_strips", "delay_graph/range", "interface_table/all",
        "interface_graphs/all", "interface_table/ignored", "graph_numbers", "facts", "hardware",
        "discovery",
    ],
}  # fmt: skip
"""What each standard page holds, block by block; a new block of a page joins its list here."""


def block(widget: Widget) -> str:
    """Name a section by its kind, with the rule or the drawing that makes it a block.

    Args:
        widget: The section.

    Returns:
        str: Such as ``devices/dots``.

    Raises:
        None
    """
    if not isinstance(widget, Section):
        return widget.kind.value
    said = widget.which.value if widget.which else "" if widget.look == "standard" else widget.look
    return f"{widget.kind.value}/{said}" if said else widget.kind.value


@pytest.mark.parametrize("page", list(StandardPage))
def test_c9_each_template_holds_every_block_of_its_own_page(page: StandardPage) -> None:
    """E.61 #19: a copy loses nothing; each template is held to the list of its own page.

    Args:
        page: The standard page.

    Returns:
        None

    Raises:
        None
    """
    site = page_fleet().sites["Mesa"] if page is StandardPage.SITE else None
    draft = template(page, site)
    assert [block(w) for w in draft.widgets] == STANDARD[page]
    for widget in draft.widgets:
        if site is not None and isinstance(widget, Section):  # each one is about this site alone
            named = {t.value for t in widget.devices} | {widget.site_id}
            assert named - {None} == {site.id}


def test_e61_19_every_kind_is_on_a_standard_page_or_made_for_custom_pages() -> None:
    """E.61 #19: a kind that no template holds is one that no standard page has.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    used = {name.partition("/")[0] for names in STANDARD.values() for name in names}
    only_custom = {"ping_graph", "site_graphs", "bands", "note", "combined", "group_delay"}
    assert {k.value for k in SectionKind} - used == only_custom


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


def test_e81_a_viewer_graphs_together_without_a_page() -> None:
    """E.81, SEC-006: a viewer reads the section of what they ticked, and nothing is stored.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    kit, fleet = setup()
    vera = signed_in(kit, "vera")
    ports = [str(i.id) for i in list(fleet.ports.values())[:2]]
    devices = [{"by": "device", "id": str(fleet.devices[n].id)}
               for n in ("oak-rtr-01", "mesa-rtr-01")]  # fmt: skip
    body = {"name": "together", "widgets": [
        {"kind": "combined", "title": "Sum", "interfaces": ports},
        {"kind": "group_delay", "title": "Delay", "devices": devices},
    ]}  # fmt: skip
    shown = vera.post(f"{PAGES}/preview", json=body)
    assert shown.status_code == 200, shown.text
    total, delay = shown.json()["widgets"]
    assert [r["ref"]["interface_id"] for r in total["interfaces"]] == ports
    assert {d["name"] for d in delay["selection"]["devices"]} == {"oak-rtr-01", "mesa-rtr-01"}
    del vera.headers["X-CSRF-Token"]
    assert vera.post(f"{PAGES}/preview", json=body).json()["code"] == "csrf_failed"
    assert (vera.get(PAGES).json()["rows"], audited(kit)) == ([], [])


@pytest.mark.parametrize(
    ("section", "field"),
    [
        ({"kind": "devices", "devices": [{"by": "tag", "id": str(uuid.uuid4())}]},
         "widgets[0].devices[0].id"),
        ({"kind": "devices", "devices": [{"by": "device", "id": str(uuid.uuid4())}]},
         "widgets[0].devices[0].id"),
        ({"kind": "bands", "interfaces": [str(uuid.uuid4())]}, "widgets[0].interfaces"),
        ({"kind": "combined", "interfaces": [str(uuid.uuid4()) for _ in range(2)]},
         "widgets[0].interfaces"),
        ({"kind": "combined", "interfaces": [str(uuid.uuid4())]}, "widgets.0"),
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

    pattern = ("pattern", "names like mesa*", 3)
    assert rows(q="mesa") == [
        ("site", "site Mesa (Americas > West)", 3),
        ("device", "device mesa-core-01", 1), ("device", "device mesa-rtr-01", 1),
        ("device", "device mesa-rtr-02", 1), pattern]  # fmt: skip
    assert rows(q="mesa", limit=2) == [("site", "site Mesa (Americas > West)", 3), pattern]
    assert rows(q="MESA")[0] == ("site", "site Mesa (Americas > West)", 3)  # a whole name
    assert rows(q="west")[0] == ("region", "region Americas > West", 4)  # without what holds it
    assert rows(q="*-rtr-0?") == [("pattern", "names like *-rtr-0?", 3)]
    assert rows(q="americas", limit=2)[:1] == [("region", "region Americas", 4)]
    assert rows(q="example")[:1] == [("operator", "organization Example Org", 1)]
    found = vera.get(f"{PAGES}/choices", params={"q": "example"}).json()["rows"][0]
    assert (found["id"], found["text"]) == (str(OPERATOR), None)
    everything = vera.get(f"{PAGES}/choices", params={"limit": 50}).json()
    assert everything["total"] == len(everything["rows"]) == 14
    assert "device old-rtr-01" not in {r["label"] for r in everything["rows"]}  # retired
    assert {("tag", "tag key", 1), ("group", "group far", 1), ("kind", "Kind not known", 5)} <= set(
        rows(limit=50)
    )
    assert fleet.devices["old-rtr-01"].name == "old-rtr-01"
    assert vera.get(f"{PAGES}/choices", params={"limit": 51}).status_code == 422


def test_c8_a_section_is_read_page_by_page() -> None:
    """E.61 #13: the next page of one section, under the version that the caller shows.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    kit, fleet = setup()
    olivia, vera = signed_in(kit, "olivia"), signed_in(kit, "vera")
    body = {"name": "Ports", "about": "device", "widgets": [
        {"kind": "head", "title": "Device"},
        {"kind": "interface_graphs", "title": "Traffic", "which": "all", "limit": 3},
    ]}  # fmt: skip
    page = olivia.post(PAGES, json=body).json()
    device = {"device": str(fleet.devices["mesa-rtr-01"].id)}
    shown = vera.get(f"{PAGES}/{page['id']}/view", params=device).json()["widgets"][1]
    assert (len(shown["interfaces"]), shown["more"], shown["offset"]) == (3, 1, 0)

    def part(number: int, **params: Any) -> Any:
        """Ask for a part of a section.

        Args:
            number: The section.
            **params: Query parameters beside the version and the device.

        Returns:
            Any: The response.

        Raises:
            None
        """
        return vera.get(f"{PAGES}/{page['id']}/sections/{number}",
                        params={"version": 1, **device, **params})  # fmt: skip

    rest = part(1, offset=3)
    assert rest.status_code == 200, rest.text
    assert [r["ref"]["name"] for r in rest.json()["interfaces"]] == ["Gi0/0/3"]
    assert (rest.json()["offset"], rest.json()["more"]) == (3, 0)
    assert part(1).json() == shown  # the first page is the one of the view
    assert part(0).status_code == 422  # a head has no next page
    assert part(7).status_code == 404
    assert part(1, offset=-1).status_code == 422
    assert vera.get(f"{PAGES}/{uuid.uuid4()}/sections/1", params={"version": 1}).status_code == 404
    olivia.patch(f"{PAGES}/{page['id']}", json={"version": 1, "widgets": body["widgets"][::-1]})
    moved = part(1, offset=3)
    assert (moved.status_code, moved.json()["code"]) == (409, "conflict")


def test_e79_a_group_of_more_than_eight_devices_has_a_next_part() -> None:
    """E.79, UI-004: the delay group has no number of rows, and its other devices can be read.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    kit, _ = setup()
    olivia, vera = signed_in(kit, "olivia"), signed_in(kit, "vera")
    body = {"name": "Delay", "widgets": [{"kind": "group_delay", "title": "All"}]}
    page = olivia.post(PAGES, json=body).json()
    shown = vera.get(f"{PAGES}/{page['id']}/view").json()["widgets"][0]["selection"]
    answer = vera.get(f"{PAGES}/{page['id']}/sections/0", params={"version": 1, "offset": 1})
    assert answer.status_code == 200, answer.text
    part = answer.json()
    assert part["offset"] == 1
    assert part["selection"]["total"] == shown["total"]
    names = [d["name"] for d in shown["devices"]]
    assert [d["name"] for d in part["selection"]["devices"]][: len(names) - 1] == names[1:]


def test_c4_the_list_names_a_page_that_this_release_cannot_read(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """E.61 #21: the page keeps its place with the reason, and without a count of sections.

    Args:
        monkeypatch: Puts such a page beside a stored one.

    Returns:
        None

    Raises:
        None
    """
    kit, _ = setup()
    olivia = signed_in(kit, "olivia")
    assert olivia.post(PAGES, json={"name": "Good"}).status_code == 201
    real = DashboardService.list

    def with_one_more(self: DashboardService) -> tuple[Dashboard | UnreadableDashboard, ...]:
        """Return the stored pages, and one that a newer release saved.

        Args:
            self: The service.

        Returns:
            tuple[Dashboard | UnreadableDashboard, ...]: Both.

        Raises:
            None
        """
        (good,) = real(self)
        later = UnreadableDashboard(new_id(DashboardId), "Overview, copy", "", 60, "alice",
                                    good.updated_at, 4, "a newer schema")  # fmt: skip
        return good, later

    monkeypatch.setattr(DashboardService, "list", with_one_more)
    rows = olivia.get(PAGES).json()["rows"]
    assert [(r["name"], r["widgets"], r["about"], r["problem"]) for r in rows] == [
        ("Good", 0, "set", None), ("Overview, copy", None, None, "a newer schema")]  # fmt: skip
    body = olivia.get(f"{PAGES}/templates/overview").json()
    assert body["name"] == "Overview, copy 2"  # its name is taken all the same
