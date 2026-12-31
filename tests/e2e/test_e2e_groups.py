"""The seed of combined graphs says what their browser tests rely on (UI-004, E.82).

The scenario ``groups`` is built as ``tests.e2e.serve`` builds it and read through the real
application, as ``test_e2e_seed.py`` does for the fleet.

Dependencies:
    tests.e2e.e2e_testkit, seed, groups.

Example:
    $ uv run pytest tests/e2e/test_e2e_groups.py
"""

from collections.abc import Iterator
from datetime import datetime, timedelta
from typing import Any

import pytest

from tests.e2e.e2e_testkit import serving
from tests.e2e.groups import GROUP_DEVICES, INTERNET, LOST, OUTAGE
from tests.e2e.seed import Install

DAY = {"range": "24h", "max_points": "300", "grid": "true"}


@pytest.fixture(scope="module")
def groups(tmp_path_factory: pytest.TempPathFactory) -> Iterator[tuple[Install, Any]]:
    """Seed the scenario once and serve it in-process to a socket operator.

    Args:
        tmp_path_factory: Temporary directories for the module.

    Returns:
        Iterator[tuple[Install, Any]]: The install and a test client.

    Raises:
        None
    """
    with serving(tmp_path_factory.mktemp("e2e"), "groups") as found:
        yield found


def by_time(series: dict[str, Any]) -> dict[datetime, float | None]:
    """Return the values of a series by the start of their step.

    Args:
        series: One series of an answer.

    Returns:
        dict[datetime, float | None]: The values.

    Raises:
        None
    """
    return {datetime.fromisoformat(p["t"]): p["value"] for p in series["points"]}


def test_ui004_each_router_has_a_line_of_its_own(groups: tuple[Install, Any]) -> None:
    """UI-004, UI-010: eight delays that differ, east below west; one line stops and is no zero.

    Args:
        groups: The install and client.

    Returns:
        None

    Raises:
        None
    """
    install, client = groups
    ids = [str(install.seeded.devices[d.name].id) for d in GROUP_DEVICES]
    params = {"device": ids, "range": "24h", "max_points": "150"}
    answer = client.get("/api/v1/devices/history/reachability", params=params).json()
    assert [d["device"] for d in answer["devices"]] == [d.name for d in GROUP_DEVICES]
    lows, highs = [], []
    for device in answer["devices"]:
        assert [p["position"] for p in device["positions"]] == ["east", "west"]
        values = [v for v in by_time(device["positions"][0]["median"]).values() if v is not None]
        lows.append(min(values))
        highs.append(max(values))
    assert all(high < low for high, low in zip(highs[:-1], lows[1:], strict=True))
    fell = by_time(answer["devices"][6]["positions"][0]["median"])
    assert GROUP_DEVICES[6].name == "west-rtr-03"
    assert fell[max(fell)] is None


def test_ui004_one_circuit_was_down_and_the_others_took_its_traffic(
    groups: tuple[Install, Any],
) -> None:
    """UI-004, SNMP-006, invariant 1: 50 minutes without a sample, and the sum hardly moves.

    Args:
        groups: The install and client.

    Returns:
        None

    Raises:
        None
    """
    install, client = groups
    ports = {name: str(install.seeded.interfaces[f"{name}/Gi0/0/0"].id) for name in INTERNET}
    east = str(install.seeded.collectors["east"].id)
    params = {"interface": list(ports.values()), "collector": east, **DAY}
    url = "/api/v1/interfaces/history/traffic"
    graphs = client.get(url, params=params).json()["graphs"]
    inbound = {n: by_time(g["series"][0]) for n, g in zip(ports, graphs, strict=True)}
    down = install.anchor - (OUTAGE[-1] - 5) * timedelta(minutes=1)
    up = install.anchor - (OUTAGE.start + 5) * timedelta(minutes=1)
    during = [t for t in inbound[LOST] if down <= t <= up]
    assert len(during) >= 7
    assert all(inbound[LOST][t] is None for t in during)
    others = [n for n in INTERNET if n != LOST]
    assert all(inbound[n][t] for n in others for t in during)
    before = [t for t in inbound[LOST] if timedelta(0) < down - t <= timedelta(minutes=30)][:-2]
    then = [sum(v[t] or 0 for v in inbound.values()) for t in during]
    usual = [sum(v[t] or 0 for v in inbound.values()) for t in before]
    assert sum(then) / len(then) == pytest.approx(sum(usual) / len(usual), rel=0.15)


def test_e28_the_timeline_says_when_the_circuit_was_down(groups: tuple[Install, Any]) -> None:
    """12.5, E.28: the reason of the missing stretch, "was down", with both ends.

    Args:
        groups: The install and client.

    Returns:
        None

    Raises:
        None
    """
    install, client = groups
    port = install.seeded.interfaces[f"{LOST}/Gi0/0/0"].id
    url = f"/api/v1/interfaces/{port}/history/status"
    params = {"range": "24h", "collector": str(install.seeded.collectors["east"].id)}
    found = client.get(url, params=params).json()["segments"]
    recent = install.anchor - timedelta(hours=3)
    (down,) = [s for s in found
               if s["oper"] == "down" and datetime.fromisoformat(s["start"]) > recent]  # fmt: skip
    lasted = datetime.fromisoformat(down["end"]) - datetime.fromisoformat(down["start"])
    assert abs(lasted - timedelta(minutes=len(OUTAGE))) <= timedelta(minutes=1)
    assert found[-1]["oper"] == "up"
