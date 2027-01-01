"""The pages of the node East for routers with a choice (MPOS-008, MPOS-009, MPOS-T10, E.86, E.87).

The scenario ``choice`` is built as ``tests.e2e.serve`` builds it and read through the real API
and the SQLite stores.

Dependencies:
    tests.e2e.e2e_testkit, seed, groups, choice.

Example:
    $ uv run pytest tests/e2e/test_e2e_choice.py
"""

import csv
import io
from collections.abc import Iterator
from datetime import datetime, timedelta
from typing import Any

import pytest

from tests.e2e.choice import ALONE, CHOSEN_DEVICES, MOVED, MOVED_MIN
from tests.e2e.e2e_testkit import serving
from tests.e2e.groups import INTERNET
from tests.e2e.seed import Install


@pytest.fixture(scope="module")
def choice(tmp_path_factory: pytest.TempPathFactory) -> Iterator[tuple[Install, Any]]:
    """Seed the scenario once and serve it in-process to a socket operator.

    Args:
        tmp_path_factory: Temporary directories for the module.

    Returns:
        Iterator[tuple[Install, Any]]: The install and a test client.

    Raises:
        None
    """
    with serving(tmp_path_factory.mktemp("e2e"), "choice") as found:
        yield found


def _port(install: Install, router: str) -> str:
    """Return the internet port of a router.

    Args:
        install: The seeded install.
        router: Its name.

    Returns:
        str: The interface's UUID.

    Raises:
        None
    """
    return str(install.seeded.interfaces[f"{router}/Gi0/0/0"].id)


def test_mpos009_lists_and_rankings_name_the_collector_of_a_row(
    choice: tuple[Install, Any],
) -> None:
    """E.87 #2, #3: the two routers of West have current values, and say where these come from.

    Args:
        choice: The install and client.

    Returns:
        None

    Raises:
        None
    """
    install, client = choice
    for path in ("/api/v1/interfaces?limit=500", "/api/v1/wan-circuits?limit=500"):
        found = client.get(path).json()
        rows = {r["ref"]["device"]: r for r in found["rows"] if r["ref"]["device"] in INTERNET}
        assert {d: r["position"] for d, r in rows.items()} == {
            "east-rtr-01": None, MOVED: "west", "west-rtr-01": None, ALONE: "west"}  # fmt: skip
        assert all(r["current"]["in_rate"]["value"] for r in rows.values())
        assert found["position"] == "east"
    use = client.get("/api/v1/rankings/utilization?limit=50").json()
    ranked = {r["interface"]["device"]: r["position"] for r in use["rows"]}
    assert {d: ranked[d] for d in INTERNET} == {
        "east-rtr-01": None, MOVED: "west", "west-rtr-01": None, ALONE: "west"}  # fmt: skip
    export = client.get("/api/v1/exports/rankings/utilization?limit=50&format=csv").text
    lines = {r["device"]: (r["position"], r["collector_id"])
             for r in csv.DictReader(io.StringIO(export))}  # fmt: skip
    ids = {name: str(c.id) for name, c in install.seeded.collectors.items()}
    assert lines[ALONE] == ("west", ids["west"])
    assert lines["east-rtr-01"] == ("east", ids["east"])


def test_mpos_t10_graphs_over_the_change_have_both_lines(choice: tuple[Install, Any]) -> None:
    """MPOS-T10, E.87 #4: the router that West had twice has each part of both, the others one line.

    Args:
        choice: The install and client.

    Returns:
        None

    Raises:
        None
    """
    install, client = choice
    params = {"interface": [_port(install, r) for r in INTERNET], "range": "1h",
              "max_points": "300", "grid": "true"}  # fmt: skip
    answer = client.get("/api/v1/interfaces/history/traffic", params=params).json()
    lines = {g["subject"].split()[0]: [s["position"] for s in g["series"]
                                       if s["metric"] == "in_bps"]
             for g in answer["graphs"]}  # fmt: skip
    assert lines == {"east-rtr-01": ["east"], MOVED: ["west", "east", "west", "east"],
                     "west-rtr-01": ["east"], ALONE: ["west"]}  # fmt: skip
    after, before, *_ = [s for s in answer["graphs"][1]["series"] if s["metric"] == "in_bps"]
    change = install.anchor - timedelta(minutes=MOVED_MIN)
    first = datetime.fromisoformat(after["points"][0]["t"])
    last = datetime.fromisoformat(before["points"][-1]["t"])
    assert last < change <= first
    device = client.get(f"/api/v1/interfaces/{_port(install, ALONE)}").json()
    assert device["position"] == "west"


def test_icmp009_a_collector_that_is_off_has_no_ping_graph(choice: tuple[Install, Any]) -> None:
    """ICMP-009, E.87 #7: East was Off for the whole window, which is no outage of the router.

    Args:
        choice: The install and client.

    Returns:
        None

    Raises:
        None
    """
    install, client = choice
    for router, positions in ((ALONE, ["west"]), (MOVED, ["east", "west"])):
        device = install.seeded.devices[router].id
        path = f"/api/v1/devices/{device}/history/reachability?range=1h"
        assert [p["position"] for p in client.get(path).json()["positions"]] == positions


def test_mpos009_the_api_tells_who_polls_each_router(choice: tuple[Install, Any]) -> None:
    """MPOS-009, E.86 #3, #4: the state, whose figures they are, and each collector's line.

    Args:
        choice: The install and client.

    Returns:
        None

    Raises:
        None
    """
    install, client = choice
    told = {}
    for spec in CHOSEN_DEVICES:
        answer = client.get(f"/api/v1/devices/{install.seeded.devices[spec.name].id}").json()
        row = answer["row"]
        lines = [(p["position"], p["mode"], p["status"]["label"]) for p in row["positions"]]
        polled = dict(answer["facts"]).get("Polled by", {"text": None})["text"]
        told[spec.name] = (row["status"]["label"], row["collector"]["text"], polled, lines)
    assert told == {
        "remote-rtr": ("OK", "west", "west", [("east", "off", "Off"), ("west", "on", "OK")]),
        "pinged-rtr": ("OK", "east", None, [("east", "on", "OK"), ("west", "ping", "OK")]),
        "dmz-rtr": ("Ping: OK", "west", "west", [("east", "off", "Off"), ("west", "ping", "OK")]),
    }
