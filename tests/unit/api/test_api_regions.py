"""Regions in the API: the region list and record, and ``region`` on every list (META-014).

The writes are in ``test_api_region_edits``.

Covers CFG-012 (a filter includes inner regions), META-015 (answers tell two
sites of one name apart), API-005 (keyset paging of regions and sites), and
API-012 (the ranking export in a region). Who may read is in
``test_api_authz``.

Dependencies:
    tests.unit.api.api_testkit, tests.unit.query.region_testkit.

Example:
    $ uv run pytest tests/unit/api/test_api_regions.py
"""

import csv
import io
import uuid
from typing import Any
from uuid import UUID

import pytest
from fastapi.testclient import TestClient

from tests.contract import contract_samples as samples
from tests.unit.api.api_testkit import ApiKit
from tests.unit.query.region_testkit import regional_fleet
from vakr.domain.ownership import ManagedBy
from vakr.domain.users import Role

REGIONS, SITES = "/api/v1/regions", "/api/v1/sites"


@pytest.fixture
def served() -> tuple[ApiKit, TestClient, dict[str, UUID]]:
    """Serve the regional fleet to an operator.

    Args:
        None

    Returns:
        tuple: The kit, the operator's client, and the fleet's IDs by label.

    Raises:
        None
    """
    fleet, ids = regional_fleet()
    kit = ApiKit.create(fleet=fleet)
    return kit, kit.socket_client(Role.OPERATOR), ids


def walk(client: TestClient, path: str, **params: str) -> list[dict[str, Any]]:
    """Read a whole list, two items a page, and check its total.

    Args:
        client: The client.
        path: The list.
        **params: Its filters.

    Returns:
        list[dict[str, Any]]: Every item, in order.

    Raises:
        None
    """
    items: list[dict[str, Any]] = []
    cursor: dict[str, str] = {}
    while True:
        answer = client.get(path, params={"limit": "2", **params, **cursor})
        assert answer.status_code == 200, answer.text
        body = answer.json()
        items += body["items"]
        if body["page"]["next_cursor"] is None:
            assert body["page"]["total"] == len(items)
            return items
        cursor = {"cursor": body["page"]["next_cursor"]}


def test_meta014_the_region_list_pages_by_name_with_paths_and_counts(
    served: tuple[ApiKit, TestClient, dict[str, UUID]],
) -> None:
    """META-014, API-005: name order, retired ones included; only what is in use counts.

    Args:
        served: The served fleet.

    Returns:
        None

    Raises:
        None
    """
    _, client, ids = served
    found = walk(client, REGIONS)
    assert [(r["path"], r["sites"], r["regions"], r["retired"]) for r in found] == [
        ("Americas", 0, 1, False),
        ("Americas > Central", 1, 1, False),
        ("EMEA > Central", 1, 0, False),
        ("EMEA", 1, 1, False),
        ("EMEA > Old", 0, 0, True),
        ("Americas > Central > Texas", 1, 0, False),
    ]
    assert len({r["id"] for r in found}) == 6
    texas = found[-1]
    assert texas["parent"] == {"id": str(ids["Central US"]), "name": "Central",
                               "path": "Americas > Central"}  # fmt: skip
    assert client.get(REGIONS, params={"cursor": "forged"}).status_code == 422


def test_meta014_a_region_record_has_its_owner_and_version(
    served: tuple[ApiKit, TestClient, dict[str, UUID]],
) -> None:
    """META-014, META-008: one shape in the list and the record; who manages it; 404 for none.

    Args:
        served: The served fleet.

    Returns:
        None

    Raises:
        None
    """
    kit, client, ids = served
    assert client.get(f"{REGIONS}/{ids['Americas']}").json() == {
        "id": str(ids["Americas"]), "name": "Americas", "code": "AM", "path": "Americas",
        "parent": None, "description": "Both continents", "retired": False, "sites": 0,
        "regions": 1, "managed_by": "api", "managed_by_source": "api", "editable": True,
        "closed_fields": [], "hid": None, "version": 1, "changes": [], "warnings": [],
    }  # fmt: skip
    for listed in walk(client, REGIONS):
        record = client.get(f"{REGIONS}/{listed['id']}").json()
        assert record == listed | {"changes": [], "warnings": []}
    filed = kit.fleet.add("regions", samples.region("Asia", managed_by=ManagedBy.file("x.toml")))
    asia = client.get(f"{REGIONS}/{filed.id}").json()
    assert (asia["managed_by"], asia["managed_by_source"], asia["editable"]) == (
        "file", "x.toml", False)  # fmt: skip
    missing = client.get(f"{REGIONS}/{uuid.uuid4()}")
    assert (missing.status_code, missing.json()["code"]) == (404, "not_found")


def test_meta015_site_answers_name_the_region_by_id_name_and_path(
    served: tuple[ApiKit, TestClient, dict[str, UUID]],
) -> None:
    """META-014, META-015: the list and the record agree; a blank code and no region are null.

    Args:
        served: The served fleet.

    Returns:
        None

    Raises:
        None
    """
    kit, client, ids = served
    kit.fleet.add("sites", samples.site("Loose", code=None))
    listed = {s["id"]: s for s in walk(client, SITES)}
    labs = [listed[str(ids[label])] for label in ("Lab US", "Lab EU")]
    assert [(s["name"], s["code"], s["region"]["path"]) for s in labs] == [
        ("Lab", None, "Americas > Central"), ("Lab", "LAB2", "EMEA > Central")]  # fmt: skip
    assert labs[0]["region"] == {"id": str(ids["Central US"]), "name": "Central",
                                 "path": "Americas > Central"}  # fmt: skip
    assert next(s for s in listed.values() if s["name"] == "Loose")["region"] is None
    record = client.get(f"{SITES}/{ids['Lab US']}").json()
    assert (record["region"], record["code"]) == (labs[0]["region"], None)


@pytest.mark.parametrize(
    ("region", "site", "expected"),
    [
        ("Americas", None, {"sites": ["Dallas", "Lab"], "devices": ["core1", "lab-us"],
                            "wan": ["core1", "lab-us"]}),
        ("EMEA", None, {"sites": ["Closed", "Lab", "Paris"], "devices": ["lab-eu"],
                        "wan": ["lab-eu"]}),
        ("Old", None, {"sites": ["Closed"], "devices": [], "wan": []}),
        ("Americas", "Lab US", {"sites": None, "devices": ["lab-us"], "wan": ["lab-us"]}),
        ("Americas", "Lab EU", {"sites": None, "devices": [], "wan": []}),
        (None, None, {"sites": [], "devices": [], "wan": []}),
    ],
)  # fmt: skip
def test_cfg012_every_list_and_export_takes_a_region(
    served: tuple[ApiKit, TestClient, dict[str, UUID]],
    region: str | None, site: str | None, expected: dict[str, list[str] | None],
) -> None:  # fmt: skip
    """CFG-012, META-014, DASH-001: inner regions count; with ``site`` both must match.

    Args:
        served: The served fleet.
        region: The region; ``None`` asks for one that does not exist.
        site: The site to ask for as well, if any.
        expected: What each list holds; ``None`` where the list takes no site.

    Returns:
        None

    Raises:
        None
    """
    _, client, ids = served
    where = {"region": str(ids[region] if region else uuid.uuid4())}
    if expected["sites"] is not None:
        assert [s["name"] for s in walk(client, SITES, **where)] == expected["sites"]
    where |= {"site": str(ids[site])} if site else {}
    devices = client.get("/api/v1/devices", params={**where, "sort": "name"}).json()
    assert [r["name"] for r in devices["rows"]] == expected["devices"]
    wan = expected["wan"]
    for path, more in (("/api/v1/interfaces", {"sort": "name", "wan": "true"}),
                       ("/api/v1/wan-circuits", {})):  # fmt: skip
        rows = client.get(path, params={**where, **more}).json()["rows"]
        assert [r["ref"]["device"] for r in rows] == wan, path
    for kind in ("utilization", "errors"):
        ranked = client.get(f"/api/v1/rankings/{kind}", params={**where, "wan": "true"}).json()
        named = [r["interface"] for r in (*ranked["rows"], *ranked["excluded"])]
        assert sorted(r["device"] for r in named) == wan
        text = client.get(f"/api/v1/exports/rankings/{kind}", params=where).text
        lines = list(csv.DictReader(io.StringIO(text)))
        refs = [r["interface"] for r in ranked["rows"]]
        assert [(r["device"], r["region"]) for r in lines] == [
            (r["device"], r["region"]) for r in refs
        ]
