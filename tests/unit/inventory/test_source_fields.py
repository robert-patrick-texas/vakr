"""Who may change a record that hirdir manages, through every way in (META-020, META-021, CFG-020).

hirdir decides a list of fields of a region, a site and a device, and the
circuit of an interface. The others stay vakr's own. These tests drive the
editors that the API, the command line and the web UI share, an import,
and ``inventory.toml`` (blueprint E.43). Addresses are documentation addresses.

Dependencies:
    pytest; vakr.inventory.edits; tests.unit.query.query_testkit.

Example:
    $ uv run pytest tests/unit/inventory/test_source_fields.py
"""

from dataclasses import replace
from typing import Any
from uuid import uuid7

import pytest

from tests.contract import contract_samples as samples
from tests.unit.inventory.bulk_fixtures import CLOCK, plan_of, seeded, toml_doc
from tests.unit.inventory.inventory_fixtures import SAMPLE_INVENTORY
from tests.unit.query.query_testkit import Fleet
from vakr.config.loader import EffectiveConfig
from vakr.domain.decides import DECIDED, KEPT, permitted
from vakr.domain.enums import AdminState, DeviceForm, InterestClass
from vakr.domain.interfaces import Interface, InterfaceAnnotation
from vakr.domain.inventory import Device, Site
from vakr.domain.ownership import API_MANAGED
from vakr.domain.regions import Region
from vakr.domain.source import HIRDIR, FromSource, stricter
from vakr.inventory.apply import apply_inventory
from vakr.inventory.claim import ClaimError, claim_interface
from vakr.inventory.decided import SOURCE_DECIDES
from vakr.inventory.edits.annotations import AnnotationEditor
from vakr.inventory.edits.device_bulk import DeviceBulkEditor
from vakr.inventory.edits.devices import DeviceEditor
from vakr.inventory.edits.ownership import FileManagedError
from vakr.inventory.edits.regions import RegionEditor
from vakr.inventory.edits.sites import SiteEditor
from vakr.inventory.errors import InventoryError
from vakr.inventory.export_csv import export_csv
from vakr.inventory.export_data import load_export
from vakr.inventory.export_render import export_toml
from vakr.inventory.import_apply import apply_import
from vakr.inventory.import_file import parse_import
from vakr.inventory.model import FILE_OWNER
from vakr.inventory.reads import device_interfaces
from vakr.inventory.upstream import AddedElsewhereError, Upstream, upstream_of
from vakr.inventory.validate import Checks, name_warnings

CHECKS = Checks(frozenset({"network-v2c"}))
HIRDIRS = Upstream("https://hirdir.example.net")
CIRCUIT = InterfaceAnnotation(
    is_wan_circuit=True, carrier="Example ISP", carrier_circuit_id="CKT-1",
    circuit_type="Satellite", port_bps=10**9, down_bps=10**8, up_bps=10**7, circuit_hid=uuid7(),
)  # fmt: skip
"""A circuit of hirdir's, of a type that the team added to hirdir's list."""


def from_hirdir(fleet: Fleet, name: str = "edge1", **overrides: Any) -> Device:
    """Store a device that hirdir manages.

    Args:
        fleet: The stores.
        name: The device's name.
        **overrides: Field values to replace.

    Returns:
        Device: The device.

    Raises:
        None
    """
    base: dict[str, Any] = {"managed_by": HIRDIR, "hid": uuid7(), "credential_ref": "network-v2c"}
    return fleet.device(name, **base | overrides)


def test_meta021_the_stricter_state_counts() -> None:
    """META-021: either side can stop a device, and neither undoes the other's stop.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    order = [AdminState.ENABLED, AdminState.MAINTENANCE, AdminState.DISABLED, AdminState.RETIRED]
    for n, own in enumerate(order):
        assert stricter(own, None) is own
        for m, said in enumerate(order):
            assert stricter(own, said) is order[max(n, m)]


@pytest.mark.parametrize(
    ("change", "refused"),
    [
        ({"name": "edge2"}, ("name",)),
        ({"address": "192.0.2.77"}, ("address",)),
        ({"site": None}, ("site",)),
        ({"name": "edge2", "comment": "x", "site": None}, ("name", "site")),
    ],
)
def test_cfg020_a_device_refuses_what_hirdir_decides(
    change: dict[str, Any], refused: tuple[str, ...]
) -> None:
    """CFG-020, META-020: the refusal names hirdir and those fields alone; nothing is saved.

    Args:
        change: The edit.
        refused: The fields named.

    Returns:
        None

    Raises:
        None
    """
    fleet = Fleet()
    device = from_hirdir(fleet, site_id=fleet.site("dal1", "DAL1").id)
    page = f"https://hirdir.example.net/items/{device.hid}"
    editor = DeviceEditor(fleet.uow, fleet.clock, lambda: CHECKS, HIRDIRS)
    with pytest.raises(
        FileManagedError, match=f"edge1: hirdir decides .*there, at {page} "
    ) as info:
        editor.update(device.id, change, version=None, actor="alice")
    assert (info.value.fields, info.value.source) == (refused, "hirdir")
    found = editor.get(device.id)
    assert found is not None
    assert found.stored.device == device


def test_cfg020_a_device_takes_what_is_vakrs_own() -> None:
    """CFG-020, E.43: an admin sets the credential, tags, intervals, comment and vakr's state.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    fleet = Fleet()
    said = FromSource(hostname="edge1", admin_state=AdminState.MAINTENANCE)
    device = from_hirdir(fleet, from_source=said)
    editor = DeviceEditor(fleet.uow, fleet.clock, lambda: CHECKS)
    change = {"credential": None, "tags": ["lab"], "interval": "2m", "comment": "Watch it.",
              "admin_state": "disabled", "name": "edge1"}  # fmt: skip
    done = editor.update(device.id, change, version=1, actor="alice")
    now = done.stored.device
    assert (now.own_admin_state, now.admin_state) == (AdminState.DISABLED, AdminState.DISABLED)
    assert (now.hid, now.from_source, now.poll_interval_s) == (device.hid, said, 120)
    back = editor.update(device.id, {"admin_state": "enabled"}, version=2, actor="alice")
    assert back.stored.device.own_admin_state is AdminState.ENABLED
    assert back.stored.device.admin_state is AdminState.MAINTENANCE  # hirdir still says so
    assert [(w.path, w.reason) for w in back.warnings if w.path == "admin_state"] == [
        ("admin_state", "saved, but the device stays maintenance, as hirdir says")]  # fmt: skip


def test_e45_maintenance_on_a_ping_device_says_the_mark_holds() -> None:
    """META-021, E.45 #1: hirdir says Ping; vakr's Maintenance still gives the mark.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    fleet = Fleet()
    said = FromSource(hostname="edge1", admin_state=AdminState.PING)
    device = from_hirdir(fleet, from_source=said)
    editor = DeviceEditor(fleet.uow, fleet.clock, lambda: CHECKS)
    done = editor.update(device.id, {"admin_state": "maintenance"}, version=1, actor="alice")
    now = done.stored.device
    assert (now.admin_state, now.in_maintenance) == (AdminState.PING, True)
    mark = "saved: it has the Maintenance mark, but the device stays ping, as hirdir says"
    assert [w.reason for w in done.warnings if w.path == "admin_state"] == [mark]


def test_cfg020_a_device_of_hirdir_is_neither_retired_nor_moved_in_vakr() -> None:
    """CFG-020, META-009: alone or in bulk, one such device refuses the whole change.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    fleet = Fleet()
    fleet.site("dal1", "DAL1")
    theirs = from_hirdir(fleet)
    mine = fleet.device("lab1", poll_address="192.0.2.50", credential_ref="network-v2c")
    page = f"there, at https://hirdir.example.net/items/{theirs.hid}"
    with pytest.raises(FileManagedError, match=page):
        DeviceEditor(fleet.uow, fleet.clock, lambda: CHECKS, HIRDIRS).retire(
            theirs.id, version=None, actor="alice")  # fmt: skip
    bulk = DeviceBulkEditor(fleet.uow, fleet.clock, lambda: CHECKS, HIRDIRS)
    with pytest.raises(FileManagedError, match=page) as info:
        bulk.move([mine.id, theirs.id], "dal1", actor="alice")
    assert info.value.fields == ("devices[1]",)
    with pytest.raises(FileManagedError, match=page):
        bulk.retire([mine.id, theirs.id], actor="alice")


def test_cfg020_a_site_and_a_region_keep_only_the_description_open() -> None:
    """CFG-020, E.43: the name, code, place, time zone and end of each are hirdir's.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    fleet = Fleet()
    region = fleet.add("regions", samples.region("Americas", managed_by=HIRDIR, hid=uuid7()))
    site = fleet.add("sites", samples.site("Alpha", code="exa", region_id=region.id,
                                           managed_by=HIRDIR, hid=uuid7()))  # fmt: skip
    regions, sites = RegionEditor(fleet.uow, fleet.clock), SiteEditor(fleet.uow, fleet.clock)
    for change in ({"name": "x"}, {"code": "x"}, {"region": None}, {"time_zone": "Etc/UTC"},
                   {"retired": True}):  # fmt: skip
        with pytest.raises(FileManagedError) as info:
            sites.update(site.id, change, version=None, actor="alice")
        assert info.value.fields == tuple(change)
    fleet.add("regions", samples.region("Europe"))
    for change in ({"name": "x"}, {"code": "x"}, {"parent": "Europe"}, {"retired": True}):
        with pytest.raises(FileManagedError) as info:
            regions.update(region.id, change, version=None, actor="alice")
        assert info.value.fields == tuple(change)
    note = {"description": "By the river."}
    assert sites.update(site.id, note, version=None, actor="alice").site.hid == site.hid
    assert regions.update(region.id, note, version=None, actor="alice").region.hid == region.hid


def test_cfg020_a_circuit_of_hirdir_is_closed_and_the_rest_is_open() -> None:
    """CFG-020, E.43 #26, #27: a tier can be set beside a type that nobody can pick in vakr.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    fleet = Fleet()
    port = fleet.interface(fleet.device("edge1"), "Gi0/0/0", annotation=CIRCUIT)
    editor = AnnotationEditor(fleet.uow, fleet.clock)
    done = editor.annotate(port.id, {"interest": "high", "comment": "Main."}, version=None,
                           actor="alice")  # fmt: skip
    want = replace(CIRCUIT, interest=InterestClass.HIGH)
    assert done.interface.annotation == want
    for change, field in (({"carrier": "Other"}, "carrier"), ({"up_mbps": 5}, "up_mbps"),
                          ({"wan_circuit": False}, "wan_circuit"),
                          ({"circuit_type": None}, "circuit_type")):  # fmt: skip
        with pytest.raises(FileManagedError, match="hirdir decides its circuit") as info:
            editor.annotate(port.id, change, version=None, actor="alice")
        assert info.value.fields == (field,)
    same = editor.annotate(port.id, {"carrier": "Example ISP"}, version=None, actor="alice")
    assert same.changes == ()  # a form may send every field (E.37 #3)


def give_circuit(store: Any, device: Device, name: str) -> Interface:
    """Put hirdir's circuit on a stored interface, as a pull will.

    Args:
        store: The seeded inventory.
        device: The interface's device.
        name: The interface's name.

    Returns:
        Interface: The interface.

    Raises:
        None
    """
    with store.factory() as uow:
        port = next(i for i in device_interfaces(uow, device.id) if i.if_name == name)
        note = replace(CIRCUIT, interest=port.annotation.interest, sticky=port.annotation.sticky,
                       capacity_override_bps=port.annotation.capacity_override_bps,
                       display_rank=port.annotation.display_rank,
                       public_dashboard=port.annotation.public_dashboard)  # fmt: skip
        port = uow.interfaces.update(replace(port, annotation=note), writer=HIRDIR)
        uow.commit()
    return port


def test_cfg020_an_import_changes_only_what_is_open() -> None:
    """CFG-020, CONF-008: a row of a hirdir device or circuit is refused by its first closed field.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    store = seeded()
    with store.factory() as uow:
        uow.devices.add(samples.device("hub1", poll_address="192.0.2.91", managed_by=HIRDIR,
                                       hid=uuid7(), credential_ref="network-v2c"))  # fmt: skip
        uow.commit()
    port = give_circuit(store, store.core9, "Te1/0/1")

    def run(text: str) -> None:
        """Import a CSV file.

        Args:
            text: Its text.

        Returns:
            None

        Raises:
            InventoryError: If the import is refused.
        """
        imp = parse_import(text.encode(), "rows.csv", None, None)
        apply_import(store.factory, imp, CHECKS, "cli:netops", CLOCK)

    run("name,address,comment\nhub1,192.0.2.91,Watch it.\n")
    with pytest.raises(InventoryError, match=r"column address.*in hirdir, not by import"):
        run("name,address,comment\nhub1,192.0.2.92,x\n")
    run("device,ifname,interest,carrier\ncore9,Te1/0/1,high,Example ISP\n")
    with pytest.raises(InventoryError, match=r"column up_mbps.*hirdir decides the circuit"):
        run("device,ifname,interest,up_mbps\ncore9,Te1/0/1,high,20\n")
    with store.factory() as uow:
        now = uow.interfaces.get(port.id)
        hub = uow.devices.get_by_name("hub1")
    assert now is not None
    assert now.annotation == replace(port.annotation, interest=InterestClass.HIGH)
    assert hub is not None
    assert (hub.comment, hub.managed_by) == ("Watch it.", HIRDIR)


def test_cfg020_a_file_keeps_the_circuit_and_may_not_contradict_it() -> None:
    """CFG-020, E.43 #20: a claimed interface keeps hirdir's circuit when its entry says less.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    head = ('[[devices]]\nname = "edge9"\naddress = "192.0.2.99"\ncredential = "network-v2c"\n'
            '[[interface_annotations]]\ndevice = "edge9"\nifname = "Gi0/0/0"\n')  # fmt: skip
    fleet = Fleet()
    device = fleet.device("edge9", poll_address="192.0.2.99", managed_by=FILE_OWNER,
                          credential_ref="network-v2c")  # fmt: skip
    port = fleet.interface(device, "Gi0/0/0", annotation=CIRCUIT, managed_by=FILE_OWNER)

    def run(text: str) -> None:
        """Apply a file.

        Args:
            text: Its text.

        Returns:
            None

        Raises:
            InventoryError: If the file is refused.
        """
        apply_inventory(fleet.uow, toml_doc(text), CHECKS, "cli:netops", CLOCK)

    run(head + 'interest = "high"\ncarrier = "Example ISP"\n')
    with pytest.raises(InventoryError, match=r"down_mbps: hirdir decides the circuit of edge9"):
        run(head + 'interest = "high"\ndown_mbps = 20\n')
    with pytest.raises(InventoryError, match=r"circuit_type: expected one of: internet"):
        run(head + 'interest = "high"\ncircuit_type = "Radio"\n')
    odd = toml_doc(head + 'interest = "high"\ncircuit_type = "Radio"\n')
    assert [w.path for w in name_warnings(odd)] == ["interface_annotations[0].circuit_type"]
    with fleet.uow() as uow:
        kept = uow.interfaces.get(port.id)
    assert kept is not None
    assert kept.annotation == replace(CIRCUIT, interest=InterestClass.HIGH)
    run(head.split("[[interface_annotations]]", maxsplit=1)[0])  # the entry leaves the file
    with fleet.uow() as uow:
        released = uow.interfaces.get(port.id)
    assert released is not None
    assert (released.annotation, released.managed_by) == (CIRCUIT, API_MANAGED)


def test_cfg020_a_claim_may_not_contradict_the_circuit() -> None:
    """CFG-020, E.43 #20: the command names the lines to take out, and claims nothing.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    store = seeded()
    give_circuit(store, store.edge, "Gi0/0/2")
    text = SAMPLE_INVENTORY + (
        '\n[[interface_annotations]]\ndevice = "edge1.example.net"\nifname = "Gi0/0/2"\n'
        'sticky = true\ncarrier = "Other"\ndown_mbps = 100\nup_mbps = 1\n')  # fmt: skip
    with pytest.raises(ClaimError, match="take carrier, up_mbps out of the entry"):
        claim_interface(store.factory, toml_doc(text), "edge1.example.net", "Gi0/0/2",
                        "cli:netops", CLOCK)  # fmt: skip


def exports(store: Any, owner: str = "all") -> dict[str, str]:
    """Export the annotations, and the whole inventory, in both formats.

    Args:
        store: The seeded inventory.
        owner: The ``--owner`` filter.

    Returns:
        dict[str, str]: The text by file name.

    Raises:
        None
    """
    with store.factory() as uow:
        found = load_export(uow, owner)
    return {"all.toml": export_toml(found, None), "notes.csv": export_csv(found, "annotations")}


def test_meta010_an_export_with_hirdirs_own_type_is_no_change() -> None:
    """META-010, E.43 #27: a type that a team added goes out and comes in, with the key or without.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    store = seeded()
    port = give_circuit(store, store.core9, "Te1/0/1")
    for _ in range(2):
        for name, text in exports(store).items():
            assert "Satellite" in text
            assert plan_of(store.factory, text.encode(), name).changes == ()
        with store.factory() as uow:  # as after `adopt`: hirdir's key goes, its words stay
            now = uow.interfaces.get(port.id)
            assert now is not None
            note = replace(now.annotation, circuit_hid=None, carrier_hid=None)
            uow.interfaces.update(replace(now, annotation=note), writer=HIRDIR)
            uow.commit()
    text = "device,ifname,circuit_type\ncore9,Te1/0/1,Radio\n"
    with pytest.raises(InventoryError, match=r"column circuit_type: expected one of: internet"):
        plan_of(store.factory, text.encode(), "notes.csv")


def test_meta010_an_export_of_the_file_leaves_hirdirs_records_out() -> None:
    """META-010, E.43 #20: ``--owner file`` is a valid ``inventory.toml``, which can't hold them.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    store = seeded()
    with store.factory() as uow:
        uow.regions.add(samples.region("Americas", managed_by=HIRDIR, hid=uuid7()))
        uow.devices.add(samples.device("hub1", poll_address="192.0.2.91", managed_by=HIRDIR,
                                       hid=uuid7(), credential_ref="network-v2c"))  # fmt: skip
        uow.commit()
    assert "hub1" in exports(store)["all.toml"]
    for owner in ("file", "api"):
        text = exports(store, owner)["all.toml"]
        assert "hub1" not in text
        assert "Americas" not in text
    inv = toml_doc(exports(store, "file")["all.toml"])
    assert apply_inventory(store.factory, inv, CHECKS, "cli:netops", CLOCK)[0].changes == ()


def test_cfg020_only_hirdir_ends_its_device_in_an_import_too() -> None:
    """CFG-020, META-009: the dry run refuses it, as the write would; a lesser state is taken.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    store = seeded()
    said = FromSource(admin_state=AdminState.DISABLED)
    with store.factory() as uow:
        hub = uow.devices.add(samples.device(
            "hub1", poll_address="192.0.2.91", managed_by=HIRDIR, hid=uuid7(), from_source=said,
            credential_ref="network-v2c", own_admin_state=AdminState.DISABLED))  # fmt: skip
        uow.commit()
    with pytest.raises(InventoryError, match=r"column admin_state: .* in hirdir, not by import"):
        plan_of(store.factory, b"name,address,admin_state\nhub1,192.0.2.91,retired\n", "d.csv")
    editor = DeviceEditor(store.factory, CLOCK, lambda: CHECKS)
    with pytest.raises(FileManagedError) as info:
        editor.update(hub.id, {"admin_state": "retired"}, version=None, actor="alice")
    assert info.value.fields == ("retired",)
    imp = parse_import(b"name,address,admin_state\nhub1,192.0.2.91,enabled\n", "d.csv", None, None)
    _, found = apply_import(store.factory, imp, CHECKS, "cli:netops", CLOCK)
    assert [i.reason for i in found.warnings] == [
        "saved, but the device stays disabled, as hirdir says"]  # fmt: skip


def test_meta021_a_device_that_hirdir_ended_frees_its_address() -> None:
    """META-021: its open fields can still change once another device has the address.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    fleet = Fleet()
    said = FromSource(admin_state=AdminState.RETIRED)
    old = from_hirdir(fleet, "old1", poll_address="192.0.2.60", from_source=said)
    fleet.device("new1", poll_address="192.0.2.60")
    editor = DeviceEditor(fleet.uow, fleet.clock, lambda: CHECKS)
    done = editor.update(old.id, {"comment": "Sold."}, version=None, actor="alice")
    assert done.stored.device.comment == "Sold."


def test_cfg020_both_lists_of_closed_fields_agree() -> None:
    """CFG-020: the stores and the editors close the same fields, in their own words.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    words = {"poll_address": "address", "site_id": "site", "region_id": "region",
             "parent_id": "parent"}  # fmt: skip
    for kind, entity in ((Region, "region"), (Site, "site"), (Device, "device")):
        typed = {words.get(f, f) for f in DECIDED[kind] - KEPT[kind]}
        assert typed | {"retired"} == SOURCE_DECIDES[entity]
    tag = samples.tag("x", managed_by=HIRDIR)
    assert permitted(tag, tag, API_MANAGED)  # a kind that hirdir decides nothing of


def test_conf008_a_file_cannot_take_over_a_device_of_hirdir() -> None:
    """CONF-008, E.43 #16: the entry is refused, and the message says to take it out.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    fleet = Fleet()
    from_hirdir(fleet, poll_address="192.0.2.99")
    text = '[[devices]]\nname = "edge1"\naddress = "192.0.2.99"\ncredential = "network-v2c"\n'
    with pytest.raises(InventoryError, match="remove the entry from the file"):
        apply_inventory(fleet.uow, toml_doc(text), CHECKS, "cli:netops", CLOCK)


def test_cfg020_a_refusal_says_what_a_person_can_do() -> None:
    """META-020, E.43 #20, #23, #33: the record's page in hirdir, or ``adopt`` once vakr left it.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    fleet = Fleet()
    stack = from_hirdir(fleet, from_source=FromSource(form=DeviceForm.STACK))
    region = fleet.add("regions", samples.region("Americas", managed_by=HIRDIR, hid=uuid7()))
    site = fleet.add("sites", samples.site("Alpha", managed_by=HIRDIR, hid=uuid7()))
    port = fleet.interface(stack, "Gi0/0/0", annotation=CIRCUIT)
    at = "https://hirdir.example.net"
    for source, says in (
        (Upstream(at), (f"there, at {at}/groups/{stack.hid} (META-020)",
                        f"there, at {at}/geography/region/{region.hid} (META-020)",
                        f"there, at {at}/geography/site/{site.hid} (META-020)",
                        f"decides its circuit, so change it there, at {at}/circuits/")),
        (Upstream(), ("so change it there (META-020)",) * 4),
        (None, ("vakr doesn't follow hirdir any more: run `vakr inventory adopt` first",) * 4),
    ):  # fmt: skip
        refusals = []
        edits = (
            (DeviceEditor(fleet.uow, fleet.clock, lambda: CHECKS, source).update, stack.id),
            (RegionEditor(fleet.uow, fleet.clock, source).update, region.id),
            (SiteEditor(fleet.uow, fleet.clock, source).update, site.id),
        )
        for update, key in edits:
            with pytest.raises(FileManagedError) as info:
                update(key, {"name": "Other"}, version=None, actor="alice")  # ty: ignore[invalid-argument-type]
            refusals.append(str(info.value))
        with pytest.raises(FileManagedError) as info:
            AnnotationEditor(fleet.uow, fleet.clock, source).annotate(
                port.id, {"carrier": "Other"}, version=None, actor="alice")  # fmt: skip
        refusals.append(str(info.value))
        assert [part in said for said, part in zip(refusals, says, strict=True)] == [True] * 4


def test_e43_with_a_source_nothing_else_adds_a_record() -> None:
    """E.43 #16, META-020: the editors, an import and ``inventory.toml`` add no device and place.

    What vakr has already can still be changed, and a retired record can be restored.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    fleet = Fleet()
    devices = DeviceEditor(fleet.uow, fleet.clock, lambda: CHECKS, HIRDIRS)
    sites, regions = (kind(fleet.uow, fleet.clock, HIRDIRS) for kind in (SiteEditor, RegionEditor))
    for create, fields, what in (
        (devices.create, {"name": "x", "address": "192.0.2.9"}, "devices: tick vakr's box on it"),
        (sites.create, {"name": "x"}, "sites, and a site comes with its first device: tick"),
        (regions.create, {"name": "x"}, "regions, and a region comes with its first device: tick"),
    ):
        with pytest.raises(AddedElsewhereError, match=f"hirdir adds the {what}"):
            create(fields, actor="alice")
    mine = fleet.device("lab1", poll_address="192.0.2.50",
                        own_admin_state=AdminState.RETIRED)  # fmt: skip
    back = devices.update(mine.id, {"admin_state": "enabled"}, version=None, actor="alice")
    assert back.stored.device.admin_state is AdminState.ENABLED


def test_e43_with_a_source_a_file_adds_no_record() -> None:
    """E.43 #16: each new entry of a file or an import is named, and the others still count.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    store, joined = seeded().factory, replace(CHECKS, upstream=HIRDIRS)
    edited = toml_doc(SAMPLE_INVENTORY.replace('interval = "120s"', 'interval = "180s"'))
    for changes in (1, 0):
        plan, _ = apply_inventory(store, edited, joined, "cli:netops", CLOCK)
        assert len(plan.changes) == changes
    new = (
        f'[[regions]]\nname = "EMEA"\nuuid = "{uuid7()}"\n'
        f'[[sites]]\nname = "fra1"\nregion = "EMEA"\nuuid = "{uuid7()}"\n'
        '[[devices]]\nname = "r9"\naddress = "192.0.2.99"\nsite = "fra1"\n'
        'credential = "network-v2c"\n'
    )
    with pytest.raises(InventoryError) as info:
        apply_inventory(store, toml_doc(SAMPLE_INVENTORY + new), joined, "cli:netops", CLOCK)
    assert [(i.path, i.reason.split(":")[0]) for i in info.value.issues] == [
        ("regions[0].name", "hirdir adds the regions, and a region comes with its first device"),
        ("sites[1].name", "hirdir adds the sites, and a site comes with its first device"),
        ("devices[2].name", "hirdir adds the devices"),
    ]
    rows = parse_import(f"config_version = 5\n{new}".encode(), "bulk.toml", None, None)
    with pytest.raises(InventoryError) as info:
        apply_import(store, rows, joined, "cli:netops", CLOCK)
    assert sorted(i.path for i in info.value.issues) == [
        "devices[0].name", "regions[0].name", "sites[0].name"]  # fmt: skip
    table = b"name,address\nr9,192.0.2.99\nsw1.example.net,192.0.2.21\n"
    with pytest.raises(InventoryError) as info:
        apply_import(store, parse_import(table, "d.csv", None, None), joined, "cli:x", CLOCK)
    assert not any("sw1" in i.reason for i in info.value.issues)
    assert "tick vakr's box on it in hirdir" in str(info.value)


def test_meta020_the_configuration_says_who_adds_records() -> None:
    """META-020, E.43 #23: no source, a source without an address, and an address with a slash.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    assert upstream_of(EffectiveConfig({"inventory": {"source": {"address": "https://h"}}})) is None
    alone = upstream_of(EffectiveConfig({"inventory": {"source": {"kind": "hirdir"}}}))
    assert alone is not None
    assert (alone.pages, alone.page(samples.site("Alpha", hid=uuid7()))) == ({}, None)
    given = {"kind": "hirdir", "address": "https://h.example.net/hirdir/"}
    linked = upstream_of(EffectiveConfig({"inventory": {"source": given}}))
    assert linked is not None
    assert linked.pages["circuit"] == "https://h.example.net/hirdir/circuits/"
    assert {f.value for f in DeviceForm} <= linked.pages.keys()
    ends = {form: linked.pages[form].rsplit("/", 2)[1] for form in DeviceForm}
    assert ends == {"single": "items", "cluster_member": "items",
                    "stack": "groups", "cluster": "groups"}  # fmt: skip
    assert linked.page(samples.site("Alpha")) is None  # no key in hirdir, so no page there
