"""hirdir's declared hardware, ``sysName`` at the first match, and the hardware report (ADR-038).

The pull copies what hirdir declares of a device and of a stack's units (E.46 #10,
#31 to #33). The first match compares ``sysName`` (E.43 #8, E.46 #35). The report
sends what vakr saw of the hardware (P-336, E.46 #36 to #42).

Dependencies:
    pytest; tests.unit.domain.test_observed_hardware for stored sets of the simulator's
    shapes; tests.unit.query.query_testkit; tests.unit.inventory.source_small.

Example:
    $ uv run pytest tests/unit/inventory/test_source_hardware.py
"""

import json
from dataclasses import replace
from datetime import datetime, timedelta
from typing import Any
from uuid import UUID

import pytest

from tests.simulators.snmp.hardware_dataset import PID, ROUTER_PID, ROUTER_SERIAL, STACK_SERIALS
from tests.unit.domain.test_observed_hardware import sets
from tests.unit.inventory.source_bundles import CATALOG, EXAMPLES
from tests.unit.inventory.source_small import H, device, doc
from tests.unit.inventory.source_worlds import pulled
from tests.unit.query.query_testkit import NOW, Fleet
from vakr.domain.enums import DeviceForm
from vakr.domain.errors import ValidationError
from vakr.domain.hardware import DeclaredHardware, DeclaredMember
from vakr.domain.inventory import Device
from vakr.domain.maker import maker
from vakr.domain.model_catalog import ModelIndex
from vakr.domain.object_sets import ENTITY_SET, SYSTEM_SET
from vakr.domain.observed_identity import HARDWARE_SETS, device_hardware
from vakr.domain.set_values import ReadOutcome, SetRead, SetValue
from vakr.domain.source import FromSource
from vakr.inventory.source.bundle import read_bundle
from vakr.inventory.source.declared import SourceHardware, SourceMember, declared, declared_pairs
from vakr.inventory.source.device_fields import from_source
from vakr.inventory.source.fits import devices_that_fit
from vakr.inventory.source.kept import stamp
from vakr.inventory.source.records import SourceDevice
from vakr.inventory.source.report import report_files
from vakr.inventory.source.report_hardware import _text, model_notes
from vakr.inventory.source.report_text import difference_lines, row_lines
from vakr.inventory.source.rows import BundleError
from vakr.inventory.source.seen import stored_sets
from vakr.inventory.source.stored import load_stored

STACK_BUNDLE = EXAMPLES / "valid" / "09-hirdir-stack-and-carrier-network.json"
SEEN_AT = NOW - timedelta(minutes=5)


def write_sets(fleet: Fleet, one: Device, shape: str, at: datetime = SEEN_AT,
               outcome: ReadOutcome | None = None) -> None:  # fmt: skip
    """Store the three sets of a simulator shape for a device, as discovery would.

    Args:
        fleet: The stores.
        one: The device as discovery polled it: its address and key mark each read.
        shape: ``stack3``, ``stack_missing``, ``router`` or ``none``.
        at: When the reads began.
        outcome: The outcome of every read; the shape's own when left out.

    Returns:
        None

    Raises:
        None
    """
    with fleet.uow() as uow:
        for found in sets(shape).values():
            read = replace(found.read, device_id=one.id, read_at=at,
                           outcome=outcome or found.read.outcome,
                           poll_address=one.poll_address, hid=one.hid)  # fmt: skip
            values = tuple(replace(v, device_id=one.id, since=at) for v in found.values)
            uow.inventory_values.replace_set(read, values, source="discovery")
        uow.commit()


def report(fleet: Fleet, *rows: dict[str, Any]) -> dict[str, list[dict[str, Any]]]:
    """Write the report of a bundle, with the hardware that the store holds.

    Args:
        fleet: The stores.
        *rows: The devices of the bundle.

    Returns:
        dict[str, list[dict[str, Any]]]: The rows by kind of file.

    Raises:
        None
    """
    seen = fleet.queries().sights().devices
    with fleet.uow() as uow:
        stored = stored_sets(uow, [s.device.id for s in seen], HARDWARE_SETS)
    files = report_files(pulled(doc(devices=list(rows))), "vakr", seen, stored)
    return {file.entity: file.envelope["records"] for file in files}


def joined(fleet: Fleet, form: DeviceForm = DeviceForm.SINGLE) -> Device:
    """Add hirdir's device 1 to vakr, changed ten minutes ago.

    Args:
        fleet: The stores.
        form: Its form.

    Returns:
        Device: The device.

    Raises:
        None
    """
    return fleet.device("r1", hid=UUID(H(1)), poll_address="192.0.2.1",
                        from_source=FromSource(form=form), created_at=NOW - timedelta(hours=1),
                        updated_at=NOW - timedelta(minutes=10))  # fmt: skip


def test_meta018_a_stack_comes_with_its_units_and_its_model() -> None:
    """META-018, E.46 #10, #31: the device and its stack group give vakr's read-only copy.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    found = {d.name: d for d in read_bundle(STACK_BUNDLE.read_bytes()).devices}
    stack = from_source(found["exa-sw-01"], FromSource(), None).hardware
    assert (stack.vendor, stack.pid, stack.type, stack.function) == ("Cisco", PID, "switch",
                                                                     "access")  # fmt: skip
    assert stack.catalog_entry_hid == UUID("0193a8e2-6c1f-7a10-8b2c-3d4e5f000041")
    assert stack.expected_members == 3
    assert [(m.position, m.role, m.serial_number) for m in stack.members] == [
        (1, "master", "FDO0000EXA4"), (2, "member", "FDO0000EXA5")]  # fmt: skip
    router = from_source(found["exa-rtr-01"], FromSource(), None).hardware
    assert (router.pid, router.expected_members, router.members) == ("C8300-1N1S-6T", None, ())


def test_e43_a_field_left_out_keeps_the_copy_and_null_clears_it() -> None:
    """E.43 #4, E.46 #31: every pull rebuilds the copy from what vakr has and what is given.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    unit = DeclaredMember(position=1, serial_number="FOC0000A101")
    had = DeclaredHardware(vendor="Cisco", pid=PID, expected_members=2, members=(unit,))
    said = SourceHardware(
        pid=None, serial_number="FOC0000A101", given=frozenset({"pid", "serial_number"})
    )
    assert declared(said, had) == replace(had, pid=None, serial_number="FOC0000A101")
    one = SourceDevice("d1", None, "r1", hardware=said)
    assert from_source(one, FromSource(hardware=had), None).hardware.vendor == "Cisco"


def test_e46_a_device_that_is_no_stack_has_no_units() -> None:
    """E.46 #32: a form given as single, with no stack group, clears the units on record.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    bundle = pulled(doc(devices=[device(1, "r1", "192.0.2.1")]))
    had = DeclaredHardware(expected_members=2, members=(DeclaredMember(position=1),))
    copy = declared(bundle.devices[0].hardware, had)
    assert (copy.expected_members, copy.members) == (None, ())


def test_cfg016_a_unit_that_breaks_the_format_refuses_the_bundle() -> None:
    """CFG-016, E.43 #2: vakr now takes a stack's units, so it checks them.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    data = json.loads(STACK_BUNDLE.read_text("utf-8"))
    data["device_groups"][0]["members"][1]["position"] = -1
    with pytest.raises(BundleError, match=r"members\[1\]\.position: must be a whole number"):
        read_bundle(json.dumps(data).encode())


def test_e46_a_text_vakr_cannot_store_holds_one_device() -> None:
    """E.46 #31: a unit's text with a control character makes that device wait, not the pull.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    said = SourceHardware(members=(SourceMember(position=1, serial_number="FOC\x07"),),
                          given=frozenset({"members"}))  # fmt: skip
    with pytest.raises(ValidationError):
        declared(said, DeclaredHardware())


def test_e46_the_plan_shows_what_hirdir_changed() -> None:
    """E.46 #33: a change of the declared hardware is an update that the plan shows.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    had = DeclaredHardware(pid="C9300-24P", members=(DeclaredMember(position=1),))
    said = DeclaredHardware(pid=PID, members=(DeclaredMember(position=1, serial_number="X1"),))
    changed = [(name, old, new) for name, old, new in declared_pairs(had, said) if old != new]
    assert changed == [("hirdir's pid", "C9300-24P", PID),
                       ("hirdir's stack members", "1 -", "1 X1")]  # fmt: skip


@pytest.mark.parametrize(("sys_name", "fits"), [
    ("CORE-1.example.net", True),  # the whole name with the FQDN, without regard to case
    ("core-1", True),  # the first label with the host name
    ("core-1.other.example", True),  # the first label still names the host
    ("core-10.example.net", False),
    ("example.net", False),
])  # fmt: skip
def test_meta019_sys_name_at_the_first_match(sys_name: str, *, fits: bool) -> None:
    """META-019, E.43 #8, ADR-038 decision 5: ``sysName`` alone is proposed, as a name is.

    Args:
        sys_name: What the device reported.
        fits: Whether the match is proposed.

    Returns:
        None

    Raises:
        None
    """
    fleet = Fleet()
    own = fleet.device("edge-a", poll_address="192.0.2.50")
    values = (SetValue(own.id, SYSTEM_SET, "sys_name", "0", sys_name, NOW),)
    with fleet.uow() as uow:
        uow.inventory_values.replace_set(SetRead(own.id, SYSTEM_SET, NOW, ReadOutcome.COMPLETE),
                                         values, source="discovery")  # fmt: skip
        uow.commit()
    with fleet.uow() as uow:
        stored = load_stored(uow)
    new = SourceDevice(H(1), H(1), "core-1 east", hostname="core-1", fqdn="core-1.example.net")
    found = devices_that_fit([(new, None)], list(stored.devices.values()), stored.sys_names)
    assert found == ({H(1): {own.id: "sysName"}} if fits else {})


def test_meta019_a_blank_sys_name_matches_nothing() -> None:
    """META-019, DISC-008: a blank ``sysName`` is no name.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    fleet = Fleet()
    own = fleet.device("edge-a", poll_address="192.0.2.50")
    write_sets(fleet, own, "none")
    with fleet.uow() as uow:
        uow.inventory_values.replace_set(
            SetRead(own.id, SYSTEM_SET, NOW, ReadOutcome.COMPLETE),
            (SetValue(own.id, SYSTEM_SET, "sys_name", "0", "", NOW),),
            source="discovery",
        )
        uow.commit()
    with fleet.uow() as uow:
        assert load_stored(uow).sys_names == {}


def test_meta023_an_item_row_gives_the_hardware_seen() -> None:
    """META-023, P-336, E.46 #36: the chassis's maker, PID and serial number, and when.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    fleet = Fleet()
    write_sets(fleet, joined(fleet), "router")
    row = report(fleet, device(1, "r1", "192.0.2.1"))["items"][0]
    assert {k: v for k, v in row.items() if "observed" in k and k != "observed_at"} == {
        "observed_vendor": "Cisco Systems Inc", "observed_pid": ROUTER_PID,
        "observed_serial_number": ROUTER_SERIAL, "hardware_observed_at": stamp(SEEN_AT),
    }  # fmt: skip


@pytest.mark.parametrize(("shape", "positions"), [("stack3", [1, 2, 3]), ("stack_missing", [1, 2])])
def test_meta023_a_stack_row_gives_its_members(shape: str, positions: list[int]) -> None:
    """META-023, P-336, E.46 #37, #38: each member by number; one only provisioned is left out.

    A maker's name that the device left blank is not sent, so hirdir compares the PID alone.

    Args:
        shape: The simulator's stack.
        positions: The switch numbers sent.

    Returns:
        None

    Raises:
        None
    """
    fleet = Fleet()
    write_sets(fleet, joined(fleet, DeviceForm.STACK), shape)
    row = report(fleet, device(1, "r1", "192.0.2.1", form="stack"))["device_groups"][0]
    roles = {1: "master", 2: "standby", 3: "member"}
    assert row["observed_members"] == [
        {"position": n, "serial_number": STACK_SERIALS[n], "pid": PID, "role": roles[n]}
        for n in positions]  # fmt: skip
    assert row["members_observed_at"] == stamp(SEEN_AT)
    assert "observed_pid" not in row


def test_e76_a_name_that_vakr_works_out_is_never_sent() -> None:
    """E.76, E.46 #38, DISC-008: a switch alone that leaves its maker blank sends no vendor.

    vakr shows "Cisco" for it, from its enterprise number.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    fleet = Fleet()
    one = joined(fleet)
    write_sets(fleet, one, "stack3")
    with fleet.uow() as uow:
        stack = uow.inventory_values.sets([one.id], [ENTITY_SET])[one.id][ENTITY_SET]
        alone = [v for v in stack.values if v.row_index in {"1", "1000"}]
        uow.inventory_values.replace_set(stack.read, alone, source="discovery")
        uow.commit()
        sets_now = uow.inventory_values.sets([one.id], HARDWARE_SETS)[one.id]
    assert maker(device_hardware(sets_now), None).name == "Cisco"
    row = report(fleet, device(1, "r1", "192.0.2.1"))["items"][0]
    assert (row["observed_pid"], "observed_vendor" in row) == (PID, False)


def test_e46_a_cluster_row_gives_no_members() -> None:
    """META-023, E.46 #31, #37: hirdir takes members on a stack alone, so a cluster sends none.

    hirdir refuses a cluster's whole row that gives members, with its status. A pair of
    switches that hirdir records as a cluster may show two chassis, and so take the
    stack table.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    fleet = Fleet()
    write_sets(fleet, joined(fleet, DeviceForm.CLUSTER), "stack3")
    row = report(fleet, device(1, "r1", "192.0.2.1", form="cluster"))["device_groups"][0]
    assert row["hid"] == H(1)
    assert not {k for k in row if "member" in k or k.startswith(("observed_pid", "hardware"))}


@pytest.mark.parametrize("why", ["no key", "failed", "never read"])
def test_disc008_hardware_that_does_not_count_is_not_sent(why: str) -> None:
    """DISC-008, E.46 #39: a read made with no hirdir key, or a failed one, says nothing.

    The row still confirms the device, and hirdir keeps what it had.

    Args:
        why: What is wrong with the read.

    Returns:
        None

    Raises:
        None
    """
    fleet = Fleet()
    one = joined(fleet)
    if why == "no key":  # such as one made before vakr had the key
        write_sets(fleet, replace(one, hid=None), "router")
    elif why == "failed":
        write_sets(fleet, one, "router", outcome=ReadOutcome.FAILED)
    row = report(fleet, device(1, "r1", "192.0.2.1"))["items"][0]
    assert not {k for k in row if k.startswith(("observed_vendor", "observed_pid", "hardware"))}


def test_e43_new_hardware_before_the_apply_sends_no_hardware() -> None:
    """E.43 #31, E.46 #39: what vakr saw then is the old hardware, not the new one's.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    fleet = Fleet()
    old = joined(fleet)
    write_sets(fleet, old, "router")
    known = [{"system": "vakr", "status": "registered", "id": str(old.id)}]
    new = device(2, "r1", replaces=[1], registrations=known)
    assert report(fleet, new) == {"items": [{"hid": H(2), "external_id": str(old.id)}]}


@pytest.mark.parametrize(("value", "sent"), [
    ("  FOC0000A101 ", "FOC0000A101"), ("", None), ("x" * 101, None), ("FOC\x00A1", None),
    ("FOC0000A101\u3164", None), ("FOC\u2800A1", None), ("FOC\u034fA1", None),
    ("FOC\ufe0fA1", None), ("FOC\u115fA1", None),
])  # fmt: skip
def test_meta023_a_value_hirdir_would_refuse_is_left_out(value: str, sent: str | None) -> None:
    """META-023, E.46 #40: a value from a device is untrusted; hirdir refuses a whole row.

    Args:
        value: What the device gave, as a serial number.
        sent: What vakr sends.

    Returns:
        None

    Raises:
        None
    """
    assert _text(value, 100) == sent


def test_meta023_a_dry_run_shows_the_hardware() -> None:
    """META-023, E.46 #41: ``--dry-run`` shows in short what each row says of the hardware.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    fleet = Fleet()
    write_sets(fleet, joined(fleet), "router")
    seen = fleet.queries().sights().devices
    with fleet.uow() as uow:
        stored = stored_sets(uow, [s.device.id for s in seen], HARDWARE_SETS)
    files = report_files(pulled(doc(devices=[device(1, "r1", "192.0.2.1")])), "vakr", seen, stored)
    lines = row_lines(files, None, lambda at: at.isoformat())
    assert any(line.endswith(f"seen {ROUTER_PID} {ROUTER_SERIAL}") for line in lines)


def test_e49_a_dry_run_names_a_model_difference() -> None:
    """E.49 #6, E.47 #4: ``--dry-run`` names the model difference that the hardware view lists.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    fleet = Fleet()
    one = joined(fleet)
    write_sets(fleet, one, "router")
    catalog = read_bundle(CATALOG.read_bytes()).catalog
    assert catalog is not None
    other = UUID("0193a8e2-6c1f-7a10-8b2c-3d4e5f000042")  # the example's C9300-24P
    said = DeclaredHardware(vendor="Cisco", pid="C9300-24P", model_name="Catalyst 9300",
                            catalog_entry_hid=other)  # fmt: skip
    hirdirs = replace(one, from_source=replace(one.from_source, hardware=said))
    with fleet.uow() as uow:
        stored = stored_sets(uow, [one.id], HARDWARE_SETS)
    notes = model_notes([hirdirs], stored, ModelIndex(catalog))
    assert notes == [{"device": one.name, "field": "model", "declared": "Catalyst 9300 (C9300-24P)",
                      "observed": f"Catalyst 8300 ({ROUTER_PID})"}]  # fmt: skip
    assert difference_lines(notes) == [
        f"  {one.name}: model differs: hirdir Catalyst 9300 (C9300-24P), "
        f"vakr Catalyst 8300 ({ROUTER_PID})"]  # fmt: skip
    assert model_notes([one], stored, ModelIndex(catalog)) == []  # hirdir names no model
