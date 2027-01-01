"""The seed of chosen collectors says what the browser tests rely on (MPOS-009, E.86).

The scenario ``chosen`` is built as ``tests.e2e.serve`` builds it and read through the real
application, as ``test_e2e_seed.py`` does for the fleet.

Dependencies:
    tests.e2e.e2e_testkit, seed, chosen.

Example:
    $ uv run pytest tests/e2e/test_e2e_chosen.py
"""

from collections.abc import Iterator
from typing import Any

import pytest

from tests.e2e.chosen import CHOSEN_DEVICES
from tests.e2e.e2e_testkit import serving
from tests.e2e.seed import Install


@pytest.fixture(scope="module")
def chosen(tmp_path_factory: pytest.TempPathFactory) -> Iterator[tuple[Install, Any]]:
    """Seed the scenario once and serve it in-process to a socket operator.

    Args:
        tmp_path_factory: Temporary directories for the module.

    Returns:
        Iterator[tuple[Install, Any]]: The install and a test client.

    Raises:
        None
    """
    with serving(tmp_path_factory.mktemp("e2e"), "chosen") as found:
        yield found


def test_mpos009_the_api_tells_who_polls_each_router(chosen: tuple[Install, Any]) -> None:
    """MPOS-009, E.86 #3, #4: the state, whose figures they are, and each collector's line.

    Args:
        chosen: The install and client.

    Returns:
        None

    Raises:
        None
    """
    install, client = chosen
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
