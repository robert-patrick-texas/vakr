"""The device CSV export carries what each device reports of its hardware (ADR-038, E.46, META-010).

``observed_vendor``, ``observed_pid`` and ``observed_serial_number`` are
information columns (the vendor is the maker's one name, E.76): an export writes
them, and an import reads none of them, so an export still plans as no changes.
A device that reports none has empty cells, as every missing value in an export
(E.38). The store is read once for each 1,000 devices, never once a row.

Dependencies:
    pytest; tests.unit.inventory.bulk_fixtures, tests.unit.query.hardware_testkit.

Example:
    $ uv run pytest tests/unit/inventory/test_export_observed.py
"""

import csv
import io

import pytest

from tests.simulators.snmp.hardware_dataset import ROUTER_PID, ROUTER_SERIAL
from tests.unit.inventory.bulk_fixtures import plan_text, seeded
from tests.unit.query.hardware_testkit import count_reads, store_hardware
from vakr.inventory.export_data import load_export
from vakr.inventory.export_render import export_csv
from vakr.inventory.source import seen

COLUMNS = ("observed_vendor", "observed_pid", "observed_serial_number")


def test_meta010_the_csv_shows_the_observed_hardware_and_still_plans_as_no_changes(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """META-010, E.46: observed values in the CSV, one read per 1,000 devices, ignored on import.

    Args:
        monkeypatch: Counts the reads and shrinks the read's bound to one device.

    Returns:
        None

    Raises:
        None
    """
    store = seeded()
    store_hardware(store.factory, store.edge.id, "router")
    calls = count_reads(monkeypatch)
    with store.factory() as uow:
        found = load_export(uow, "all")
    assert len(calls) == 1
    text = export_csv(found, "devices")
    rows = {r["name"]: r for r in csv.DictReader(io.StringIO(text))}
    edge = rows["edge1.example.net"]
    assert tuple(edge[c] for c in COLUMNS) == ("Cisco", ROUTER_PID, ROUTER_SERIAL)  # E.76
    assert tuple(rows["core9"][c] for c in COLUMNS) == ("", "", "")
    assert plan_text(store.factory, text.encode(), "export.csv") == ["export.csv: no changes"]
    monkeypatch.setattr(seen, "MAX_DEVICES_PER_READ", 1)
    calls.clear()
    with store.factory() as uow:
        load_export(uow, "all")
    assert len(calls) == len(found.devices) == 3
