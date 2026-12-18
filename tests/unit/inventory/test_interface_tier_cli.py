"""CLI: ``vakr interface tier`` and ``annotate --interest ignored`` (META-011, E.45 #24).

Runs the real command against a relocated install with a SQLite metadata
database: several interfaces of one device are ignored at once and taken
back with ``--unignore``; an interface with a circuit and one that
``inventory.toml`` manages are refused with exit status 1 and a plain reason.

Dependencies:
    pytest; vakr.cli.main; tests.unit.inventory.test_device_cli.

Example:
    $ uv run pytest tests/unit/inventory/test_interface_tier_cli.py
"""

from pathlib import Path

import pytest

from tests.contract import contract_samples as samples
from tests.unit.inventory import test_device_cli
from tests.unit.inventory.test_device_cli import run, store
from vakr.adapters.sqlite.metadata import sqlite_uow_factory
from vakr.domain.interfaces import InterfaceAnnotation
from vakr.domain.paging import PageRequest
from vakr.inventory.model import FILE_OWNER

root = test_device_cli.root  # the relocated install, as a fixture of this module too
TIER = ("interface", "tier", "edge1")


def test_meta011_interface_tier_ignores_many_and_takes_them_back(
    root: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """META-011, META-008, SEC-018, E.45 #19, #24: all or nothing, audited as cli:<login>.

    Args:
        root: Install root.
        capsys: Captures output.

    Returns:
        None

    Raises:
        None
    """
    opened = store(root)
    try:
        with sqlite_uow_factory(opened)() as uow:
            device = uow.devices.add(samples.device("edge1", poll_address="192.0.2.10"))
            for n, name in enumerate(("Gi0/0/0", "Gi0/0/1")):
                uow.interfaces.add(samples.interface(device.id, name, if_index=n + 1))
            uow.interfaces.add(samples.interface(
                device.id, "Gi0/0/7", if_index=7,
                annotation=InterfaceAnnotation(is_wan_circuit=True)))  # fmt: skip
            uow.interfaces.add(samples.interface(device.id, "Gi0/0/9", if_index=9,
                                                 managed_by=FILE_OWNER))  # fmt: skip
            uow.commit()
    finally:
        opened.close()
    code, text = run(capsys, *TIER, "Gi0/0/0", "Gi0/0/1", "--tier", "ignored")
    assert (code, text.strip()) == (0, "set 2 interface(s), 0 already so")
    code, text = run(capsys, *TIER, "Gi0/0/1", "Gi0/0/7", "--tier", "ignored")
    assert (code, "it carries a circuit, so it can't be ignored" in text) == (1, True), text
    code, text = run(capsys, *TIER, "Gi0/0/0", "Gi0/0/9", "--unignore")
    assert (code, "managed by inventory.toml" in text) == (1, True), text
    code, text = run(capsys, *TIER, "Gi0/0/0", "Gi0/0/1", "--unignore")
    assert (code, text.strip()) == (0, "set 2 interface(s), 0 already so")
    code, text = run(capsys, "interface", "annotate", "edge1", "Gi0/0/7", "--interest", "ignored")
    assert (code, "interest: it carries a circuit" in text) == (1, True), text
    code, text = run(capsys, "interface", "annotate", "edge1", "Gi0/0/0", "--interest", "ignored")
    assert (code, "interest: none -> ignored" in text) == (0, True), text
    with pytest.raises(SystemExit) as usage:  # --tier or --unignore
        run(capsys, *TIER, "Gi0/0/0")
    assert usage.value.code == 2
    opened = store(root)
    try:
        with sqlite_uow_factory(opened)() as uow:
            events = uow.audit.list_page(PageRequest(20)).items
    finally:
        opened.close()
    assert sorted(e.action for e in events) == ["interface.ignore", "interface.ignore",
                                                "interface.ignore", "interface.unignore",
                                                "interface.unignore"]  # fmt: skip
    assert all(e.actor.startswith("cli:") for e in events)
