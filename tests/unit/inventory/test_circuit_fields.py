"""CFG-014: a circuit's fields in files, imports, edits and exports (META-007, E.41).

A person types rates in Mb/s with at most two decimals, in every way a
circuit can be changed. A blank rate stays blank, and a change is worded in
the units that were typed.

Dependencies:
    pytest; tests.unit.inventory.bulk_fixtures; vakr.inventory.

Example:
    $ uv run pytest tests/unit/inventory/test_circuit_fields.py
"""

from dataclasses import replace

import pytest

from tests.unit.inventory.bulk_fixtures import Seeded, apply_raw, plan_of, seeded, toml_doc
from vakr.domain.enums import CircuitType
from vakr.domain.interfaces import Interface, InterfaceAnnotation
from vakr.domain.inventory import API_MANAGED
from vakr.inventory.edits.annotations import AnnotationEditor
from vakr.inventory.errors import InventoryError
from vakr.inventory.export_data import load_export
from vakr.inventory.export_render import export_csv, export_toml
from vakr.inventory.import_file import parse_import
from vakr.inventory.plan_interfaces import wanted_annotation
from vakr.inventory.reads import device_interfaces
from vakr.ports.clock import SystemClock

ROW = '[[interface_annotations]]\ndevice = "core9"\nifname = "Te1/0/1"\n'
CIRCUIT = InterfaceAnnotation(
    carrier="Example ISP", carrier_circuit_id="CKT-0001", enterprise_circuit_id="ENT-0001",
    circuit_type=CircuitType.POINT_TO_POINT, port_bps=10**9, down_bps=100_000_000,
    up_bps=1_540_000,
)  # fmt: skip
TOML = ROW + (
    'carrier = "Example ISP"\ncarrier_circuit_id = "CKT-0001"\nenterprise_circuit_id = "ENT-0001"\n'
    'circuit_type = "point_to_point"\nport_mbps = 1000\ndown_mbps = 100.0\nup_mbps = 1.54\n'
)
CSV = (
    "device,ifname,carrier,carrier_circuit_id,enterprise_circuit_id,circuit_type,port_mbps,"
    "down_mbps,up_mbps\n"
    "core9,Te1/0/1,Example ISP,CKT-0001,ENT-0001,point_to_point,1000,100.0,1.54\n"
)


def with_editor() -> tuple[Seeded, AnnotationEditor]:
    """Store the sample inventory; ``core9 Te1/0/1`` is API-managed and has nothing set.

    Args:
        None

    Returns:
        tuple: The store, and the editor that the API and the command line use.

    Raises:
        None
    """
    store = seeded()
    return store, AnnotationEditor(store.factory, SystemClock())


def port_of(store: Seeded) -> Interface:
    """Return ``core9 Te1/0/1`` as stored.

    Args:
        store: The store.

    Returns:
        Interface: The port.

    Raises:
        None
    """
    with store.factory() as uow:
        (port,) = device_interfaces(uow, store.core9.id)
    return port


def test_cfg014_a_file_and_a_csv_say_the_same_circuit() -> None:
    """CFG-014: every field reads alike from TOML and from CSV; storage holds whole bit/s.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    (from_toml,) = toml_doc(TOML).annotations
    (from_csv,) = parse_import(CSV.encode(), "notes.csv", None, None).annotations
    assert wanted_annotation(from_toml) == wanted_annotation(from_csv) == CIRCUIT
    assert {"port_bps", "down_bps", "up_bps", "circuit_type"} <= from_csv.given


@pytest.mark.parametrize(
    ("key", "value", "why"),
    [
        ("down_mbps", "1.544", "takes at most two decimals"),
        ("up_mbps", "0", "must be from 0.01 to 10,000,000 Mb/s"),
        ("port_mbps", "10000000.01", "must be from 0.01 to 10,000,000 Mb/s"),
        ("circuit_type", "satellite", "expected one of: internet, mpls"),
        ("enterprise_circuit_id", "E" * 101, "must be 1-100 characters on one line"),
    ],
)
def test_cfg014_every_way_in_refuses_the_same_values(key: str, value: str, why: str) -> None:
    """CFG-014: a file, a CSV and an edit refuse a third decimal and a value out of bounds.

    Args:
        key: The field.
        value: A value it does not take.
        why: Part of the reason.

    Returns:
        None

    Raises:
        None
    """
    rate = key.endswith("_mbps")
    store, editor = with_editor()
    for name, text in (("n.toml", f"{ROW}{key} = {value if rate else repr(value)}\n"),
                       ("n.csv", f"device,ifname,{key}\ncore9,Te1/0/1,{value}\n")):  # fmt: skip
        with pytest.raises(InventoryError, match=why):
            plan_of(store.factory, text.encode(), name)
    with pytest.raises(InventoryError, match=why) as caught:
        editor.annotate(port_of(store).id, {key: float(value) if rate else value}, version=1,
                        actor="alice")  # fmt: skip
    assert [i.path for i in caught.value.issues] == [key]


def test_cfg014_a_blank_rate_stays_blank_and_changes_read_in_mbps() -> None:
    """CFG-014, E.41 #12: an edit of one rate never fills the other; changes say Mb/s.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    store, editor = with_editor()
    made = editor.annotate(port_of(store).id, {"down_mbps": 50}, version=1, actor="alice")
    assert made.changes == ("down_mbps: none -> 50",)
    assert port_of(store).annotation == InterfaceAnnotation(down_bps=50_000_000)
    again = editor.annotate(port_of(store).id, {"down_mbps": 1.54, "circuit_type": "mpls"},
                            version=2, actor="alice")  # fmt: skip
    assert again.changes == ("circuit_type: none -> mpls", "down_mbps: 50 -> 1.54")
    plan = apply_raw(store.factory, b"device,ifname,down_mbps\ncore9,Te1/0/1,\n", "n.csv")
    assert [c.details for c in plan.changes] == [("down_mbps: 1.54 -> none",)]
    assert port_of(store).annotation == InterfaceAnnotation(circuit_type=CircuitType.MPLS)


@pytest.mark.parametrize("kind", ["toml", "csv"])
def test_cfg014_an_export_reads_back_as_the_same_circuit(kind: str) -> None:
    """CFG-014, CFG-011: export and import are a round trip, blank rates included.

    Args:
        kind: The export format.

    Returns:
        None

    Raises:
        None
    """
    store, _ = with_editor()
    for note in (CIRCUIT, replace(CIRCUIT, up_bps=None, port_bps=None)):
        port = port_of(store)
        with store.factory() as uow:
            uow.interfaces.update(replace(port, annotation=note), writer=API_MANAGED)
            uow.commit()
        with store.factory() as uow:
            found = load_export(uow, "api")
        write = export_toml if kind == "toml" else export_csv
        text = write(found, "annotations")
        (entry,) = parse_import(text.encode(), f"notes.{kind}", None, None).annotations
        assert wanted_annotation(entry) == note
        assert apply_raw(store.factory, text.encode(), f"notes.{kind}").changes == ()
