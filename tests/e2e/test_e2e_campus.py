"""The large site of the end-to-end seed says what the browser tests rely on (E.60, MPOS-008).

The scenario ``campus`` is built as ``tests.e2e.serve`` builds it and read through the
real application, as ``test_e2e_seed.py`` does for the fleet.

Dependencies:
    tests.e2e.seed, campus; vakr.app.api.build; tests.unit.api.api_testkit.peer_client.

Example:
    $ uv run pytest tests/e2e/test_e2e_campus.py
"""

from collections import Counter
from collections.abc import Iterator
from typing import Any

import pytest

from tests.e2e.seed import ADMIN_USER, OPERATOR_USER, Install, build_install
from tests.unit.api.api_testkit import peer_client
from tests.unit.auth.auth_testkit import cheap_hasher, new_password
from vakr.api.app import create_app
from vakr.app.api.build import build_parts
from vakr.auth import Passwords
from vakr.domain.users import Role


@pytest.fixture(scope="module")
def campus(tmp_path_factory: pytest.TempPathFactory) -> Iterator[tuple[Install, Any]]:
    """Seed the scenario once and serve it in-process to a socket operator.

    Args:
        tmp_path_factory: Temporary directories for the module.

    Returns:
        Iterator[tuple[Install, Any]]: The install and a test client.

    Raises:
        None
    """
    passwords = {ADMIN_USER: new_password(), OPERATOR_USER: new_password()}
    hashing = Passwords(cheap_hasher())
    install = build_install(tmp_path_factory.mktemp("e2e"), 18997, "campus", passwords, hashing)
    parts = build_parts(install.paths, passwords=hashing)
    try:
        yield install, peer_client(create_app(parts.context), Role.OPERATOR)
    finally:
        parts.close()
        if install.collector is not None:
            install.collector.close()


def test_e60_the_campus_has_47_devices_of_four_kinds(campus: tuple[Install, Any]) -> None:
    """UI-008, E.60 #15 to #17: ten devices in trouble, eight of one kind with one fault.

    Args:
        campus: The install and client.

    Returns:
        None

    Raises:
        None
    """
    _, client = campus
    answer = client.get("/api/v1/site-summaries").json()
    site = next(s for s in answer["sites"] if s["name"] == "Houston Campus")
    assert (site["devices"], site["trouble_total"], len(site["trouble"])) == (47, 10, 10)
    kinds = {k["kind"]: (k["devices"], k["trouble"]) for k in site["kinds"]}
    assert kinds == {"switch": (38, 9), "router": (2, 1), "firewall": (1, 0),
                     "wireless-controller": (6, 0)}  # fmt: skip
    down = [t for t in site["trouble"] if t["status"]["label"] == "Down"]
    assert [t["name"] for t in down] == [f"hou-acc-{n}" for n in range(29, 37)]
    assert all(t["status_since"] for t in down)


def test_e60_both_collectors_give_data_and_know_what_is_usual(campus: tuple[Install, Any]) -> None:
    """MPOS-008, E.60 #2, #3, #7: a slow router is far from its usual delay at both.

    Args:
        campus: The install and client.

    Returns:
        None

    Raises:
        None
    """
    install, client = campus
    slow = install.seeded.devices["hou-rtr-02"].id
    answer = client.get("/api/v1/latency", params={"device": str(slow)}).json()
    assert [(c["position"], c["gives_data"]) for c in answer["collectors"]] == [
        ("east", True),
        ("west", True),
    ]
    positions = answer["rows"][0]["positions"]
    assert len(positions) == 2
    for one in positions:
        assert one["usual_delay_ms"] == pytest.approx(1.2)
        assert one["delay_ms"] > 250
        assert one["far"] is not None


def test_e62_7_the_overview_has_the_wan_page_s_order(campus: tuple[Install, Any]) -> None:
    """E.62 #7, E.59 #8: down first, then the fullest, as on the WAN page.

    Args:
        campus: The install and client.

    Returns:
        None

    Raises:
        None
    """
    _, client = campus
    wan = client.get("/api/v1/wan-circuits", params={"sort": "attention_utilization"}).json()
    names = [r["ref"]["carrier_circuit_id"] for r in wan["rows"]]
    assert len(names) == 5
    overview = client.get("/api/v1/overview").json()["wan"]["rows"]
    assert [r["ref"]["carrier_circuit_id"] for r in overview] == names


def test_e62_13_the_device_list_gives_each_kind(campus: tuple[Install, Any]) -> None:
    """E.62 #13: the kind of each device of a site, as the sites at a glance count them.

    Args:
        campus: The install and client.

    Returns:
        None

    Raises:
        None
    """
    install, client = campus
    site = install.seeded.labels["sites"]["Houston Campus"]
    rows = client.get("/api/v1/devices", params={"site": site, "limit": 500}).json()["rows"]
    assert Counter(r["kind"] for r in rows) == {
        "switch": 38, "router": 2, "firewall": 1, "wireless-controller": 6}  # fmt: skip
    other = client.get("/api/v1/devices", params={"search": "core1"}).json()["rows"]
    assert [r["kind"] for r in other] == [None]
