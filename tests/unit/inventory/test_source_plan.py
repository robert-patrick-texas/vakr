"""What hirdir says, and what vakr does: each row of the first table of E.43 (CFG-018).

A bundle is applied to a store, and the store is compared with what the row
says. ``World.apply`` proves each time that a second apply of the same bundle
changes nothing (META-018).

Dependencies:
    pytest; tests.unit.inventory.source_worlds; vakr.inventory.source.

Example:
    $ uv run pytest tests/unit/inventory/test_source_plan.py
"""

from dataclasses import replace
from typing import Any
from uuid import UUID, uuid7

import pytest

from tests.contract import contract_samples as samples
from tests.unit.inventory.source_bundles import GONE, NEW, OLD, STACK, dotted
from tests.unit.inventory.source_worlds import World, replacement, steps, waits
from tests.unit.replication.repl_testkit import open_store
from vakr.domain.enums import AdminState, DeviceForm
from vakr.domain.interfaces import InterfaceAnnotation
from vakr.domain.inventory import Device
from vakr.domain.paging import PageRequest
from vakr.domain.source import HIRDIR, FromSource
from vakr.inventory.guardrails import TargetPolicy

KNOWN_AS = "0193a8f0-1d2e-7b30-9c4d-5e6f7a001001"
"""vakr's ID of the router, in hirdir's registration."""
ENDED_AT = "2026-12-12T18:00:00Z"


def bundle(**changes: object) -> dict[str, Any]:
    """Return the example bundle with some of its values changed.

    Args:
        **changes: The new values; ``devices__0__name`` is the way to one.

    Returns:
        dict[str, Any]: The bundle.

    Raises:
        KeyError: If the way to a value doesn't exist.
    """
    doc = replacement()
    for path, value in changes.items():
        above, _, name = path.replace("__", ".").rpartition(".")
        holder: Any = dotted(doc, above) if above else doc
        holder[int(name) if name.isdigit() else name] = value
    return doc


def known(name: str = "exa-rtr-01", hid: str = OLD, **overrides: Any) -> Device:
    """Build a device that vakr took from hirdir before.

    Args:
        name: Its name.
        hid: Its key in hirdir.
        **overrides: Field values to replace.

    Returns:
        Device: The device.

    Raises:
        None
    """
    base: dict[str, Any] = {"managed_by": HIRDIR, "hid": UUID(hid), "poll_address": "192.0.2.77"}
    return samples.device(name, **base | overrides)


def test_cfg018_a_first_pull_fills_an_empty_vakr() -> None:
    """CFG-018: places nest, the router keeps the ID that hirdir knows, a stack is one device.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    world = World(credential="network-v2c")
    done = world.apply(replacement())
    assert steps(done) == [
        "add region Americas", "add region Central", "add site Example Alpha",
        "add site Example Bravo", "add device exa-wan-01", "add device exa-sw-01"]  # fmt: skip
    router, stack = world.device("exa-wan-01"), world.device("exa-sw-01")
    alpha, central = world.site("Example Alpha"), world.region("Central")
    assert (str(router.id), router.hid) == (KNOWN_AS, UUID(NEW))  # E.43 #7
    assert (router.poll_address, router.site_id) == ("192.0.2.10", alpha.id)
    assert (router.credential_ref, router.managed_by) == ("network-v2c", HIRDIR)
    assert (alpha.code, alpha.region_id) == ("exa", central.id)
    assert central.parent_id == world.region("Americas").id
    assert (stack.hid, stack.from_source.form) == (UUID(STACK), DeviceForm.STACK)
    assert stack.admin_state is AdminState.MAINTENANCE  # hirdir's word; vakr's own is enabled
    assert GONE not in {str(d.hid) for d in (router, stack)}  # removed: vakr never had it


def test_cfg018_a_new_device_with_no_credential_is_named() -> None:
    """E.43: with no default credential vakr only pings a new device, and the plan says so.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    (change,) = [c for c in World().plan(replacement()).changes if c.name == "exa-wan-01"]
    assert change.details == ("192.0.2.10", "at site Example Alpha",
                              "no SNMP credential: ping only")  # fmt: skip


@pytest.mark.parametrize("status", ["pending", "registered", "not_reported"])
def test_cfg018_a_watched_device_goes_on(status: str) -> None:
    """CFG-018, row 1: whatever of the three the status is, the device is polled.

    Args:
        status: The registration's status.

    Returns:
        None

    Raises:
        None
    """
    world = World()
    world.apply(bundle(devices__0__registrations__0__status=status))
    assert world.device("exa-wan-01").admin_state is AdminState.ENABLED


def test_cfg018_a_removed_device_is_disabled_and_comes_back() -> None:
    """CFG-018, rows 2 and 6: the box is cleared, then ticked again; vakr's own state stays.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    world = World()
    world.apply(replacement())
    before = world.device("exa-wan-01")
    gone = world.apply(bundle(devices__0__registrations__0__status="removed"))
    assert "disable device exa-wan-01" in steps(gone)
    stopped = world.device("exa-wan-01")
    assert (stopped.admin_state, stopped.own_admin_state) == (
        AdminState.DISABLED, AdminState.ENABLED)  # fmt: skip
    back = world.apply(replacement())
    assert "restore device exa-wan-01" in steps(back)
    assert world.device("exa-wan-01").id == before.id


@pytest.mark.parametrize(
    ("reason", "state"),
    [("retired", AdminState.RETIRED), ("deleted", AdminState.RETIRED),
     ("merged", AdminState.RETIRED), ("not_shared", AdminState.DISABLED),
     ("sold", AdminState.ENABLED)],
)  # fmt: skip
def test_cfg018_a_tombstone_ends_a_device(reason: str, state: AdminState) -> None:
    """CFG-018, rows 2 and 3, E.43 #3: each reason, and one that vakr doesn't know.

    Args:
        reason: The tombstone's reason.
        state: The state after it.

    Returns:
        None

    Raises:
        None
    """
    world, hid = World(), str(uuid7())
    old = known("old-rtr", hid)
    world.store(old)
    doc = replacement()
    doc["tombstones"].append({"entity": "device", "id": hid, "hid": hid, "retired_at": ENDED_AT,
                              "reason": reason})  # fmt: skip
    done = world.apply(doc)
    assert world.device("old-rtr").admin_state is state
    said = [n.text for n in done.notes if n.name == "old-rtr"]
    assert said == (["hirdir ended it for a reason that vakr doesn't know, so nothing changes"]
                    if reason == "sold" else [])  # fmt: skip


def test_cfg018_a_replaced_device_goes_on_under_the_new_key() -> None:
    """CFG-018, row 4, D-03: the ID, the credential, the comment and the interfaces stay.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    world = World()
    old = known(credential_ref="lab", comment="Rack 4.", poll_interval_s=120)
    world.store(old)
    port = world.port("exa-rtr-01", "Gi0/0/1")
    done = world.apply(replacement())
    now = world.device("exa-wan-01")
    assert (now.id, now.hid) == (old.id, UUID(NEW))
    assert (now.credential_ref, now.comment, now.poll_interval_s) == ("lab", "Rack 4.", 120)
    assert "update interface exa-wan-01 Gi0/0/1" in steps(done)  # its circuit came along
    assert world.note(port).carrier == "Example Carrier"


def test_cfg018_a_replaced_device_whose_successor_is_not_registered_stops() -> None:
    """CFG-018, row 5: the plan says to tick vakr's box on the new one.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    world, doc = World(), replacement()
    world.store(known())
    doc["devices"], doc["circuits"] = doc["devices"][1:], []
    done = world.apply(doc)
    assert world.device("exa-rtr-01").admin_state is AdminState.DISABLED
    assert any("tick vakr's box" in n.text for n in done.notes if n.name == "exa-rtr-01")


def test_cfg018_what_the_bundle_does_not_speak_of_stays() -> None:
    """CFG-018, row 7, META-019: a device of hirdir's, and one of vakr's own; both are listed.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    world = World()
    theirs = known("quiet-rtr", str(uuid7()), poll_address="192.0.2.81")
    mine = samples.device("lab-sw", poll_address="192.0.2.82")
    world.store(theirs, mine)
    notes = {n.name: n.text for n in world.apply(replacement()).notes}
    assert (world.device("quiet-rtr"), world.device("lab-sw")) == (theirs, mine)
    assert "says nothing of it any more" in notes["quiet-rtr"]
    assert "no record that matches" in notes["lab-sw"]


def test_cfg018_no_site_and_no_address_keep_vakrs() -> None:
    """CFG-018, row 8: vakr keeps both and lists the device; a new one with no address waits.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    world = World()
    world.apply(replacement())
    before = world.device("exa-wan-01")
    bare = bundle(devices__0__site_id=None, devices__0__location_id=None, devices__0__fqdn=None,
                  devices__0__management_addresses=[])  # fmt: skip
    done = world.apply(bare)
    now = world.device("exa-wan-01")
    assert (now.site_id, now.poll_address) == (before.site_id, before.poll_address)
    texts = [n.text for n in done.notes if n.name == "exa-wan-01"]
    assert texts == ["hirdir gives no address; vakr's stays",
                     "hirdir gives it no site; vakr's stays"]  # fmt: skip
    assert "no primary management address" in waits(World().plan(bare))["device exa-wan-01"]
    named = World()
    named.apply(bundle(devices__0__management_addresses=[]))
    assert named.device("exa-wan-01").poll_address == "exa-wan-01.example.net"  # the FQDN


def test_cfg018_no_registration_or_an_unknown_word_changes_nothing() -> None:
    """CFG-018, row 9, E.43 #3: the plan says why, and the stored device stays as it is.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    world = World()
    world.apply(replacement())
    before = world.device("exa-wan-01")
    for change in ({"devices__0__registrations": []},
                   {"devices__0__registrations__0__status": "asleep"},
                   {"devices__0__admin_state": "asleep"}):  # fmt: skip
        done = world.apply(bundle(devices__0__name="other", **change))
        assert world.device("exa-wan-01") == before
        (text,) = [n.text for n in done.notes if n.name == "other"]
        assert text.endswith("so nothing changes")


def test_cfg018_hirdirs_state_comes_and_goes() -> None:
    """META-021, E.43 #4: a state that hirdir leaves out ends an old stop.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    world = World()
    world.apply(bundle(devices__0__admin_state="disabled"))
    assert world.device("exa-wan-01").admin_state is AdminState.DISABLED
    silent = replacement()
    del silent["devices"][0]["admin_state"]
    world.apply(silent)
    now = world.device("exa-wan-01")
    assert (now.admin_state, now.from_source.admin_state) == (AdminState.ENABLED, None)


def test_cfg018_a_field_left_out_stays_and_null_clears() -> None:
    """E.43 #4: the host name is left out, and the operator is ``null``.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    world = World()
    world.apply(replacement())
    before = world.device("exa-wan-01").from_source
    assert before.operator == "Example Ops"
    doc = bundle(devices__0__operator_id=None)
    del doc["devices"][0]["hostname"]
    world.apply(doc)
    assert world.device("exa-wan-01").from_source == replace(
        before, operator=None, operator_hid=None
    )


def test_cfg018_a_place_ends_once_it_is_empty() -> None:
    """CFG-018, row 12: a site with a device stays, and is listed; then it and its region end.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    world, doc = World(), replacement()
    world.apply(doc)
    alpha, regions = doc["sites"][0], doc["regions"]
    ended = [{"entity": "site", "id": alpha["id"], "hid": alpha["id"]},
             *({"entity": "region", "id": r["id"], "hid": r["id"]} for r in regions)]  # fmt: skip
    doc["sites"], doc["regions"] = doc["sites"][1:], []
    doc["tombstones"] += [{**one, "retired_at": ENDED_AT, "reason": "retired"} for one in ended]
    for one in doc["devices"]:
        one["site_id"] = one["location_id"] = None
    doc["circuits"], doc["locations"] = [], doc["locations"][1:]
    kept = world.apply(doc)
    assert world.names()["sites"] == ["Example Alpha", "Example Bravo"]
    assert {n.name for n in kept.notes if "stays while it holds" in n.text} == {
        "Example Alpha", "Central", "Americas"}  # fmt: skip
    for one in doc["devices"]:
        one["site_id"] = doc["sites"][0]["id"]
    done = world.apply(doc)
    assert steps(done)[-3:] == ["retire site Example Alpha", "retire region Central",
                                "retire region Americas"]  # fmt: skip
    assert world.names()["regions"] == []


def test_e43_two_devices_of_one_name_or_address_wait() -> None:
    """E.43 #17: neither new one is added, and the reason names the other by its key.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    twins = World().plan(bundle(devices__2__name="exa-wan-01"))
    found = [w for w in twins.waiting if w.kind == "device"]
    assert [w.hid for w in found] == [NEW, STACK]
    assert all("another device in hirdir has the name 'exa-wan-01' too" in w.reason for w in found)
    doc = bundle(devices__2__management_addresses=replacement()["devices"][0]
                 ["management_addresses"])  # fmt: skip
    assert "has the address '192.0.2.10' too" in waits(World().plan(doc))["device exa-sw-01"]
    world = World()
    world.apply(replacement())
    later = world.apply(bundle(devices__2__name="exa-wan-01"))
    assert next(iter(waits(later))) == "device exa-wan-01"  # the one that would change
    assert world.device("exa-sw-01").hid == UUID(STACK)


def test_e43_a_device_that_ended_gives_up_its_name(tmp_path: Any) -> None:
    """E.43 #18: the name goes to the new device, on SQLite too, where a unique index holds it.

    Args:
        tmp_path: Directory for the database.

    Returns:
        None

    Raises:
        None
    """
    store, factory = open_store(tmp_path / "east.db")
    world, hid = World(factory), str(uuid7())
    old = known("exa-wan-01", hid, poll_address="192.0.2.10")
    world.store(old)
    doc = replacement()
    doc["tombstones"].append({"entity": "device", "id": hid, "hid": hid, "retired_at": ENDED_AT,
                              "reason": "deleted"})  # fmt: skip
    world.apply(doc)
    assert world.device("exa-wan-01").hid == UUID(NEW)
    ended = world.device(f"exa-wan-01-{old.id.hex[-12:]}")
    assert (ended.id, ended.admin_state) == (old.id, AdminState.RETIRED)
    store.close()


def test_e43_records_may_exchange_names_codes_and_places(tmp_path: Any) -> None:
    """E.43, E.41: two devices, two sites and two regions swap what is unique, in one bundle.

    Args:
        tmp_path: Directory for the database.

    Returns:
        None

    Raises:
        None
    """
    store, factory = open_store(tmp_path / "east.db")
    world = World(factory)
    world.apply(replacement())
    doc = bundle(
        devices__0__name="exa-sw-01", devices__2__name="exa-wan-01",
        sites__0__code="exb", sites__1__code="exa", sites__0__name="Example Bravo",
        sites__1__name="Example Alpha", sites__1__region_id=replacement()["regions"][0]["id"],
        regions__0__parent_id=None, regions__1__parent_id=replacement()["regions"][0]["id"],
        regions__0__name="Americas", regions__1__name="Central",
    )  # fmt: skip
    world.apply(doc)
    assert world.device("exa-sw-01").hid == UUID(NEW)
    assert world.site("Example Alpha").code == "exa"
    assert world.region("Central").parent_id == world.region("Americas").id
    store.close()


def test_e43_guardrails_hold_for_hirdirs_addresses() -> None:
    """E.43 #15, SEC-015: a device outside the allowed networks waits, new or known.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    narrow = World(targets=TargetPolicy.parse(["198.51.100.0/24"], []))
    plan = narrow.plan(replacement())
    assert "192.0.2.10 is outside every network" in waits(plan)["device exa-wan-01"]
    assert not any(c.kind == "device" for c in plan.changes)


def test_e43_what_vakr_may_have_already_waits_for_a_person() -> None:
    """META-019, E.43 #8, #11: a fit is named with what agrees, and what hangs on it waits too.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    world = World()
    mine = samples.device("EXA-WAN-01", poll_address="192.0.2.10")
    site = samples.site("Bravo", code="EXB")
    region = samples.region("central", code=None)
    world.store(region, site, mine)
    plan = world.plan(replacement())
    found = waits(plan)
    assert "'EXA-WAN-01' (the same name and address)" in found["device exa-wan-01"]
    assert "'Bravo' (the same code)" in found["site Example Bravo"]
    assert "'central' (the same name)" in found["region Central"]
    assert found["site Example Alpha"] == "its region waits, or has ended"
    assert found["device exa-sw-01"] == "its site waits, or has ended"
    assert found["circuit EXC-000123"] == "the device exa-wan-01 waits"
    assert steps(plan) == ["add region Americas"]


def test_cfg018_a_circuit_lands_and_leaves() -> None:
    """CFG-018, rows 13 and 14, E.43 #24 to #26: rates as the port sees them, and the WAN mark.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    world = World()
    world.apply(replacement())
    port = world.port("exa-wan-01", "GigabitEthernet0/0/1")
    other = world.port("exa-wan-01", "GigabitEthernet0/0/9", if_index=9)
    world.apply(replacement())
    note = world.note(port)
    assert (note.is_wan_circuit, note.carrier, note.enterprise_circuit_id) == (
        True, "Example Carrier", "EXC-000123")  # fmt: skip
    assert (note.port_bps, note.down_bps, note.up_bps) == (10**9, 2 * 10**8, 49_500_000)
    world.apply(bundle(circuits__0__a__interface="Gi0/0/9"))
    assert world.note(port) == InterfaceAnnotation()  # every field, and the mark
    assert world.note(other) == note
    doc = replacement()
    circuit = doc["circuits"].pop(0)["id"]
    doc["tombstones"].append({"entity": "circuit", "id": circuit, "hid": circuit,
                              "retired_at": ENDED_AT, "reason": "retired"})  # fmt: skip
    world.apply(doc)
    assert world.note(other) == InterfaceAnnotation()


def test_cfg018_a_circuit_that_hirdir_cannot_place_stays_where_it_is() -> None:
    """E.43 #29: with no interface, or with two circuits on one, nothing moves and it is listed.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    world = World()
    world.apply(replacement())
    port = world.port("exa-wan-01", "Gi0/0/1")
    world.apply(replacement())
    note = world.note(port)
    blank = world.apply(bundle(circuits__0__a__interface=None))
    assert "names the device and no interface" in waits(blank)["circuit EXC-000123"]
    two = world.apply(bundle(circuits__1__a__interface="GigabitEthernet0/0/1"))
    assert "another circuit is on the same interface" in waits(two)["circuit EXC-000123"]
    assert world.note(port) == note


def test_e43_a_typed_circuit_passes_where_both_agree() -> None:
    """E.43 #28: blanks are filled without a question; a difference waits, and shows both.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    for rate, agrees in ((200_000_000, True), (300_000_000, False)):
        world = World()
        world.apply(replacement())
        note = InterfaceAnnotation(carrier="EXAMPLE carrier", down_bps=rate, sticky=True)
        port = world.port("exa-wan-01", "Gi0/0/1", annotation=note)
        done = world.apply(replacement())
        now = world.note(port)
        if agrees:
            assert (now.carrier, now.up_bps, now.sticky) == ("Example Carrier", 49_500_000, True)
        else:
            assert now == note
            why = waits(done)["circuit EXC-000123"]
            assert "down_mbps: 300 -> 200. Confirm it" in why


def test_sec018_each_change_is_audited_and_the_whole_once() -> None:
    """SEC-018: one event for each record, and one for the bundle, with who applied it.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    world = World()
    world.apply(replacement())
    with world.uow() as uow:
        found = uow.audit.list_page(PageRequest(100)).items
    assert sorted(e.action for e in found) == [
        "inventory.source.apply", *["inventory.source.device.add"] * 2,
        *["inventory.source.region.add"] * 2, *["inventory.source.site.add"] * 2]  # fmt: skip
    assert {e.actor for e in found} == {"cli:netops"}


def test_meta016_what_vakr_cannot_store_waits_alone() -> None:
    """E.43 #11: a name with a control character holds its own record back and no other.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    for change in ({"devices__0__name": "two\nlines"}, {"devices__0__hostname": "two\nlines"}):
        plan = World().plan(bundle(**change))
        (reason,) = [w.reason for w in plan.waiting if w.kind == "device"]
        assert reason.startswith("vakr can't store it: ")
        assert "add device exa-sw-01" in steps(plan)
    family = World()
    family.apply(replacement())
    device = family.device("exa-wan-01")
    family.change(device, lambda d: replace(d, from_source=FromSource()))
    assert "update device exa-wan-01" in steps(family.apply(replacement()))


def test_e43_two_that_stand_for_one_record_wait() -> None:
    """E.43 #17: two devices with one vakr ID in hirdir, or two that replaced the same one.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    doc = replacement()
    doc["devices"][2]["registrations"] = doc["devices"][0]["registrations"]
    plan = World().plan(doc)
    assert not any(c.kind == "device" for c in plan.changes)
    found = waits(plan)
    assert f"stands for the same device of vakr's too ({STACK})" in found["device exa-wan-01"]
    assert f"({NEW}); correct it there" in found["device exa-sw-01"]
    world = World()
    old = known()
    world.store(old)
    doc = replacement()
    doc["devices"][2]["replaces"] = doc["devices"][0]["replaces"]
    plan = world.plan(doc)
    assert {"device exa-wan-01", "device exa-sw-01"} <= waits(plan).keys()
    assert found["circuit EXC-000123"] == "the device exa-wan-01 waits"
    assert not any(c.kind == "device" for c in plan.changes)  # the old one is polled as before


def test_cfg018_a_replaced_device_is_polled_until_the_new_one_can_take_over() -> None:
    """CFG-018, row 4, E.43 #11: the new one waits for its address, so the old one goes on.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    world = World(targets=TargetPolicy.parse(["192.0.2.64/26"], []))
    old = known()
    world.store(old)
    plan = world.apply(replacement())
    assert "is outside every network" in waits(plan)["device exa-wan-01"]
    assert world.device("exa-rtr-01") == old
    assert "which waits; until then vakr goes on with it" in next(
        n.text for n in plan.notes if n.name == "exa-rtr-01")  # fmt: skip


def test_cfg018_nothing_holds_back_the_end_of_a_device() -> None:
    """CFG-018, row 2: a cleared box stops the device, whatever else would make it wait.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    for change in (
        {"devices__0__management_addresses__0__address": "169.254.169.254"},
        {"devices__0__name": "exa-sw-01"}, {"devices__0__name": "two\nlines"},
    ):  # fmt: skip
        world = World()
        world.apply(replacement())
        doc = bundle(devices__0__registrations__0__status="removed", **change)
        world.apply(doc)
        stopped = world.device("exa-wan-01")
        assert stopped.admin_state is AdminState.DISABLED
        assert stopped.poll_address == "192.0.2.10"


def test_cfg018_a_device_that_was_replaced_twice_goes_on() -> None:
    """CFG-018, row 4: vakr missed a bundle; the newest of ``replaces`` that it has counts.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    middle = str(uuid7())
    doc = bundle(devices__0__replaces=[middle, OLD])
    tomb = next(t for t in doc["tombstones"] if t["id"] == OLD)
    tomb["replaced_by"] = middle
    doc["tombstones"].append({**tomb, "id": middle, "hid": middle, "replaced_by": NEW})
    world = World()
    old = known()
    world.store(old)
    world.apply(doc)
    assert world.device("exa-wan-01").id == old.id
    both = World()
    both.store(old, known("mid-rtr", middle, poll_address="192.0.2.78"))
    both.apply(doc)
    assert both.device("exa-wan-01").id != old.id
    assert both.device("exa-rtr-01").admin_state is AdminState.RETIRED


def test_cfg018_a_record_whose_own_status_is_retired_ends() -> None:
    """CFG-018, row 10: it is the same as a tombstone, for a device and for a site.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    world = World()
    world.apply(replacement())
    doc = bundle(devices__0__record_status="retired", devices__2__record_status="retired",
                 sites__0__record_status="retired", sites__1__record_status="retired")  # fmt: skip
    doc["circuits"] = []
    for one in doc["devices"]:
        one["site_id"] = one["location_id"] = None
    doc["locations"] = []
    done = world.apply(doc)
    assert world.device("exa-wan-01").admin_state is AdminState.RETIRED
    assert "retire site Example Bravo" in steps(done)
    assert world.apply(replacement()).changes  # both come back, with their history
    assert world.device("exa-wan-01").admin_state is AdminState.ENABLED
    assert world.names()["sites"] == ["Example Alpha", "Example Bravo"]


def test_cfg018_a_replaced_device_that_vakr_has_twice_is_retired() -> None:
    """CFG-018, row 4: vakr has the new device on its own already, so the old one ends.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    world = World()
    world.store(known(), known("exa-wan-01", NEW, poll_address="192.0.2.10"))
    world.apply(replacement())
    assert world.device("exa-rtr-01").admin_state is AdminState.RETIRED
    assert world.device("exa-wan-01").admin_state is AdminState.ENABLED


def test_e43_a_site_keeps_what_hirdir_cannot_give_it() -> None:
    """E.43 #4, #11: a zone that this host doesn't know, and a region that waits.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    world = World()
    world.apply(bundle(sites__0__time_zone="America/Chicago"))
    done = world.apply(bundle(sites__0__time_zone="Mars/Olympus"))
    assert world.site("Example Alpha").time_zone == "America/Chicago"
    assert "this host doesn't know its time zone; vakr's stays" in [n.text for n in done.notes]
    before = world.site("Example Alpha")
    doc = bundle(sites__0__name="Example Delta", regions__0__name="Same", regions__1__name="Same",
                 regions__1__parent_id=None)  # fmt: skip
    if doc["regions"][0]["parent_id"] is not None:
        doc["regions"][0]["parent_id"] = None
    found = waits(world.apply(doc))
    assert "another region in hirdir has the name 'Same' too" in found["region Same"]
    assert world.site("Example Delta").id == before.id  # its region stays where it is stored


def test_meta019_a_name_that_vakrs_own_device_has_stays_with_it() -> None:
    """META-019, E.43 #17: a rename in hirdir to a name of vakr's own waits, and says whose it is.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    world = World()
    world.apply(replacement())
    world.store(samples.device("lab-sw", poll_address="192.0.2.82"))
    plan = world.apply(bundle(devices__0__name="lab-sw"))
    why = waits(plan)["device lab-sw"]
    assert "vakr's own device 'lab-sw' has the name 'lab-sw'" in why
    assert world.device("exa-wan-01").hid == UUID(NEW)
