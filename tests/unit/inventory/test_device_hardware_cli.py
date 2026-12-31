"""CLI: ``vakr device hardware DEVICE`` prints what the API's hardware read gives (ADR-038, E.46).

Runs the real command against a relocated install (``VAKR_ROOT``) with a
SQLite metadata database: a stack from hirdir, with each difference from its
record and its stack ports, and a device with no ENTITY-MIB, whose values
print as "—" with the reason (DISC-008). ``--json`` prints the API's JSON;
``--history`` prints the changes, newest first (E.46 #64).

Dependencies:
    pytest; vakr.cli.main; the SQLite metadata adapter; tests.unit.query.hardware_testkit.

Example:
    $ uv run pytest tests/unit/inventory/test_device_hardware_cli.py
"""

import json
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path

import pytest

from tests.contract import contract_samples as samples
from tests.simulators.snmp.hardware_dataset import PID, SOFTWARE, STACK_SERIALS
from tests.unit.query.hardware_testkit import declared_stack, store_hardware
from vakr.adapters.sqlite.metadata import (
    METADATA_FILE,
    SqliteMetadataStore,
    metadata_migrations,
    sqlite_uow_factory,
)
from vakr.cli.main import main
from vakr.domain.enums import DeviceForm
from vakr.domain.source import HIRDIR, FromSource
from vakr.inventory.source.render import plain

NOTE = "from the SNMP ID, confirmed by the chassis"
"""Where the maker's name comes from (E.76)."""


@pytest.fixture
def root(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Relocate the install with a stack from hirdir and a device with no ENTITY-MIB.

    Args:
        tmp_path: Install root.
        monkeypatch: Sets ``VAKR_ROOT``.

    Returns:
        Path: The install root.

    Raises:
        None
    """
    monkeypatch.setenv("VAKR_ROOT", str(tmp_path))
    (tmp_path / "var/lib/vakr").mkdir(parents=True)
    path = tmp_path / "var/lib/vakr" / METADATA_FILE
    metadata_migrations(path).migrate()
    said = replace(declared_stack(STACK_SERIALS, PID), serial_number="FOC0000Z111")
    from_hirdir = FromSource("stack1", form=DeviceForm.STACK, hardware=said)
    stack = samples.device("stack1", managed_by=HIRDIR, from_source=from_hirdir)
    plain = samples.device("r1", poll_address="192.0.2.51")
    store = SqliteMetadataStore(path)
    try:
        factory = sqlite_uow_factory(store)
        with factory() as uow:
            uow.devices.add(stack)
            uow.devices.add(plain)
            uow.interfaces.add(samples.interface(stack.id, "StackPort1/1", if_index=63))
            uow.commit()
        store_hardware(factory, stack.id, "stack3")
        store_hardware(factory, stack.id, "stack_missing", at=datetime(2026, 12, 2, tzinfo=UTC))
        store_hardware(factory, stack.id, "stack3", at=datetime(2026, 12, 3, tzinfo=UTC))
        store_hardware(factory, plain.id, "none")
    finally:
        store.close()
    return tmp_path


def run(capsys: pytest.CaptureFixture[str], *argv: str) -> tuple[int, str]:
    """Run ``vakr`` and return its exit code and combined output.

    Args:
        capsys: Captures output.
        *argv: Arguments.

    Returns:
        tuple[int, str]: Exit code and stdout plus stderr.

    Raises:
        None
    """
    code = main(list(argv))
    out = capsys.readouterr()
    return code, out.out + out.err


@pytest.mark.usefixtures("root")
def test_meta001_hardware_prints_both_sides_and_each_difference(
    capsys: pytest.CaptureFixture[str],
) -> None:
    """META-001, ADR-038: the forms, the identity beside hirdir's, the members, a difference.

    Args:
        capsys: Captures output.

    Returns:
        None

    Raises:
        None
    """
    code, text = run(capsys, "device", "hardware", "stack1")
    assert code == 0, text
    lines = text.splitlines()
    assert lines[:5] == ["stack1 (hirdir)", "Form: stack (hirdir: stack)",
                         f"Vendor: Cisco (hirdir: Cisco), {NOTE}",
                         f"PID: {PID} (hirdir: {PID})",
                         f"Serial: {STACK_SERIALS[1]} (hirdir: FOC0000Z111)"]  # fmt: skip
    assert lines[5].startswith("Model: — (not found) (hirdir: ")  # no catalog yet (E.47)
    assert lines[6] == f"Software: {SOFTWARE}"
    assert f"  serial_number: hirdir FOC0000Z111, device {STACK_SERIALS[1]}" in lines
    assert f"  1: master, ready, {PID}, {STACK_SERIALS[1]}, yes" in lines
    ports = lines.index("Stack ports: switch, port, state")
    assert lines[ports + 1 : ports + 3] == ["  1: StackPort1/1, up",
                                            "  — (not found): ifIndex 64, up"]  # fmt: skip
    assert "  — (not found): ifIndex 68, up" in lines
    code, text = run(capsys, "device", "hardware", "stack1", "--json")
    body = json.loads(text)
    assert (code, body["observed_form"], len(body["members"])) == (0, "stack", 3)
    swap = {"field": "serial_number", "member": None, "declared": "FOC0000Z111",
            "observed": STACK_SERIALS[1]}  # fmt: skip
    assert body["differences"] == [swap]


@pytest.mark.usefixtures("root")
def test_disc008_no_entity_mib_prints_a_reason_and_an_unknown_device_exits_1(
    capsys: pytest.CaptureFixture[str],
) -> None:
    """DISC-008: "—" with the reason, never an empty value; exit 1 for no such device.

    Args:
        capsys: Captures output.

    Returns:
        None

    Raises:
        None
    """
    code, text = run(capsys, "device", "hardware", "r1")
    assert code == 0, text
    assert "Form: — (not supported) (declared: —)" in text
    assert "Entries: — (not supported)" in text
    assert "Members" not in text
    assert run(capsys, "device", "hardware", "nowhere")[0] == 1
    assert plain("sw\x1b[2J1") == "sw?[2J1"  # the rule the command prints device text by


@pytest.mark.usefixtures("root")
def test_e46_history_prints_each_change_newest_first(capsys: pytest.CaptureFixture[str]) -> None:
    """E.46 #8, #64: one line a change, device text made plain; --json gives the API's JSON.

    Args:
        capsys: Captures output.

    Returns:
        None

    Raises:
        None
    """
    code, text = run(capsys, "device", "hardware", "stack1", "--history")
    assert code == 0, text
    assert "stack1: changes, newest first" in text
    assert f"entity-physical serial_num.3000: {STACK_SERIALS[3]} -> — (discovery)" in text
    assert "entity-physical mfg_name.3000: — (left blank) -> — (discovery)" in text
    back = text.index("cisco-stackwise port_state.67: 2 -> 1 (discovery)")
    assert back < text.index("cisco-stackwise port_state.67: 1 -> 2 (discovery)")
    assert "Members" not in text  # the history alone
    code, text = run(capsys, "device", "hardware", "stack1", "--history", "--json")
    body = json.loads(text)
    assert code == 0
    assert body["changes"][0]["changed_at"] == "2026-12-03T00:00:00Z"
    code, text = run(capsys, "device", "hardware", "r1", "--history")
    assert (code, text.splitlines()[-2:]) == (0, ["r1: changes, newest first", "  none"])
