"""DASH-001: the traffic graphs of several interfaces in one request (E.52, API-006, SEC-019).

The High-priority page draws a compact recent graph in each row. It asks for the
graphs of the rows on screen together, at most ``GRAPHS_PER_REQUEST`` at once. Each
graph is the answer the one-interface route gives; an interface that does not
exist is named, not dropped silently; missing data stays a gap, never zero; and
telemetry trouble is a graph that is not available, never an error.

Dependencies:
    tests.unit.api.api_testkit, tests.unit.query.history_testkit.

Example:
    $ uv run pytest tests/unit/api/test_api_graph_batch.py
"""

import uuid
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest

from tests.unit.api.api_testkit import ApiKit
from tests.unit.query.history_testkit import ETHERNET, history, minutes, physical_fleet
from vakr.domain.errors import ValidationError
from vakr.domain.ids import CollectorId, InterfaceId, new_id
from vakr.domain.users import Role
from vakr.inventory.service import InventoryService
from vakr.policy.rules_parse import parse_policy
from vakr.ports.clock import SystemClock
from vakr.query import GraphKind, GraphRequest
from vakr.query.history_limits import BATCH_POINTS, GRAPHS_PER_REQUEST, RangePreset
from vakr.query.history_requests import TimeRange, batch_request

URL = "/api/v1/interfaces/history/traffic"


def asking(*ids: object, **params: str) -> dict[str, list[str] | str]:
    """Build the query of a request for several graphs.

    Args:
        *ids: Interface UUIDs, in order.
        **params: Other parameters, such as ``range``.

    Returns:
        dict[str, list[str] | str]: The parameters; ``interface`` is repeated.

    Raises:
        None
    """
    return {"interface": [str(i) for i in ids], **params}


def test_dash001_graphs_of_several_interfaces_in_one_answer() -> None:
    """DASH-001, E.52: one answer holds each graph in the order asked, the unknown named.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    kit = ApiKit.create()
    device = kit.fleet.device("core1")
    busy = kit.fleet.interface(device, "Gi0/0/1", if_type=ETHERNET, if_high_speed=1000)
    quiet = kit.fleet.interface(device, "Gi0/0/2", if_type=ETHERNET, if_high_speed=1000)
    minutes(kit.fleet, busy, range(30), skip=frozenset({10, 11, 12}), in_bps=1000.0)
    client = kit.socket_client(Role.VIEWER)
    unknown = uuid.uuid4()
    params = {"range": "1h", "max_points": "120"}
    answer = client.get(URL, params=asking(quiet.id, busy.id, unknown, quiet.id, **params))
    assert answer.status_code == 200
    body = answer.json()
    assert [g["subject_id"] for g in body["graphs"]] == [str(quiet.id), str(busy.id)]
    assert body["missing"] == [str(unknown)]
    single = client.get(f"/api/v1/interfaces/{busy.id}/history/traffic", params=params).json()
    assert all(s.pop("p95")["measured"] == 2 for s in single["series"])
    assert all(s.pop("p95") is None for s in body["graphs"][1]["series"])  # E.72
    assert body["graphs"][1] == single
    values = [p["value"] for s in body["graphs"][1]["series"] for p in s["points"]]
    assert None in values  # the outage is a gap
    assert 0 not in values  # never zero
    assert all(p["value"] is None for s in body["graphs"][0]["series"] for p in s["points"])


def test_e52_a_rule_s_high_priority_reaches_the_page_with_its_graph() -> None:
    """META-012, DASH-001, E.52: a policy rule's High priority, planned, then listed and drawn.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    kit = ApiKit.create()
    device = kit.fleet.device("core1")
    uplink = kit.fleet.interface(device, "Te1/0/1", if_type=ETHERNET, if_high_speed=10000)
    minutes(kit.fleet, uplink, range(30), in_bps=1000.0)
    rule = {"name": "uplinks", "match": {"ifname": ["Te*"]}, "annotations": {"high_priority": True}}
    policy = parse_policy({"interface_policy": {"rules": [rule]}}, "test")
    service = InventoryService(kit.fleet.uow, new_id(CollectorId), policy, SystemClock(),
                               rule_tiers=True)  # fmt: skip
    service.poll_plan(device.id)
    client = kit.socket_client(Role.VIEWER)
    rows = client.get("/api/v1/high-priority").json()["rows"]
    assert [r["ref"]["interface_id"] for r in rows] == [str(uplink.id)]
    body = client.get(URL, params=asking(uplink.id, range="1h")).json()
    assert (body["missing"], [g["subject_id"] for g in body["graphs"]]) == ([], [str(uplink.id)])
    assert any(p["value"] for s in body["graphs"][0]["series"] for p in s["points"])


@pytest.mark.parametrize(
    ("kind", "fields", "metrics"),
    [
        ("packets", {"in_pps": 40.0, "out_pps": 20.0}, ["in_pps", "out_pps"]),
        ("errors", {"in_error_rate": 0.1, "out_error_rate": 0.0, "in_discard_rate": 0.2,
                    "out_discard_rate": 0.0},
         ["in_errors", "out_errors", "in_discards", "out_discards"]),
    ],
)  # fmt: skip
def test_e60_packets_and_errors_of_several_interfaces_share_the_grid_of_traffic(
    kind: str, fields: dict[str, Any], metrics: list[str]
) -> None:
    """DASH-001, E.60 #11: a sum adds step by step, so each kind has the steps of the traffic.

    Args:
        kind: The graph.
        fields: What each sample holds.
        metrics: The series of the graph.

    Returns:
        None

    Raises:
        None
    """
    kit = ApiKit.create()
    device = kit.fleet.device("core1")
    ports = [kit.fleet.interface(device, f"Gi0/0/{n}", if_type=ETHERNET) for n in (1, 2)]
    minutes(kit.fleet, ports[0], range(60), **fields)
    minutes(kit.fleet, ports[1], range(60), skip=frozenset(range(20, 40)), **fields)
    client, unknown = kit.socket_client(Role.VIEWER), uuid.uuid4()
    asked = asking(ports[1].id, ports[0].id, unknown, range="1h", grid="true")
    url = URL.replace("traffic", kind)
    body = client.get(url, params=asked).json()
    assert body["grid"] == client.get(URL, params=asked).json()["grid"]
    assert (body["missing"], [g["kind"] for g in body["graphs"]]) == ([str(unknown)], [kind] * 2)
    gone, whole = body["graphs"]
    assert (gone["subject_id"], whole["subject_id"]) == (str(ports[1].id), str(ports[0].id))
    assert [s["metric"] for s in whole["series"]] == metrics
    for lost, kept in zip(gone["series"], whole["series"], strict=True):
        values = {p["t"]: p["value"] for p in lost["points"]}
        assert None not in [p["value"] for p in kept["points"]]
        assert list(values.values()).count(None) >= 8  # 20 minutes in steps of 2, never zero
        assert values.keys() <= {p["t"] for p in kept["points"]}
    many = [uuid.uuid4() for _ in range(GRAPHS_PER_REQUEST + 1)]
    assert client.get(url, params=asking(*many)).status_code == 422
    assert client.get(url, params=asking(many[0], range="30d", grid="true")).status_code == 422


def test_dash001_graph_batch_is_bounded_and_needs_a_role() -> None:
    """DASH-001, E.52, SEC-019: 1 to 12 interfaces, the graph bounds, and a signed-in caller.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    kit = ApiKit.create()
    client = kit.socket_client(Role.VIEWER)
    many = [uuid.uuid4() for _ in range(GRAPHS_PER_REQUEST + 1)]
    assert client.get(URL, params=asking(*many[:GRAPHS_PER_REQUEST])).status_code == 200
    for params, field in ((asking(*many), "interface"), (asking(), "interface"),
                          (asking(many[0], max_points="1201"), "max_points"),
                          (asking(many[0], range="2y"), "range"),
                          (asking(many[0], range="30d"), "range"),
                          (asking("not-a-uuid"), "interface.0")):  # fmt: skip
        refused = client.get(URL, params=params)
        assert refused.status_code == 422, params
        assert [f["field"] for f in refused.json()["fields"]] == [field], refused.json()
    assert kit.client().get(URL, params=asking(many[0])).status_code == 401


def test_dash001_graph_batch_without_telemetry_is_not_available() -> None:
    """DASH-001, UI-014, invariant 2: telemetry trouble is a graph not available, not an error.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    kit = ApiKit.create(telemetry=False)
    iface = kit.fleet.interface(kit.fleet.device("core1"), "Gi0/0/1", if_type=ETHERNET)
    body = kit.socket_client(Role.VIEWER).get(URL, params=asking(iface.id)).json()
    assert [(g["available"], g["series"]) for g in body["graphs"]] == [(False, [])]
    assert body["graphs"][0]["reason"].startswith("telemetry unavailable")


def test_e52_a_batch_reads_a_card_s_points_over_at_most_7_days() -> None:
    """E.52, SEC-019: several graphs cost what a page of cards costs, not 12 full graphs.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    now = datetime(2026, 10, 20, 12, 0, tzinfo=UTC)
    assert batch_request(GraphRequest(), 12, now).max_points == BATCH_POINTS
    assert batch_request(GraphRequest(max_points=60), 1, now).max_points == 60
    week = GraphRequest(TimeRange(start=now - timedelta(days=7), end=now))
    assert batch_request(week, 1, now).range == week.range
    with pytest.raises(ValidationError, match="7 days"):
        batch_request(replace(week, range=TimeRange(RangePreset.D30)), 1, now)


def test_dash001_the_service_refuses_no_interface_and_too_many() -> None:
    """DASH-001, E.52: the query service keeps the bound too, whoever calls it.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    fleet, _, iface = physical_fleet()
    service = history(fleet)
    found = service.sets.graphs([iface.id] * 3, GraphKind.TRAFFIC, GraphRequest())
    assert [g.subject_id for g in found.graphs] == [iface.id]
    more = [new_id(InterfaceId) for _ in range(GRAPHS_PER_REQUEST)]
    for ids in ([], [iface.id, *more]):
        with pytest.raises(ValidationError):
            service.sets.graphs(ids, GraphKind.TRAFFIC, GraphRequest())
