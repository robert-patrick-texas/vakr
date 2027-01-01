"""CLI: ``vakr device collector`` against a real SQLite database (MPOS-009, MPOS-003, E.88).

Dependencies:
    pytest; the install of ``test_device_cli``.

Example:
    $ uv run pytest tests/unit/inventory/test_collector_cli.py
"""

import json
from pathlib import Path

import pytest

from tests.contract import contract_samples as samples
from tests.unit.inventory.test_device_cli import root, run, store
from vakr.adapters.sqlite.metadata import sqlite_uow_factory
from vakr.domain.paging import PageRequest

__all__ = ["root"]


def add(root: Path, *names: str, collectors: tuple[str, ...] = ("east", "west")) -> None:
    """Store collectors and devices.

    Args:
        root: Install root.
        *names: The devices.
        collectors: The collectors.

    Returns:
        None

    Raises:
        None
    """
    opened = store(root)
    try:
        with sqlite_uow_factory(opened)() as uow:
            for name in collectors:
                uow.collectors.add(samples.collector(name))
            for n, name in enumerate(names, start=1):
                uow.devices.add(samples.device(name, poll_address=f"192.0.2.{n}",
                                               credential_ref="network-v2c"))  # fmt: skip
            uow.commit()
    finally:
        opened.close()


def test_mpos009_the_command_sets_one_collector_for_many_devices(
    root: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """MPOS-009, SEC-018, E.88 #1, #2: by position; refusals change nothing; the record shows it.

    Args:
        root: Install root.
        capsys: Captures output.

    Returns:
        None

    Raises:
        None
    """
    add(root, "a", "b")
    assert run(capsys, "device", "collector", "West", "off", "a", "b", "--dev") == (
        0, "West off: 2 changed, 0 had it already\n")  # fmt: skip
    code, text = run(capsys, "device", "collector", "east", "ping", "a", "b", "--json", "--dev")
    assert (code, len(json.loads(text)["changed"])) == (0, 2)
    code, text = run(capsys, "device", "show", "a")
    assert (code, "collectors_off: west" in text, "collectors_ping_only: east" in text) == (
        0, True, True)  # fmt: skip
    for argv, why in (
        (("east", "off", "a"), "Off at every collector; use Disabled to stop polling"),
        (("north", "off", "a"), "no collector 'north'; vakr knows east, west"),
        (("east", "off", "nowhere"), "no device named 'nowhere'; nothing changed"),
    ):
        code, text = run(capsys, "device", "collector", *argv, "--dev")
        assert (code, why in text) == (1, True), text
    assert run(capsys, "device", "show", "a")[1].count("collectors_ping_only: east") == 1
    opened = store(root)
    try:
        with sqlite_uow_factory(opened)() as uow:
            events = uow.audit.list_page(PageRequest(20)).items
    finally:
        opened.close()
    assert len(events) == 4
    assert all(e.action == "device.update" and e.actor.startswith("cli:") for e in events)


def test_mpos003_a_peer_refuses_the_command(root: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """MPOS-003: the choice is set on the primary, and the refusal names it.

    Args:
        root: Install root.
        capsys: Captures output.

    Returns:
        None

    Raises:
        None
    """
    add(root, "a")
    (root / "etc/vakr/config.toml").write_text(
        'config_version = 3\n[node]\nrole = "peer"\nprimary_url = "https://192.0.2.20"\n'
    )
    code, text = run(capsys, "device", "collector", "west", "off", "a", "--dev")
    assert (code, "192.0.2.20" in text) == (1, True), text
