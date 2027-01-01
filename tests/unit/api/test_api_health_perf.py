"""The Health page's performance answer over the API (OBS-001, OBS-004, E.45 #41 to #45).

``GET /api/v1/health/performance`` (operator) answers five graphs from the
health reports, bounded points with a gap where reports stopped, the
slowest devices (polled ones only), and the API's slowest requests. The
role is in ``test_api_authz``.

Dependencies:
    pytest; tests.unit.api.api_testkit; tests.contract.contract_samples.

Example:
    $ uv run pytest tests/unit/api/test_api_health_perf.py
"""

import dataclasses
from datetime import datetime, timedelta

from tests.contract import contract_samples as s
from tests.unit.api.api_testkit import ApiKit
from tests.unit.query.choice_testkit import choices
from vakr.domain.collector_choice import CollectorMode
from vakr.domain.enums import AdminState, PollExecution
from vakr.domain.users import Role
from vakr.query.health_graphs import MAX_POINTS


def test_obs001_graphs_bounded_with_gaps_and_the_slowest_devices() -> None:
    """OBS-001, OBS-004, E.45 #41, #42: graphs from reports; a silence is a gap; polled devices.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    kit = ApiKit.create()
    fleet, now = kit.fleet, kit.fleet.clock.now_utc()
    east = fleet.collectors["east"]
    reports = [dataclasses.replace(s.health(east.id, now - timedelta(minutes=m)),
                                   host_cpu_pct=10.0 + m, process_cpu_pct=1.5)
               for m in (50, 49, 48, 10, 9)]  # fmt: skip
    slow = fleet.device("core-1.example.net")
    off = fleet.device("edge-9.example.net", own_admin_state=AdminState.DISABLED)
    polls = [s.poll(d.id, east.id, now - timedelta(minutes=1), execution=PollExecution.COMPLETE,
                    started_at=now - timedelta(minutes=1),
                    completed_at=now - timedelta(minutes=1) + timedelta(seconds=secs))
             for d, secs in ((slow, 4.0), (off, 9.0))]  # fmt: skip
    answers = [s.icmp(d.id, east.id, now - timedelta(minutes=1)) for d in (slow, off)]
    fleet.write(*reports, *polls, *answers)
    kit.add_user("olga", Role.OPERATOR)
    client = kit.client()
    assert kit.login(client, "olga").status_code == 200
    body = client.get("/api/v1/health/performance", params={"range": "1h"}).json()
    assert [g["kind"] for g in body["graphs"]] == ["cpu", "memory", "lag", "polls", "spool"]
    cpu = {x["metric"]: x for x in body["graphs"][0]["series"]}
    host = [p["value"] for p in cpu["host_cpu_pct"]["points"]]
    assert host == [60.0, 59.0, 58.0, None, 20.0, 19.0]  # the silence is a gap, never zero
    assert [p["value"] for p in cpu["process_cpu_pct"]["points"]].count(0) == 0
    # The last report is 9 minutes old, and the key says so (E.58 #19).
    newest = datetime.fromisoformat(cpu["host_cpu_pct"]["newest_at"])
    assert (now - newest, cpu["host_cpu_pct"]["interval_seconds"]) == (timedelta(minutes=9), 60)
    assert [d["name"] for d in body["devices"]] == ["core-1.example.net"]  # Disabled: left out
    assert body["devices"][0]["seconds"] == 4.0
    week = client.get("/api/v1/health/performance", params={"range": "7d"}).json()
    assert all(len(x["points"]) <= MAX_POINTS for g in week["graphs"] for x in g["series"])
    assert client.get("/api/v1/health/performance", params={"range": "30d"}).status_code == 422


def test_mpos009_a_collector_that_is_off_is_not_among_the_slowest_devices() -> None:
    """MPOS-009, E.45 #42: East can't reach the device, so its last polls were slow; now it is Off.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    kit = ApiKit.create(positions=("east", "west"))
    fleet, now = kit.fleet, kit.fleet.clock.now_utc()
    chosen = now - timedelta(days=5)
    picked = choices(fleet, chosen, east=CollectorMode.OFF)
    edge = fleet.device("edge-1.example.net", collector_choices=picked)
    for position, ended, seconds in (("east", chosen, 9.0), ("west", now, 1.0)):
        collector, start = fleet.collectors[position].id, ended - timedelta(seconds=seconds)
        fleet.write(s.poll(edge.id, collector, start, execution=PollExecution.COMPLETE,
                           started_at=start, completed_at=ended),
                    s.icmp(edge.id, collector, start))  # fmt: skip
    client = kit.socket_client(Role.OPERATOR)
    rows = client.get("/api/v1/health/performance", params={"range": "1h"}).json()["devices"]
    assert [(d["name"], d["position"], d["seconds"]) for d in rows] == [
        ("edge-1.example.net", "west", 1.0)]  # fmt: skip
