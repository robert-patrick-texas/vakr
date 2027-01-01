"""The first match with hirdir, and leaving it: ``vakr inventory match`` and ``adopt`` (E.43).

A vakr that runs already joins hirdir here: its records are its own, with their
credentials, tags and typed circuits. Each test has the smallest bundle that
shows its rule. ``World.apply`` proves each time that a second apply changes
nothing.

Dependencies:
    pytest; tests.unit.inventory.source_small, source_worlds.

Example:
    $ uv run pytest tests/unit/inventory/test_source_match.py
"""

from dataclasses import replace
from datetime import timedelta
from pathlib import Path
from typing import Any
from uuid import UUID

import pytest

from tests.contract import contract_samples as samples
from tests.unit.inventory.source_small import H, Row, circuit, device, doc, region, site, tomb
from tests.unit.inventory.source_worlds import NOW, World, steps, waits
from tests.unit.replication.repl_testkit import open_store
from vakr.domain.control import AuditEvent
from vakr.domain.enums import AdminState
from vakr.domain.ids import CollectorId, DeviceId, new_id
from vakr.domain.interfaces import InterfaceAnnotation
from vakr.domain.inventory import API_MANAGED, Device
from vakr.domain.paging import PageRequest
from vakr.domain.source import HIRDIR, FromSource
from vakr.inventory.model import FILE_OWNER
from vakr.inventory.reads import all_devices, device_interfaces
from vakr.inventory.source.pick import MatchError
from vakr.inventory.source.plan_model import SourcePlan, SourceProposal
from vakr.scheduler.phase import PhaseRule
from vakr.scheduler.plan import Plan, ReplanSummary
from vakr.scheduler.settings import PollDefaults
from vakr.scheduler.targets import targets_from_devices

R1, R2, R3 = "192.0.2.1", "192.0.2.2", "192.0.2.3"


def open_matches(plan: SourcePlan) -> dict[str, SourceProposal]:
    """Return the proposals of a plan.

    Args:
        plan: The plan.

    Returns:
        dict[str, SourceProposal]: Each one by ``kind name``, as hirdir names it.

    Raises:
        None
    """
    return {f"{p.kind} {p.name}": p for p in plan.proposals}


def audited(world: World) -> list[AuditEvent]:
    """Return the audit events of a world.

    Args:
        world: The store.

    Returns:
        list[AuditEvent]: The events.

    Raises:
        None
    """
    with world.uow() as uow:
        return list(uow.audit.list_page(PageRequest(limit=200)).items)


class Collector:
    """The collector's real schedule, kept in step with a world as the collector does it."""

    def __init__(self, world: World) -> None:
        """Schedule what the world holds.

        Args:
            world: The store.

        Returns:
            None

        Raises:
            None
        """
        self.world, self.plan = world, Plan(PhaseRule("east"))
        self._read()

    def _read(self) -> ReplanSummary:
        """Plan again from the store, as after every change of the inventory.

        Args:
            None

        Returns:
            ReplanSummary: What moved.

        Raises:
            None
        """
        with self.world.uow() as uow:
            targets = targets_from_devices(all_devices(uow), PollDefaults(), new_id(CollectorId))
            return self.plan.replan(targets, 0)

    def missed(self) -> bool:
        """Tell whether the change since the last look moved, stopped or started a poll.

        Args:
            None

        Returns:
            bool: ``False`` when each device keeps its next slot.

        Raises:
            None
        """
        slots = {d: self.plan.next_slot_us(d) for d in self._devices()}
        seen = self._read()
        return bool(seen.added or seen.removed or seen.rescheduled) or slots != {
            d: self.plan.next_slot_us(d) for d in self._devices()}  # fmt: skip

    def _devices(self) -> set[DeviceId]:
        """Return the devices that are stored.

        Args:
            None

        Returns:
            set[DeviceId]: Their IDs.

        Raises:
            None
        """
        with self.world.uow() as uow:
            return {d.id for d in all_devices(uow)}


def running(**fields: Any) -> tuple[World, Device, Row]:
    """Start a vakr that runs already, and the bundle of a hirdir that holds the same.

    Args:
        **fields: Values to add to vakr's device or to replace there.

    Returns:
        tuple[World, Device, Row]: The store, its one device, and the bundle.

    Raises:
        None
    """
    world, tag = World(credential="new-ones"), samples.tag("core")
    west = samples.region("west", code=None)
    alpha = samples.site("Alpha", code="EXA", region_id=west.id)
    with world.uow() as uow:
        uow.tags.add(tag)
        uow.commit()
    mine = samples.device("edge1", **{
        "poll_address": R1, "site_id": alpha.id, "credential_ref": "own", "comment": "ours",
        "tags": frozenset({tag.id}), **fields})  # fmt: skip
    world.store(west, alpha, mine)
    bundle = doc(regions=[region(5, "West")], sites=[site(6, "Example Alpha", "exa", 5)],
                 devices=[device(1, "exa-rtr-01", R1, at=6)])  # fmt: skip
    return world, mine, bundle


def test_cfg019_a_running_vakr_joins_with_one_command() -> None:
    """CFG-019, META-019: nothing is joined unasked; then the device keeps all that is vakr's.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    world, mine, bundle = running()
    collector, plan = Collector(world), world.apply(bundle)
    assert (len(collector.plan), plan.changes) == (1, ())
    assert world.device("edge1") == mine
    found = open_matches(plan)
    assert list(found) == ["region West", "site Example Alpha", "device exa-rtr-01"]
    assert [p.agrees for p in found.values()] == ["path", "code", "address"]
    assert found["device exa-rtr-01"].differs == ("name: edge1 -> exa-rtr-01",)
    assert found["site Example Alpha"].differs == ("name: Alpha -> Example Alpha",)
    assert f"Confirm it with `vakr inventory match {H(1)}`" in waits(plan)["device exa-rtr-01"]
    assert world.match(bundle) == [
        "region 'west' = West", "site 'Alpha' = Example Alpha", "device 'edge1' = exa-rtr-01",
    ]  # fmt: skip
    joined = world.device("edge1")  # only the key and the owner: the next apply does the rest
    assert joined == replace(mine, hid=UUID(H(1)), managed_by=HIRDIR, version=3,
                             updated_at=joined.updated_at)  # fmt: skip
    assert not collector.missed()
    assert steps(world.plan(bundle)) == [
        "update region West", "update site Example Alpha", "update device exa-rtr-01"]  # fmt: skip
    world.apply(bundle)
    assert not collector.missed()
    now = world.device("exa-rtr-01")
    kept = ("id", "credential_ref", "tags", "comment", "site_id", "admin_state", "created_at")
    assert all(getattr(now, f) == getattr(mine, f) for f in kept)
    assert world.names() == {"regions": ["West"], "sites": ["Example Alpha"],
                             "devices": ["exa-rtr-01"]}  # fmt: skip
    assert world.match(bundle) == []
    made = [e for e in audited(world) if e.action == "inventory.source.match"]
    assert sorted(e.object_type for e in made) == ["device", "region", "site"]
    assert any("'edge1' is exa-rtr-01" in e.summary for e in made)


@pytest.mark.parametrize(
    ("fields", "said", "sure"),
    [
        ({}, (), True),  # the location is at the same site, under another name there
        ({"site": "elsewhere"}, ("site: Alpha (EXA) -> Bravo (exb)",), False),
        ({"site": None}, (), True),  # hirdir says nothing of the place
    ],
)
def test_cfg019_the_three_cases_of_a_site(
    fields: dict[str, Any], said: tuple[str, ...], sure: bool
) -> None:
    """CFG-019, ADR-037 decision 4: the same site, another one, and none.

    Args:
        fields: Where hirdir has the device.
        said: The line about the site.
        sure: Whether ``--all`` takes the match.

    Returns:
        None

    Raises:
        None
    """
    world, mine, bundle = running()
    bundle["sites"].append(site(7, "Bravo", "exb"))
    place = {"elsewhere": H(7), None: None}.get(fields.get("site", "same"), H(6))
    bundle["devices"] = [device(1, "edge1", R1, site_id=place)]
    found = open_matches(world.plan(bundle))["device edge1"]
    assert (found.differs, found.sure) == (said, sure)
    assert ("device 'edge1' = edge1" in world.match(bundle)) is sure
    if not sure:
        assert world.match(bundle, H(1)) == ["device 'edge1' = edge1"]
    world.apply(bundle)
    there = world.site("Example Alpha" if sure else "Bravo")
    assert (world.device("edge1").id, world.device("edge1").site_id) == (mine.id, there.id)


def test_meta019_all_leaves_out_what_a_person_should_see() -> None:
    """META-019, E.43 #10: another address, region or code, and a record that was retired.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    east, west = samples.region("East", code=None), samples.region("West", code=None)
    world = World()
    world.store(
        east, west, samples.site("Alpha", code="exa", region_id=east.id),
        samples.site("Bravo", code="x1", region_id=west.id), samples.site("Delta", code=None),
        samples.device("r1", poll_address=R1), samples.device("r2", poll_address="r2.example.net"),
        samples.device("r3", poll_address=R3, own_admin_state=AdminState.RETIRED),
    )  # fmt: skip
    bundle = doc(
        regions=[region(1, "East"), region(2, "West")],
        sites=[site(3, "Alpha", "exa", 2), site(4, "Bravo", "exb", 2), site(5, "Delta", "exd", 2)],
        devices=[device(6, "r1", R2), device(7, "r2", R1, fqdn="R2.example.net"),
                 device(8, "r3", R3)],
    )  # fmt: skip
    found = open_matches(world.plan(bundle))
    assert found["site Alpha"].differs == ("region: East -> West",)
    assert found["site Bravo"].differs == ("code: x1 -> exb",)
    assert found["site Delta"].differs == ("code: none -> exd", "region: none -> West")
    assert "device r1" not in found  # its address is r2's in hirdir, so it fits two
    assert found["device r3"].differs == ("state: retired -> enabled",)
    assert found["device r3"].label == "'r3', retired"
    assert world.match(bundle) == ["region 'East' = East", "region 'West' = West",
                                   "site 'Delta' = Delta"]  # fmt: skip


def test_cfg019_a_match_that_is_not_unique_is_named_and_not_proposed() -> None:
    """CFG-019, E.43 #9: one that fits two of vakr's, and two that fit one.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    world = World()
    world.store(samples.device("r1", poll_address=R1), samples.device("r2", poll_address=R2))
    bundle = doc(devices=[device(1, "r1", R2)])
    plan = world.apply(bundle)
    assert plan.proposals == ()
    why = waits(plan)["device r1"]
    assert "'r1' (the same name); 'r2' (the same address). Say which one" in why
    assert f"`vakr inventory match {H(1)} NAME`" in why
    assert f"--new {H(1)}" in why
    with pytest.raises(MatchError, match="fits more than one; say which"):
        world.match(bundle, H(1))
    both = doc(devices=[device(1, "r1", "192.0.2.7"), device(2, "x", R1)])
    plan = world.apply(both)
    assert plan.proposals == ()
    assert f"Others in hirdir fit it too: {H(2)}" in waits(plan)["device r1"]
    assert all(w.choice for w in plan.waiting)
    assert world.match(both) == []
    assert world.match(both, H(2), "r1") == ["device 'r1' = x"]
    assert world.device("r1").hid == UUID(H(2))
    assert waits(world.apply(both)) == {}  # nothing of vakr's is left that the other one fits
    assert world.names()["devices"] == ["r1", "r2", "x"]


def test_meta019_the_stronger_key_decides() -> None:
    """META-019, E.43 #9: a region by its path, a site by its code, a device by vakr's own ID.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    world = World()
    east, west = samples.region("East", code=None), samples.region("West", code=None)
    inner = [samples.region("North", code=None, parent_id=r.id) for r in (east, west)]
    mine = samples.device("r1", poll_address=R1)
    world.store(east, west, *inner, samples.site("Alpha", code="exa"), mine)
    known = [{"system": "vakr", "status": "registered", "id": str(mine.id)}]
    bundle = doc(
        regions=[region(1, "East"), region(2, "West"), region(3, "South"), region(4, "North", 1),
                 region(5, "North", 2), region(6, "North", 3)],
        sites=[site(7, "Bravo", "exa"), site(8, "Alpha", "exb")],
        devices=[device(9, "old-name", R3, registrations=known), device(10, "r1", R2)],
    )  # fmt: skip
    plan = world.plan(bundle)
    assert [(p.hid, p.agrees) for p in plan.proposals] == [
        (H(1), "path"), (H(2), "path"), (H(4), "path"), (H(5), "path"), (H(7), "code"),
        (H(9), "ID"),
    ]  # fmt: skip
    assert "North" in {c.name for c in plan.changes}  # the one under South is new
    assert "vakr's own site 'Alpha' has the name" in waits(plan)["site Alpha"]
    assert len(world.match(bundle)) == 5
    assert world.match(bundle, H(9)) == ["device 'r1' = old-name"]
    world.apply(bundle)
    assert world.device("old-name").id == mine.id
    assert len(world.names()["regions"]) == 6


def test_e43_two_records_are_paired_by_hand() -> None:
    """E.43 #10: where the two have nothing in common; each side only once.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    world, mine, bundle = running()
    bundle["devices"] = [device(1, "exa-rtr-01", R2), device(2, "exa-rtr-02", R3),
                         device(3, "spare", "192.0.2.9", status=None)]  # fmt: skip
    refused = [
        ((H(1), "edge9"), "vakr has no device 'edge9'"),
        ((H(1), None), "no device of vakr's fits .* alone; pair it by hand"),
        ((H(3), "edge1"), "doesn't give the device .* to vakr"),
        ((H(99), "edge1"), "has no region, site or device"),
        (("exa-rtr-01", "edge1"), "'exa-rtr-01' is not a key in hirdir"),
        ((H(6), "Beta"), "no site 'Beta'$"),
    ]
    for (hid, name), why in refused:
        with pytest.raises(MatchError, match=why):
            world.match(bundle, hid, name)
    assert world.device("edge1") == mine
    assert world.match(bundle, H(1).upper(), "edge1") == ["device 'edge1' = exa-rtr-01"]
    with pytest.raises(MatchError, match=r"is vakr's device 'edge1' already; .*--undo"):
        world.match(bundle, H(1), "edge1")
    with pytest.raises(MatchError, match=f"device 'edge1' is {H(1)} in hirdir already"):
        world.match(bundle, H(2), "edge1")
    assert world.match(bundle, H(5), "WEST") == ["region 'west' = West"]
    assert world.match(bundle, H(6), "exa") == ["site 'Alpha' = Example Alpha"]
    world.apply(bundle)
    assert world.device("exa-rtr-01").id == mine.id
    assert world.names()["devices"] == ["exa-rtr-01", "exa-rtr-02"]


def test_e43_a_record_that_a_person_calls_new_is_added() -> None:
    """E.43 #10: ``--new`` takes the comparison away, and not the rule that names are unique.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    world = World()
    world.store(samples.device("exa-rtr-01", poll_address=R1), samples.site("Alpha", code="x"))
    bundle = doc(sites=[site(6, "Alpha", "exa")], regions=[region(5, "West")],
                 devices=[device(1, "r1", R2, hostname="exa-rtr-01")])  # fmt: skip
    assert len(world.plan(bundle).proposals) == 2
    world.terms = replace(world.terms, fresh=frozenset({H(1), H(6)}))
    plan = world.apply(bundle)
    assert plan.proposals == ()
    assert steps(plan) == ["add region West", "add device r1"]
    why = waits(plan)["site Alpha"]
    assert "vakr's own site 'Alpha' has the name 'Alpha'" in why
    assert f"say so with `vakr inventory match {H(6)} NAME`" in why
    # A person may think again.
    assert world.match(bundle, H(6), "Alpha") == ["site 'Alpha' = Alpha"]
    assert waits(world.apply(bundle)) == {}


def test_cfg019_an_unmatched_device_is_polled_on() -> None:
    """CFG-019, E.43 #11, #12: a device without a match, and one whose match is open.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    world, mine, bundle = running()
    lab = samples.device("lab", poll_address=R3)
    world.store(lab)
    plan = world.apply(bundle)
    assert [(n.name, n.text) for n in plan.notes] == [
        ("lab", "hirdir has no record that matches it; it is polled as before")]  # fmt: skip
    assert (world.device("lab"), world.device("edge1")) == (lab, mine)


def test_cfg019_a_retired_device_is_taken_up_again() -> None:
    """CFG-019, E.43 #8, #10: vakr's retired records are compared, and a match restores one.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    world, mine, bundle = running(own_admin_state=AdminState.RETIRED)
    assert "device 'edge1', retired = exa-rtr-01" not in world.match(bundle)
    assert world.match(bundle, H(1)) == ["device 'edge1', retired = exa-rtr-01"]
    assert world.device("edge1").admin_state is AdminState.RETIRED  # until the next apply
    plan = world.apply(bundle)
    assert "restore device exa-rtr-01" in steps(plan)
    changed = next(c for c in plan.changes if c.kind == "device")
    assert "vakr's state: retired -> enabled" in changed.details
    now = world.device("exa-rtr-01")
    assert (now.id, now.admin_state) == (mine.id, AdminState.ENABLED)


def test_cfg019_vakrs_own_stop_outlives_the_match() -> None:
    """META-021: a device in maintenance or disabled in vakr stays so when hirdir has it in use.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    for state in (AdminState.MAINTENANCE, AdminState.DISABLED):
        world, _, bundle = running(own_admin_state=state)
        world.match(bundle)
        world.apply(bundle)
        assert world.device("exa-rtr-01").admin_state is state


def test_cfg019_a_device_of_the_file_passes_with_its_claims() -> None:
    """META-019, META-008: its claimed interfaces go to the web UI, with what the file gave them.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    world, _, bundle = running(managed_by=FILE_OWNER)
    note = InterfaceAnnotation(sticky=True, carrier="Example Carrier")
    claimed = world.port("edge1", "Gi0/0/1", annotation=note, managed_by=FILE_OWNER)
    other = world.port("edge1", "Gi0/0/2")
    world.match(bundle)
    world.apply(bundle)
    with world.uow() as uow:
        ports = {p.id: p for p in device_interfaces(uow, claimed.device_id)}
    assert ports[claimed.id] == replace(claimed, managed_by=API_MANAGED, version=2,
                                        updated_at=ports[claimed.id].updated_at)  # fmt: skip
    assert ports[other.id] == other


def test_e43_a_typed_circuit_that_differs_is_confirmed_by_itself() -> None:
    """E.43 #28: ``--all`` leaves it out; one confirmation holds for both ends.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    world = World()
    world.store(samples.device("r1", poll_address=R1), samples.device("r2", poll_address=R2))
    note = InterfaceAnnotation(carrier="ACME", down_bps=300_000_000, sticky=True)
    ends = [world.port(name, "Gi0/0/1", annotation=note) for name in ("r1", "r2")]
    bundle = doc(devices=[device(1, "r1", R1), device(2, "r2", R2)],
                 circuits=[circuit(9, (1, "Gi0/0/1"), (2, "Gi0/0/1"))])  # fmt: skip
    with pytest.raises(MatchError, match="needs no match: it goes where hirdir has it"):
        world.match(bundle, H(9))
    assert len(world.match(bundle)) == 2
    plan = world.apply(bundle)
    assert [(p.label, p.sure) for p in plan.proposals] == [("r1 Gi0/0/1", False),
                                                           ("r2 Gi0/0/1", False)]  # fmt: skip
    assert plan.proposals[0].differs == ("carrier: ACME -> Example Carrier",
                                         "down_mbps: 300 -> 200")  # fmt: skip
    assert world.match(bundle) == []
    assert [world.note(p) for p in ends] == [note, note]
    assert len(world.match(bundle, H(9))) == 2
    assert world.note(ends[0]) == replace(note, circuit_hid=UUID(H(9)))
    world.apply(bundle)
    a, z = (world.note(p) for p in ends)
    assert (a.carrier, a.down_bps, a.up_bps, a.sticky, a.is_wan_circuit) == (
        "Example Carrier", 200_000_000, 100_000_000, True, True)  # fmt: skip
    assert (z.down_bps, z.up_bps) == (200_000_000, 100_000_000)  # E.43 #25: no turn at Z


def test_cfg024_adopt_opens_every_field_and_stops_nothing() -> None:
    """CFG-024, E.43 #33: owners, states, keys and circuits after vakr left hirdir.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    world = World()
    bundle = doc(regions=[region(5, "West")], sites=[site(6, "Alpha", "exa", 5)],
                 devices=[device(1, "r1", R1, at=6), device(2, "r2", R2, admin_state="disabled"),
                          device(3, "r3", R3, admin_state="maintenance")],
                 circuits=[circuit(9, (1, "Gi0/0/1"), (2, "Gi0/0/1"), carrier_hid=H(8))],
                 )  # fmt: skip
    world.apply(bundle)
    port, other_end = world.port("r1", "Gi0/0/1"), world.port("r2", "Gi0/0/1")
    world.apply(bundle)
    assert world.note(other_end).circuit_hid == UUID(H(9))
    own = samples.device("lab", poll_address="192.0.2.9")
    world.store(own)
    before, collector = {n: world.device(n) for n in ("r1", "r2", "r3")}, Collector(world)
    had = world.note(port)
    assert had.carrier_hid is not None
    assert world.adopt() == {"region": 1, "site": 1, "device": 3, "circuit": 1}
    assert not collector.missed()
    for name, was in before.items():
        now = world.device(name)
        assert (now.admin_state, now.own_admin_state) == (was.admin_state, was.admin_state)
        assert (now.hid, now.managed_by, now.from_source.admin_state) == (was.hid, API_MANAGED,
                                                                          None)  # fmt: skip
        assert now.from_source.form is was.from_source.form
        with world.uow() as uow:  # an admin may change it all, and end what hirdir stopped
            free = replace(now, name=f"{name}-x", own_admin_state=AdminState.ENABLED)
            uow.devices.update(free, writer=API_MANAGED)
    assert world.note(port) == replace(had, circuit_hid=None, carrier_hid=None)
    assert world.note(other_end).circuit_hid is None  # one circuit, on two interfaces
    assert (world.region("West").hid, world.site("Alpha").hid) == (UUID(H(5)), UUID(H(6)))
    assert world.device("lab") == own
    assert world.adopt() == {}
    done = [e for e in audited(world) if e.action == "inventory.source.adopt"]
    assert len(done) == 7
    assert any(e.summary == "r2: hirdir -> vakr; disabled" for e in done)


def test_cfg024_a_later_return_needs_no_first_match() -> None:
    """CFG-024, E.43 #33: the keys bring back what hirdir has in use, also what vakr changed.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    world = World()
    bundle = doc(sites=[site(6, "Alpha", "exa")], devices=[device(1, "r1", R1, at=6)],
                 circuits=[circuit(9, (1, "Gi0/0/1"))])  # fmt: skip
    world.apply(bundle)
    port = world.port("r1", "Gi0/0/1")
    world.apply(bundle)
    was = world.device("r1")
    world.adopt()
    ours = {"name": "mine", "poll_address": R2, "own_admin_state": AdminState.RETIRED}
    with world.uow() as uow:
        uow.devices.update(replace(world.device("r1"), **ours), writer=API_MANAGED)
        uow.commit()
    plan = world.apply(bundle)
    assert (plan.proposals, plan.waiting) == ((), ())
    assert steps(plan) == ["update site Alpha", "restore device r1", "update interface r1 Gi0/0/1"]
    assert plan.changes[0].details == ("managed by: vakr -> hirdir",)
    now = world.device("r1")
    assert (now.id, now.poll_address, now.managed_by) == (was.id, R1, HIRDIR)
    assert now.admin_state is AdminState.ENABLED
    assert world.note(port).circuit_hid == UUID(H(9))


def test_e43_an_adopted_record_that_hirdir_made_again_can_be_matched() -> None:
    """E.43 #33: its old key is in no bundle any more, so the record is compared like vakr's own.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    world = World()
    world.apply(doc(sites=[site(6, "Alpha", "exa")], devices=[device(1, "r1", R1, at=6)]))
    was = world.device("r1")
    world.adopt()
    bundle = doc(sites=[site(16, "Alpha", "exa")], devices=[device(11, "r1", R1, at=16)],
                 tombstones=[tomb("site", 6, "deleted"), tomb("device", 1, "deleted")])  # fmt: skip
    assert world.apply(bundle).changes == ()
    assert world.match(bundle) == ["site 'Alpha' = Alpha", "device 'r1' = r1"]
    world.apply(bundle)
    now = world.device("r1")
    assert (now.id, now.hid, now.admin_state) == (was.id, UUID(H(11)), AdminState.ENABLED)


def test_e43_an_adopted_device_that_waits_gets_no_circuit() -> None:
    """E.43 #33: it passes back with its circuits, or not at all.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    world = World()
    world.apply(doc(devices=[device(1, "r1", R1)]))
    port = world.port("r1", "Gi0/0/1")
    world.adopt()
    world.store(samples.device("taken", poll_address=R2))
    bundle = doc(devices=[device(1, "taken", R1, admin_state="disabled")],
                 circuits=[circuit(9, (1, "Gi0/0/1"))])  # fmt: skip
    plan = world.apply(bundle)
    assert plan.changes == ()
    assert "vakr's own device 'taken' has the name" in waits(plan)["device taken"]
    assert waits(plan)["circuit E9"] == "the device taken waits"
    assert world.note(port) == port.annotation
    assert world.device("r1").admin_state is AdminState.ENABLED  # hirdir stops no device of vakr's


def test_meta019_a_place_is_compared_by_its_record_and_not_by_its_name() -> None:
    """META-019: two sites of one name read the same, and a region left out says nothing.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    world = World()
    alpha, copy = samples.site("Alpha", code="exa"), samples.site("Alpha2", code="exb")
    world.store(alpha, copy, samples.device("r1", poll_address=R1, site_id=copy.id))
    unsaid = site(6, "Alpha", "exa")
    del unsaid["region_id"]
    bundle = doc(sites=[unsaid, site(7, "Alpha2", "exc")], devices=[device(1, "r1", R1, at=7)])
    world.terms = replace(world.terms, fresh=frozenset({H(7)}))
    with world.uow() as uow:  # the codes are told apart in the text, so take them away
        uow.sites.update(replace(copy, code="exc"), writer=API_MANAGED)
        uow.commit()
    found = open_matches(world.plan(bundle))
    assert found["site Alpha"].differs == ()
    assert found["device r1"].differs == (
        f"site: Alpha2 (exc) -> another one of that name ({H(7)})",)  # fmt: skip
    assert not found["device r1"].sure


def test_meta019_a_match_shows_that_a_device_would_stop_or_a_zone_change() -> None:
    """META-019, E.43 #10: ``--all`` takes nothing that the next apply would stop or overwrite.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    world = World()
    world.store(samples.device("r1", poll_address=R1),
                samples.device("r2", poll_address=R2, own_admin_state=AdminState.DISABLED),
                samples.site("Alpha", code="exa", time_zone="Europe/London"),
                samples.site("Bravo", code="exb", time_zone="Europe/London"),
                samples.site("Old", code="exc", retired=True))  # fmt: skip
    bundle = doc(sites=[site(6, "Alpha", "exa", time_zone="America/Chicago"),
                        site(7, "Bravo", "exb", time_zone="Mars/Olympus"),
                        site(8, "Old", "exc")],
                 devices=[device(1, "r1", R1, admin_state="disabled"),
                          device(2, "r2", R2, admin_state="maintenance")])  # fmt: skip
    found = open_matches(world.plan(bundle))
    assert found["device r1"].differs == ("state: enabled -> disabled",)
    assert found["device r2"].differs == ()  # vakr's own stop is the stricter one, and stays
    assert found["site Alpha"].differs == ("time_zone: Europe/London -> America/Chicago",)
    assert found["site Bravo"].differs == ()  # this host doesn't know that zone: vakr's stays
    assert found["site Old"].differs == ("state: retired -> in use",)
    assert world.match(bundle) == ["site 'Bravo' = Bravo", "device 'r2' = r2"]


def test_meta019_a_region_at_the_top_is_not_moved_by_all() -> None:
    """META-019, E.43 #10: no parent means the top, where a site without a region has none.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    world, up = World(), samples.region("Up", code=None)
    world.store(up, samples.region("Central", code=None),
                samples.region("West", code="w", parent_id=up.id))  # fmt: skip
    unsaid = region(7, "West")
    del unsaid["code"], unsaid["parent_id"]
    bundle = doc(regions=[region(5, "Europe"), region(6, "Central", 5), unsaid])
    found = open_matches(world.plan(bundle))
    assert found["region Central"].differs == ("parent: the top -> Europe",)
    assert found["region West"].differs == ()  # the bundle leaves its code and its parent out
    assert world.match(bundle) == ["region 'West' = West"]


def test_e43_a_choice_names_each_record_so_that_it_can_be_chosen() -> None:
    """E.43 #9: two places of one name by where they are and by ID; and no more than five.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    world = World()
    parents = [samples.region(f"A{n}", code=None) for n in range(7)]
    places = [samples.site("Alpha", code=None, region_id=r.id, retired=n < 2)
              for n, r in enumerate(parents)]  # fmt: skip
    world.store(*parents, *places)
    bundle = doc(sites=[site(6, "Alpha", "exa")])
    why = waits(world.plan(bundle))["site Alpha"]
    assert f"'Alpha', retired, in A0, ID {places[0].id} (the same name)" in why
    assert "; and 2 more. Say which one it is" in why
    with pytest.raises(MatchError, match=f"retired site of that name has the ID {places[0].id}, "):
        world.match(bundle, H(6), "A0 > Alpha")
    assert world.match(bundle, H(6), str(places[0].id).upper()) == ["site 'Alpha', retired = Alpha"]


def test_e43_a_wrong_match_is_taken_back() -> None:
    """E.43 #10: both the key and the record are open again, and no poll moves.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    world = World()
    world.store(samples.device("r1", poll_address=R1), samples.device("r2", poll_address=R2))
    ours, collector = world.device("r2"), Collector(world)
    bundle = doc(devices=[device(1, "r1", R1), device(2, "r2", R2)])
    world.match(bundle, H(1), "r2")
    with pytest.raises(MatchError, match=f"`vakr inventory match --undo {H(1)}` takes that back"):
        world.match(bundle, H(1), "r1")
    assert world.undo(H(1)) == "device 'r2'"
    now = world.device("r2")
    assert now == replace(ours, version=now.version, updated_at=now.updated_at)
    assert not collector.missed()
    assert world.undo(H(1)) is None
    assert world.match(bundle) == ["device 'r1' = r1", "device 'r2' = r2"]
    done = [e.summary for e in audited(world) if e.action == "inventory.source.unmatch"]
    assert done == ["r2: match undone; enabled"]


def test_e43_a_match_is_taken_back_after_the_apply_too() -> None:
    """E.43 #10: what only hirdir says goes, its stop stays, and its circuits are vakr's own.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    world = World()
    bundle = doc(regions=[region(5, "West")], sites=[site(6, "Alpha", "exa", 5)],
                 devices=[device(1, "r1", R1, at=6, hostname="r1", admin_state="disabled"),
                          device(2, "r2", R2)],
                 circuits=[circuit(9, (1, "Gi0/0/1")), circuit(10, (2, "Gi0/0/1"))])  # fmt: skip
    world.apply(bundle)
    ports = [world.port(name, "Gi0/0/1") for name in ("r1", "r2")]
    world.apply(bundle)
    assert world.undo(H(10)) == f"circuit {H(10)}"
    assert [world.note(p).circuit_hid for p in ports] == [UUID(H(9)), None]
    assert [world.undo(H(n)) for n in (5, 6, 1)] == [
        "region 'West'", "site 'Alpha'", "device 'r1'"]  # fmt: skip
    now = world.device("r1")
    assert (now.hid, now.managed_by, now.from_source) == (None, API_MANAGED, FromSource())
    assert now.own_admin_state is AdminState.DISABLED
    notes = [world.note(p) for p in ports]
    assert [(n.circuit_hid, n.carrier) for n in notes] == [(None, "Example Carrier")] * 2
    assert world.device("r2").managed_by == HIRDIR
    assert (world.region("West").hid, world.site("Alpha").hid) == (None, None)


def test_e43_the_hardware_that_was_added_again_gets_the_key() -> None:
    """E.43 #10, #34: an admin retired the old record and made a new one while vakr was alone.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    world, bundle = World(), doc(devices=[device(1, "r1", R1)])
    world.apply(bundle)
    world.adopt()
    ours = {"name": "r1-old", "own_admin_state": AdminState.RETIRED}
    with world.uow() as uow:
        uow.devices.update(replace(world.device("r1"), **ours), writer=API_MANAGED)
        uow.commit()
    world.store(samples.device("r1", poll_address=R1))
    assert "device r1" in waits(world.apply(bundle))
    assert world.undo(H(1)) == "device 'r1-old'"
    assert world.device("r1-old").admin_state is AdminState.RETIRED
    assert world.match(bundle, H(1), "r1") == ["device 'r1' = r1"]
    assert waits(world.apply(bundle)) == {}


def test_e43_on_a_return_hirdir_retires_nothing_and_says_what_stays_stopped() -> None:
    """E.43 #34: two ways to retire a device there are the same; an old stop is vakr's own now.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    ways: list[dict[str, Any]] = [{"admin_state": "retired"}, {"record_status": "retired"}]
    for ended in ways:
        world = World()
        world.apply(doc(devices=[device(1, "r1", R1)]))
        world.adopt()
        plan = world.apply(doc(devices=[device(1, "r1", R1, **ended)]))
        assert (plan.changes, world.device("r1").managed_by) == ((), API_MANAGED)
        assert [n.text for n in plan.notes] == [
            "hirdir doesn't give it to vakr any more, and vakr manages it; it is polled as before"
        ]  # fmt: skip
    for state, word in (("disabled", "disabled"), ("maintenance", "in maintenance")):
        world = World()
        world.apply(doc(devices=[device(1, "r1", R1, admin_state=state)]))
        world.adopt()
        bundle = doc(devices=[device(1, "r1", R1)])
        plan = world.apply(bundle)
        assert f"vakr's own state keeps it {word}; an operator can change that in vakr" in [
            n.text for n in plan.notes]  # fmt: skip
        assert world.device("r1").admin_state.value == state
        assert all("own state" not in n.text for n in world.plan(bundle).notes)


def test_e45_hirdir_takes_a_device_from_the_file_and_its_stop_stays() -> None:
    """META-026, E.45 #12: the file's Disabled becomes vakr's own when hirdir takes the device.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    world, _, bundle = running(managed_by=FILE_OWNER,
                               from_source=FromSource(admin_state=AdminState.DISABLED))  # fmt: skip
    world.match(bundle)
    assert world.match(bundle, H(1), "edge1") == ["device 'edge1' = exa-rtr-01"]
    world.apply(bundle)
    taken = world.device("exa-rtr-01")
    assert (taken.managed_by, taken.own_admin_state, taken.from_source.admin_state) == (
        HIRDIR, AdminState.DISABLED, None)  # fmt: skip
    assert taken.admin_state is AdminState.DISABLED


def test_cfg024_hirdir_has_nothing_to_say_of_an_adopted_circuit() -> None:
    """CFG-024: the plan names a device that vakr manages once, and not its circuits too.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    world = World()
    bundle = doc(devices=[device(1, "r1", R1)], circuits=[circuit(9, (1, "Gi0/0/1"))])
    world.apply(bundle)
    world.port("r1", "Gi0/0/1")
    world.apply(bundle)
    world.adopt()
    assert [n.kind for n in world.plan(doc(tombstones=[tomb("device", 1)])).notes] == ["device"]


def test_cfg024_adopt_leaves_the_files_records_alone() -> None:
    """CFG-024: ``inventory.toml`` goes on managing what it declares.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    world = World()
    mine = samples.device("filed", poll_address=R3, managed_by=FILE_OWNER)
    place = samples.site("Filed", code="f", managed_by=FILE_OWNER)
    world.store(mine, place)
    assert world.adopt() == {}
    assert (world.device("filed"), world.site("Filed")) == (mine, place)


def test_e43_adopted_records_come_back_also_where_they_exchanged_names(tmp_path: Path) -> None:
    """E.43 #34: each write keeps the names unique, and no key that hirdir has in use is free.

    Args:
        tmp_path: Directory for the database, which checks each write.

    Returns:
        None

    Raises:
        None
    """
    store, factory = open_store(tmp_path / "east.db")
    world = World(factory)
    world.apply(doc(devices=[device(1, "r1", R1), device(2, "r2", R2)]))
    world.adopt()
    was = world.device("r1").id
    world.apply(doc(devices=[device(1, "r2", R2), device(2, "r1", R1)]))
    assert world.device("r2").id == was
    world.adopt()
    plan = world.apply(doc(devices=[device(1, "x1", R3), device(3, "r2", R2)],
                           tombstones=[tomb("device", 2)]))  # fmt: skip
    assert plan.proposals == ()
    assert steps(plan) == ["update device x1", "add device r2"]
    store.close()


def test_meta019_what_waits_for_another_reason_is_not_asked_about() -> None:
    """META-019: a status that vakr doesn't know, two of one name in hirdir, and capitals.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    world = World()
    world.store(samples.region("west", code=None), samples.device("r1", poll_address=R1))
    bundle = doc(regions=[region(5, "West", record_status="asleep")],
                 devices=[device(1, "r1", R1), device(2, "r1", R2)])  # fmt: skip
    plan = world.plan(bundle)
    assert plan.proposals == ()
    assert "another device in hirdir has the name" in waits(plan)["device r1"]
    assert not any(w.choice for w in plan.waiting)
    with pytest.raises(MatchError, match="has no region, site or device"):
        world.match(bundle, H(5), "west")
    with pytest.raises(MatchError, match="vakr has no device 'R1'"):
        world.match(bundle, H(1), "R1")


def test_sec018_a_match_is_audited_with_what_was_before(tmp_path: Path) -> None:
    """SEC-018, SEC-015: the owner before; no control character; and time never goes back.

    Args:
        tmp_path: Directory for the database.

    Returns:
        None

    Raises:
        None
    """
    store, factory = open_store(tmp_path / "east.db")
    world, later = World(factory), NOW + timedelta(days=1)
    world.store(samples.device("r1", poll_address=R1, updated_at=later))
    world.match(doc(devices=[device(1, "r\x1b[2J\u202e1", R1)]), H(1))
    assert [e.summary for e in audited(world)] == [
        f"'r1' is r?[2J?1 ({H(1)}) in hirdir; the same address; managed by api:api before"
    ]
    assert world.device("r1").updated_at == later
    store.close()
