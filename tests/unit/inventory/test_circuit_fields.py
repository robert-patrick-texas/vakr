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
from uuid import uuid7

import pytest

from tests.unit.api.test_api_inventory_edits import setup
from tests.unit.inventory.bulk_fixtures import Seeded, apply_raw, plan_of, seeded, toml_doc
from vakr.domain.enums import CircuitType
from vakr.domain.interfaces import Interface, InterfaceAnnotation
from vakr.domain.inventory import API_MANAGED
from vakr.inventory.edits.annotations import AnnotationEditor
from vakr.inventory.errors import InventoryError
from vakr.inventory.export_csv import export_csv
from vakr.inventory.export_data import load_export
from vakr.inventory.export_render import export_toml
from vakr.inventory.import_file import parse_import
from vakr.inventory.plan_interfaces import wanted_annotation
from vakr.inventory.reads import device_interfaces
from vakr.inventory.upstream import Upstream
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
    """CFG-014, E.41 #12: an edit of one rate never fills the other in storage; changes say Mb/s.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    store, editor = with_editor()
    made = editor.annotate(port_of(store).id, {"down_mbps": 50, "port_mbps": 100}, version=1,
                           actor="alice")  # fmt: skip
    assert made.changes == ("port_mbps: none -> 100", "down_mbps: none -> 50")
    assert port_of(store).annotation == InterfaceAnnotation(port_bps=10**8, down_bps=50_000_000)
    again = editor.annotate(port_of(store).id, {"down_mbps": 1.54, "circuit_type": "mpls"},
                            version=2, actor="alice")  # fmt: skip
    assert again.changes == ("circuit_type: none -> mpls", "down_mbps: 50 -> 1.54")
    plan = apply_raw(store.factory, b"device,ifname,down_mbps\ncore9,Te1/0/1,\n", "n.csv")
    assert [c.details for c in plan.changes] == [("down_mbps: 1.54 -> none",)]
    assert port_of(store).annotation == InterfaceAnnotation(circuit_type=CircuitType.MPLS,
                                                            port_bps=10**8)  # fmt: skip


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
    for note in (CIRCUIT, replace(CIRCUIT, up_bps=None)):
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


def test_meta007_one_rate_needs_the_port_speed_or_the_other_rate() -> None:
    """META-007, CFG-014, E.41 #12: a blank rate takes the port speed, so one rate needs one.

    A file, a CSV import and an edit (the API, the command line, the web UI) refuse it alike,
    and name what to add. A CSV row without every rate column is judged with the stored rates.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    store, editor = with_editor()
    why = "down_mbps: needs port_mbps or up_mbps: a blank rate takes the port speed"
    alone = "device,ifname,down_mbps\ncore9,Te1/0/1,100\n"  # nothing stored for the rest
    for name, text in (("n.toml", f"config_version = 5\n{ROW}down_mbps = 100\n"),
                       ("n.csv", "device,ifname,port_mbps,down_mbps,up_mbps\n"
                                 "core9,Te1/0/1,,100,\n"), ("n.csv", alone)):  # fmt: skip
        with pytest.raises(InventoryError, match=why):
            plan_of(store.factory, text.encode(), name)
    with pytest.raises(InventoryError, match="needs port_mbps or down_mbps") as caught:
        editor.annotate(port_of(store).id, {"up_mbps": 40}, version=1, actor="alice")
    assert [i.path for i in caught.value.issues] == ["up_mbps"]
    made = editor.annotate(port_of(store).id, {"port_mbps": 1000, "up_mbps": 40}, version=1,
                           actor="alice")  # fmt: skip
    assert made.interface.annotation == InterfaceAnnotation(port_bps=10**9, up_bps=4 * 10**7)
    assert apply_raw(store.factory, alone.encode(), "n.csv").changes  # the stored port speed counts
    assert port_of(store).annotation == InterfaceAnnotation(port_bps=10**9, down_bps=10**8,
                                                            up_bps=4 * 10**7)  # fmt: skip


def test_meta007_an_import_judges_one_rate_with_the_stored_rates() -> None:
    """META-007, CFG-014, E.38, E.41 #12: a TOML import and a CSV import judge one rate alike.

    An import keeps the stored rates that a row leaves out, so a stored port speed covers
    one rate in either format. A mistyped rate is named once, with no false lone-rate problem.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    store, editor = with_editor()
    editor.annotate(port_of(store).id, {"port_mbps": 1000, "up_mbps": 40}, version=1, actor="alice")
    for name, text in (("n.toml", f"config_version = 5\n{ROW}up_mbps = 60\n"),
                       ("n.csv", "device,ifname,up_mbps\ncore9,Te1/0/1,50\n")):  # fmt: skip
        assert apply_raw(store.factory, text.encode(), name).changes, name
    assert port_of(store).annotation == InterfaceAnnotation(port_bps=10**9, up_bps=5 * 10**7)
    typo = b"device,ifname,port_mbps,down_mbps,up_mbps\ncore9,Te1/0/1,abc,100,\n"
    with pytest.raises(InventoryError) as caught:
        parse_import(typo, "n.csv", None, None)
    assert [i.path for i in caught.value.issues] == ["row 2, column port_mbps"]


def test_meta007_a_stored_rate_alone_blocks_no_other_field() -> None:
    """META-007, E.41 #12, E.43: one rate alone is judged only when an edit names a rate.

    hirdir decides a circuit's rates, so vakr can't fix one stored alone. It must not
    refuse a change of the interface's tier.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    kit, admin, csrf = setup()
    kit.context.upstream = Upstream("https://hirdir.example.net")
    note = InterfaceAnnotation(is_wan_circuit=True, carrier="Example ISP", circuit_hid=uuid7(),
                               carrier_hid=uuid7(), down_bps=10**8)  # fmt: skip
    port = kit.fleet.interface(kit.fleet.device("lab1"), "Gi0/0/0", annotation=note)
    url = f"/api/v1/interfaces/{port.id}/annotation"
    version = admin.get(url).json()["version"]
    tier = admin.patch(url, json={"version": version, "interest": "high"}, headers=csrf)
    assert tier.status_code == 200, tier.text
    rate = admin.patch(url, json={"version": tier.json()["version"], "port_mbps": 1000},
                       headers=csrf)  # fmt: skip
    assert rate.status_code == 409, rate.text  # hirdir decides the circuit
