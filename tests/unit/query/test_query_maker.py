"""The maker's one name on the read side: the view, the command line, the lists (E.76, META-001).

Every place shows the name of ``vakr.domain.maker``. The view and the command line say where
it comes from, with the device's own words where they differ. Two enterprise numbers that
disagree give no name anywhere, and no difference to hirdir.

Dependencies:
    pytest; tests.unit.query.query_testkit, hardware_testkit.

Example:
    $ uv run pytest tests/unit/query/test_query_maker.py
"""

from datetime import UTC, datetime
from uuid import UUID

import pytest

from tests.simulators.snmp.hardware_dataset import ROUTER_PID
from tests.unit.domain.test_observed_hardware import sets
from tests.unit.query.hardware_testkit import store_hardware
from tests.unit.query.query_testkit import Fleet
from vakr.cli.cmd_device_hardware import hardware_lines
from vakr.domain.hardware import DeclaredHardware
from vakr.domain.maker import Maker, MakerSource
from vakr.domain.model_catalog import CatalogEntry, CatalogVendor, ModelCatalog
from vakr.domain.observed_identity import ObservedIdentity, device_hardware
from vakr.domain.set_values import MissingReason
from vakr.domain.source import HIRDIR, FromSource
from vakr.inventory.export_data import load_export
from vakr.query import DeviceListRequest
from vakr.query.hardware import read_hardware
from vakr.query.hardware_history import read_hardware_history
from vakr.query.hardware_memory import CATALOG_UNREAD, observed
from vakr.query.labels import maker_note

OTHER_ID, OTHER_CODE = "1.3.6.1.4.1.32473.1", "1.3.6.1.4.1.32473.9.1"
"""A sysObjectID and a chassis code under the number that IANA keeps for documentation."""


@pytest.mark.parametrize(("made", "said", "note"), [
    (Maker("Cisco", MakerSource.BUILT_IN, True, None), ObservedIdentity(enterprise_number=9),
     "from the SNMP ID, confirmed by the chassis"),
    (Maker("Cisco", MakerSource.CATALOG, True, None),
     ObservedIdentity(vendor="Cisco Systems Inc", enterprise_number=9),
     'from the SNMP ID, confirmed by the chassis; the device says "Cisco Systems Inc"'),
    (Maker("Cisco", MakerSource.CATALOG, False, None),
     ObservedIdentity(vendor=" CISCO ", enterprise_number=9), "from the SNMP ID, not confirmed"),
    (Maker("Cisco", MakerSource.CATALOG, False, None), ObservedIdentity(chassis_number=9),
     "from the chassis ID, not confirmed"),
    (Maker("Example Inc", MakerSource.DEVICE, True, None),
     ObservedIdentity(vendor="Example Inc", enterprise_number=32473),
     "in the device's own words"),
    (Maker("Example Inc", MakerSource.MODEL, False, None), ObservedIdentity(),
     "from its model in the catalog"),
    (Maker(None, None, False, MissingReason.CONFLICT),
     ObservedIdentity(vendor="Example Inc", enterprise_number=9, chassis_number=32473),
     'SNMP ID 9, chassis ID 32473; the device says "Example Inc"'),
    (Maker(None, None, False, MissingReason.BLANK), ObservedIdentity(), None),
])  # fmt: skip
def test_e76_the_note_says_where_the_name_comes_from(
    made: Maker, said: ObservedIdentity, note: str | None
) -> None:
    """E.76: one text for the page and the command line; own words only where they differ.

    Args:
        made: The maker.
        said: What the device says.
        note: The note expected.

    Returns:
        None

    Raises:
        None
    """
    assert maker_note(made, said) == note


def test_e76_every_place_shows_one_name_for_one_maker() -> None:
    """E.76, META-001, META-010: a router and a stack have the same vendor in every place.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    fleet = Fleet()
    for name, shape in (("rtr1", "router"), ("st1", "stack3")):
        store_hardware(fleet.uow, fleet.device(name).id, shape)
    rows = fleet.queries().device_list(DeviceListRequest()).rows
    assert [r.observed_vendor.text for r in rows if r.observed_vendor] == ["Cisco", "Cisco"]
    with fleet.uow() as uow:
        listed = load_export(uow, "all").observed.values()
    assert [d["observed_vendor"] for d in listed] == ["Cisco", "Cisco"]
    views = [read_hardware(fleet.uow, name) for name in ("rtr1", "st1")]
    assert [v.maker.name for v in views if v] == ["Cisco", "Cisco"]
    assert [v.identity.vendor for v in views if v] == ["Cisco Systems Inc", None]  # its own words
    lines = [line for v in views if v for line in hardware_lines(v) if line.startswith("Vendor")]
    note = "from the SNMP ID, confirmed by the chassis"
    assert lines == [
        f'Vendor: Cisco (declared: —), {note}; the device says "Cisco Systems Inc"',
        f"Vendor: Cisco (declared: —), {note}"]  # fmt: skip


def test_e76_two_numbers_that_disagree_show_no_name_and_no_difference() -> None:
    """E.76, DISC-008, invariant 1: both numbers are shown, and hirdir's vendor is not compared.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    fleet = Fleet()
    with fleet.uow() as uow:
        uow.model_catalog.replace(ModelCatalog((CatalogVendor(UUID(int=1), "Cisco", (), 9),), ()))
        uow.commit()
    said = FromSource("rtr1", hardware=DeclaredHardware(vendor="Example Networks"))
    device = fleet.device("rtr1", managed_by=HIRDIR, from_source=said)
    store_hardware(fleet.uow, device.id, "router")
    before = read_hardware(fleet.uow, "rtr1")
    assert before is not None
    assert [d.field for d in before.differences] == ["vendor"]
    store_hardware(fleet.uow, device.id, "router", at=datetime(2026, 12, 2, tzinfo=UTC),
                   swap={("vendor_type", "1"): OTHER_CODE})  # fmt: skip
    view = read_hardware(fleet.uow, "rtr1")
    assert view is not None
    assert (view.maker.name, view.maker.source, view.maker.confirmed) == (None, None, False)
    assert view.maker.reasons == {"name": MissingReason.CONFLICT}
    assert (view.identity.enterprise_number, view.identity.chassis_number) == (9, 32473)
    assert view.differences == ()
    assert ("Vendor: — (two maker IDs) (hirdir: Example Networks), SNMP ID 9, chassis ID 32473; "
            'the device says "Cisco Systems Inc"') in hardware_lines(view)  # fmt: skip
    row = fleet.queries().device_list(DeviceListRequest()).rows[0]
    assert row.observed_vendor is not None
    assert (row.observed_vendor.value, row.observed_vendor.reason) == (None, "two maker IDs")
    with fleet.uow() as uow:
        assert load_export(uow, "all").observed[device.id]["observed_vendor"] is None


@pytest.mark.parametrize(("words", "object_id", "code", "number", "fields"), [
    ("Acme", OTHER_ID, OTHER_CODE, 9, []),
    ("", OTHER_ID, OTHER_CODE, 9, []),
    ("", None, None, 9, ["vendor"]),
    ("", OTHER_ID, OTHER_CODE, None, ["vendor"]),
])  # fmt: skip
def test_e76_a_models_vendor_with_another_number_is_not_compared(
    words: str, object_id: str | None, code: str | None, number: int | None, fields: list[str]
) -> None:
    """E.76, E.47 #4, invariant 1: the PID alone is a guess against the device's own number.

    Args:
        words: The device's ``entPhysicalMfgName``.
        object_id: Its ``sysObjectID``; ``None`` for one not read.
        code: Its chassis' ``entPhysicalVendorType``.
        number: The enterprise number of the vendor whose model has the device's PID.
        fields: The fields that differ from hirdir's, which names "Acme".

    Returns:
        None

    Raises:
        None
    """
    fleet = Fleet()
    vendor = CatalogVendor(UUID(int=1), "Example Networks", (), number)
    with fleet.uow() as uow:
        uow.model_catalog.replace(
            ModelCatalog((vendor,), (CatalogEntry(UUID(int=11), vendor.hid, ROUTER_PID),))
        )
        uow.commit()
    said = FromSource("rtr1", hardware=DeclaredHardware(vendor="Acme"))
    device = fleet.device("rtr1", managed_by=HIRDIR, from_source=said)
    store_hardware(fleet.uow, device.id, "router", swap={
        ("mfg_name", "1"): words, ("sys_object_id", "0"): object_id,
        ("vendor_type", "1"): code})  # fmt: skip
    view = read_hardware(fleet.uow, "rtr1")
    assert view is not None
    assert view.model.pid == ROUTER_PID  # the model is recognized in each case
    assert [d.field for d in view.differences] == fields


def test_e76_without_a_copy_of_the_catalog_the_list_says_so() -> None:
    """E.76, E.49 #4: the built-in name stands; another number waits, and a conflict is said.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    assert observed(device_hardware(sets("stack3")), None).cells["observed_vendor"].text == "Cisco"
    fleet = Fleet()
    device = fleet.device("sw1")
    store_hardware(fleet.uow, device.id, "stack3", swap={
        ("sys_object_id", "0"): OTHER_ID, ("vendor_type", "1000"): OTHER_CODE})  # fmt: skip
    with fleet.uow() as uow:
        seen = device_hardware(uow.inventory_values.sets([device.id])[device.id])
    assert observed(seen, None).cells["observed_vendor"].reason == CATALOG_UNREAD
    with fleet.uow() as uow:
        uow.model_catalog.replace(
            ModelCatalog((CatalogVendor(UUID(int=1), "Example", (), 32473),), ())
        )
        uow.commit()
    row = fleet.queries().device_list(DeviceListRequest()).rows[0]
    assert row.observed_vendor is not None
    assert row.observed_vendor.text == "Example"
    assert observed(device_hardware({}), None).cells["observed_vendor"].reason == "not read yet"
    other = fleet.device("sw2")
    store_hardware(fleet.uow, other.id, "stack3", swap={("vendor_type", "1000"): OTHER_CODE})
    with fleet.uow() as uow:
        clash = device_hardware(uow.inventory_values.sets([other.id])[other.id])
    assert observed(clash, None).cells["observed_vendor"].reason == "two maker IDs"


def test_e76_an_unknown_code_is_a_missing_value_with_its_reason() -> None:
    """E.76, DISC-008, RFC 6933: ``0.0`` is "not known": null and blank, never a value.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    fleet = Fleet()
    store_hardware(fleet.uow, fleet.device("rtr1").id, "router", swap={("vendor_type", "1"): "0.0"})
    view = read_hardware(fleet.uow, "rtr1")
    assert view is not None
    entry = view.entries[0]
    assert (entry.vendor_type, entry.reasons) == (None, {"vendor_type": MissingReason.BLANK})
    assert (view.maker.name, view.maker.confirmed) == ("Cisco", False)


def test_e76_the_first_read_with_the_makers_code_adds_one_line_a_row() -> None:
    """E.76, E.46 #8: after the update each chassis, and a stack's own row, has one change.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    fleet = Fleet()
    device = fleet.device("st1")
    codes = [("vendor_type", row) for row in ("1", "1000", "2000", "3000")]
    store_hardware(fleet.uow, device.id, "stack3", swap=dict.fromkeys(codes))
    old = read_hardware(fleet.uow, "st1")
    assert old is not None
    assert (old.maker.name, old.maker.confirmed) == ("Cisco", False)  # until the next discovery
    assert old.identity.reasons["chassis_number"] is MissingReason.NOT_FOUND
    store_hardware(fleet.uow, device.id, "stack3", at=datetime(2026, 12, 2, tzinfo=UTC))
    history = read_hardware_history(fleet.uow, "st1")
    assert history is not None
    assert sorted((c.object_name, c.row_index) for c in history.changes) == codes
    assert {c.old_value for c in history.changes} == {None}
