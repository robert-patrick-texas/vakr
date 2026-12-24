"""``GET /api/v1/latency``, the graphs on one grid, volume, and the sites at a glance (E.60).

The rules are tested in the query suites. These tests hold the routes: what they
take, what they refuse, and that every answer fits its schema.

Dependencies:
    pytest; fastapi.testclient; tests.unit.api.api_testkit.

Example:
    $ uv run pytest tests/unit/api/test_api_latency.py
"""

import json
import uuid
from datetime import timedelta
from pathlib import Path
from typing import Any

from pydantic import TypeAdapter

from tests.unit.api.api_testkit import ApiKit
from tests.unit.query.history_testkit import ETHERNET, minutes
from tests.unit.query.query_testkit import NOW
from vakr.api.schemas_sets import DelayPage
from vakr.domain.users import Role
from vakr.query.history_views import GraphBatchView
from vakr.query.latency_views import LatencyBatchView
from vakr.query.site_views import SiteBoardView
from vakr.query.volume_views import VolumeBatchView

LATENCY = "/api/v1/latency"
PINGS = "/api/v1/devices/history/reachability"
TRAFFIC, VOLUME = "/api/v1/interfaces/history/traffic", "/api/v1/interfaces/history/volume"


def fits(shape: Any, answer: Any) -> Any:
    """Check an answer against its documented shape, field by field.

    Args:
        shape: The response model.
        answer: The response.

    Returns:
        Any: The JSON.

    Raises:
        ValidationError: If a field is missing or has another type.
    """
    assert answer.status_code == 200, answer.text
    TypeAdapter(shape).validate_python(answer.json())
    return answer.json()


def test_api005_latency_takes_the_filters_of_the_device_list() -> None:
    """API-005, API-T04, E.60 #7, #8: scope, IDs, pages, and refusals; each position apart.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    kit = ApiKit.create()
    kit.fleet.health()
    site = kit.fleet.site("Dallas", "DAL1")
    made = [kit.fleet.device(f"d{n}", site_id=site.id if n < 2 else None) for n in range(3)]
    for device in made:
        kit.fleet.poll(device)
    client = kit.socket_client(Role.VIEWER)
    page = fits(DelayPage, client.get(LATENCY, params={"limit": 2, "sort": "name"}))
    assert ([r["name"] for r in page["rows"]], page["page"]["total"]) == (["d0", "d1"], 3)
    rest = client.get(LATENCY, params={"limit": 2, "sort": "name",
                                       "cursor": page["page"]["next_cursor"]}).json()  # fmt: skip
    assert ([r["name"] for r in rest["rows"]], rest["page"]["next_cursor"]) == (["d2"], None)
    row = page["rows"][0]
    assert (row["site"], row["site_id"]) == ("Dallas", str(site.id))
    assert [(p["position"], p["delay_ms"], p["usual_delay_ms"]) for p in row["positions"]] == [
        ("east", 1.0, None)]  # fmt: skip
    assert client.get(LATENCY, params={"site": str(site.id)}).json()["counts"]["devices"] == 2
    stranger = str(uuid.uuid4())
    named = client.get(LATENCY, params={"device": [str(made[2].id), stranger]}).json()
    assert ([r["name"] for r in named["rows"]], named["missing"]) == (["d2"], [stranger])
    assert client.get(LATENCY, params={"stands_out": "true"}).json()["rows"] == []
    assert client.get(LATENCY, params={"per_site": "one"}).json()["total"] == 2
    many = [str(uuid.uuid4()) for _ in range(101)]
    for bad in ({"device": many}, {"sort": "loss"}, {"per_site": "three"}, {"limit": 501},
                {"sites": "x"}):  # fmt: skip
        assert client.get(LATENCY, params=bad).status_code == 422, bad


def test_api008_the_latency_parameters_say_what_they_keep() -> None:
    """API-008, E.60 #7, #8: shaky devices stand out too, and which device stands for a site.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    document = json.loads((Path(__file__).parents[3] / "docs/api/openapi.json").read_text("utf-8"))
    said = {p["name"]: p.get("description", "")
            for p in document["paths"][LATENCY]["get"]["parameters"]}  # fmt: skip
    assert "high jitter" in said["stands_out"]
    assert "the first in our order that has a delay now" in said["per_site"]


def test_api006_pings_traffic_and_volume_in_one_answer_each() -> None:
    """API-006, DASH-001, E.60 #10 to #13: one grid for both graphs; bounds; unknown ones named.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    kit = ApiKit.create()
    device = kit.fleet.device("core1")
    iface = kit.fleet.interface(device, "Gi0/0/1", if_type=ETHERNET, if_high_speed=1000)
    kit.fleet.poll(device)
    minutes(kit.fleet, iface, range(1, 30))
    client, stranger = kit.socket_client(Role.VIEWER), str(uuid.uuid4())
    window = {"start": (NOW - timedelta(hours=1)).isoformat(), "end": NOW.isoformat()}
    pings = fits(LatencyBatchView, client.get(PINGS, params={
        **window, "device": [str(device.id), stranger]}))  # fmt: skip
    assert pings["missing"] == [stranger]
    asked = {**window, "interface": str(iface.id)}
    traffic = fits(GraphBatchView, client.get(TRAFFIC, params={**asked, "grid": "true"}))
    assert traffic["grid"] == pings["grid"]
    assert pings["grid"] == {"start": "2026-10-20T11:00:00Z", "end": "2026-10-20T12:00:00Z",
                             "step_seconds": 120, "preset": None}  # fmt: skip
    assert fits(GraphBatchView, client.get(TRAFFIC, params=asked))["grid"] is None
    volume = fits(VolumeBatchView, client.get(VOLUME, params=asked))
    assert volume["interfaces"][0]["positions"][0]["inbound"]["measured_minutes"] == 29.0
    many = [str(uuid.uuid4()) for _ in range(25)]
    for url, bad in ((PINGS, {"device": many}), (PINGS, {}), (VOLUME, {"interface": many[:13]}),
                     (PINGS, {"device": many[0], "range": "30d"}),
                     (VOLUME, {"interface": many[0], "range": "400d"})):  # fmt: skip
        assert client.get(url, params=bad).status_code == 422, (url, bad)


def test_ui008_the_sites_at_a_glance_fit_their_schema() -> None:
    """UI-008, E.60 #15: every role reads them, a kiosk too.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    kit = ApiKit.create()
    site = kit.fleet.site("Dallas", "DAL1")
    kit.fleet.device("d1", site_id=site.id)
    headers = {"Authorization": f"Bearer {kit.kiosk_token()}"}
    found = fits(SiteBoardView, kit.client().get("/api/v1/site-summaries", headers=headers))
    assert [(x["name"], x["devices"], x["trouble_total"]) for x in found["sites"]] == [
        ("Dallas", 1, 1)]  # fmt: skip
