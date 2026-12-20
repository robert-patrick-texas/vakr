"""CLI: ``vakr interface order`` (LIFE-007, E.49 #12, #16).

Runs the real command against a relocated install with a SQLite metadata
database: several interfaces of one device get a number at once, ``IFNAME=``
clears one, and an interface that ``inventory.toml`` manages refuses the
whole change with exit status 1. A malformed argument is a usage error.

Dependencies:
    pytest; vakr.cli.main; tests.unit.inventory.test_device_cli.

Example:
    $ uv run pytest tests/unit/inventory/test_interface_order_cli.py
"""

from pathlib import Path

import pytest

from tests.contract import contract_samples as samples
from tests.unit.inventory import test_device_cli
from tests.unit.inventory.test_device_cli import run, store
from vakr.adapters.sqlite.metadata import sqlite_uow_factory
from vakr.domain.paging import PageRequest
from vakr.inventory.model import FILE_OWNER

root = test_device_cli.root  # the relocated install, as a fixture of this module too
ORDER = ("interface", "order", "edge1")


def test_e49_16_interface_order_numbers_many_and_clears_one(
    root: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """LIFE-007, META-008, SEC-018, E.49 #12, #13, #16: all or nothing, audited as cli:<login>.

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
            uow.interfaces.add(samples.interface(device.id, "Gi0/0/9", if_index=9,
                                                 managed_by=FILE_OWNER))  # fmt: skip
            uow.commit()
    finally:
        opened.close()
    code, text = run(capsys, *ORDER, "Gi0/0/0=20", "Gi0/0/1=1000000")
    assert (code, text.strip()) == (0, "set 2 interface(s), 0 already so")
    code, text = run(capsys, *ORDER, "Gi0/0/0=", "Gi0/0/9=1")
    assert (code, "managed by inventory.toml" in text) == (1, True), text
    code, text = run(capsys, *ORDER, "Gi0/0/0=", "Gi0/0/1=1000000")
    assert (code, text.strip()) == (0, "set 1 interface(s), 1 already so")
    for wrong in ("Gi0/0/0", "=5", "Gi0/0/0=-1", "Gi0/0/0=1000001", "Gi0/0/0=x"):
        with pytest.raises(SystemExit) as usage:
            run(capsys, *ORDER, wrong)
        assert usage.value.code == 2, wrong
    opened = store(root)
    try:
        with sqlite_uow_factory(opened)() as uow:
            events = uow.audit.list_page(PageRequest(20)).items
            found = uow.interfaces.list_page(PageRequest(20)).items
            ranks = {i.if_name: i.annotation.display_rank for i in found}
    finally:
        opened.close()
    assert sorted(e.summary for e in events) == [
        "edge1 Gi0/0/0: display_rank: 20 -> none", "edge1 Gi0/0/0: display_rank: none -> 20",
        "edge1 Gi0/0/1: display_rank: none -> 1000000"]  # fmt: skip
    assert all(e.actor.startswith("cli:") and e.action == "interface.annotate" for e in events)
    assert ranks == {"Gi0/0/0": None, "Gi0/0/1": 1_000_000, "Gi0/0/9": None}
