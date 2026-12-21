"""CFG-016, META-018: contract 1.4.0's platform, and a device with no management address (E.50).

Contract 1.4.0 names a model's and a device's operating system family ``platform`` (D-10).
vakr monitors without it, so it is a known field that the pull passes over, never "unknown".
A tool that connects to devices passes over a device with no management address and names it
(D-23): vakr's plan lets such a new device wait, with the reason.

Dependencies:
    tests.unit.inventory.source_bundles, source_worlds: The shared example and a store.

Example:
    $ uv run pytest tests/unit/inventory/test_source_platform.py
"""

import json
from typing import Any

import pytest

from tests.unit.inventory.source_bundles import EXAMPLES
from tests.unit.inventory.source_worlds import World, waits
from vakr.inventory.source.bundle import read_bundle

PLATFORM = EXAMPLES / "valid" / "13-hirdir-platform.json"
"""The contract's example of 1.4.0: models and devices with a platform, and one with no address."""


def for_vakr() -> dict[str, Any]:
    """Return the example as a bundle for vakr, which a pull takes.

    Args:
        None

    Returns:
        dict[str, Any]: The example's JSON objects, with the audience ``vakr`` and each device
        registered with vakr, as a person ticks vakr's box in hirdir.

    Raises:
        None
    """
    doc = json.loads(PLATFORM.read_text("utf-8")) | {"audience": "vakr"}
    for device in doc["devices"]:
        device["registrations"] = [{"system": "vakr", "status": "registered"}]
    return doc


def test_cfg016_platform_is_known_and_passed_over() -> None:
    """CFG-016, E.43 #3, E.50: the example reads with no unknown field, and vakr keeps no platform.

    Args:
        None

    Returns:
        None

    Raises:
        AssertionError: If a platform is called unknown, or kept.
    """
    read = read_bundle(PLATFORM.read_bytes())
    assert (read.contract_version, read.unknown) == ("1.4.0", ())
    assert [d.name for d in read.devices] == ["exa-sw-01", "exa-sw-02", "exa-pdu-01", "exa-leaf-01"]
    assert read.catalog is not None
    assert len(read.catalog.entries) == 4
    kept = [*read.devices, *read.catalog.entries]
    assert not any(hasattr(record, "platform") for record in kept)


def test_meta018_a_new_device_with_no_management_address_waits_and_is_named() -> None:
    """META-018, D-23, E.50: the plan names the device and the reason; the rest is applied.

    Args:
        None

    Returns:
        None

    Raises:
        AssertionError: If the device is added, or not named.
    """
    world = World()
    assert waits(world.plan(for_vakr())) == {
        "device exa-pdu-01": "it has no primary management address and no FQDN in hirdir"
    }
    world.apply(for_vakr())
    assert world.device("exa-sw-01").poll_address == "192.0.2.30"
    with pytest.raises(StopIteration):
        world.device("exa-pdu-01")
