"""One rule of the plan at a time: replacements, twins, stops, names and places (CFG-018, E.43).

Each test has the smallest bundle that shows its rule, and many of them run the
bundle in both orders: hirdir promises no order. ``World.apply`` proves each
time that a second apply changes nothing.

Dependencies:
    pytest; tests.unit.inventory.source_small, source_worlds.

Example:
    $ uv run pytest tests/unit/inventory/test_source_rules.py
"""

from dataclasses import replace
from typing import Any
from uuid import UUID

import pytest

from tests.contract import contract_samples as samples
from tests.unit.inventory.source_small import H, Row, circuit, device, doc, region, site, tomb
from tests.unit.inventory.source_worlds import World, steps, waits
from vakr.domain.enums import AdminState, DeviceForm
from vakr.domain.ownership import API_MANAGED
from vakr.domain.regions import MAX_NAME_LENGTH
from vakr.domain.source import HIRDIR, FromSource
from vakr.inventory.edits.devices import DeviceEditor
from vakr.inventory.source.plan_model import SourcePlan
from vakr.inventory.source.render import source_lines
from vakr.inventory.source.settle import aside
from vakr.inventory.source.stored import by_hid
from vakr.inventory.validate import Checks

R1, R2, R3 = "192.0.2.1", "192.0.2.2", "192.0.2.3"


def polled(*rows: Row, **kinds: Any) -> World:
    """Start with devices that vakr has from hirdir.

    Args:
        *rows: The devices, as the bundle has them; else one named ``r1``.
        **kinds: Other records of that bundle.

    Returns:
        World: The store after the first apply.

    Raises:
        None
    """
    world = World(credential="lab")
    world.apply(doc(devices=rows or [device(1, "r1", R1)], **kinds))
    return world


def state(world: World, name: str) -> tuple[str, str]:
    """Return what counts for a device.

    Args:
        world: The store.
        name: The device's name.

    Returns:
        tuple[str, str]: The state that counts, and the end of its key in hirdir.

    Raises:
        None
    """
    found = world.device(name)
    return found.admin_state.value, str(found.hid)[-1]


def noted(plan: SourcePlan, name: str) -> list[str]:
    """Return the notes about one record.

    Args:
        plan: The plan.
        name: The record's name.

    Returns:
        list[str]: The texts.

    Raises:
        None
    """
    return [n.text for n in plan.notes if n.name == name]


@pytest.mark.parametrize("turn", [1, -1])
def test_cfg018_the_tombstone_alone_carries_a_device_on(turn: int) -> None:
    """CFG-018, row 4: R1 became R2 and then R3, and no record names the ones before it.

    Args:
        turn: The order of the bundle.

    Returns:
        None

    Raises:
        None
    """
    world = polled()
    before = world.device("r1").id
    tombs = [tomb("device", 1, "replaced", 2), tomb("device", 2, "replaced", 3)]
    world.apply(doc(devices=[device(3, "r3", R1)], tombstones=tombs[::turn]))
    now = world.device("r3")
    assert (now.id, now.hid, now.credential_ref) == (before, UUID(H(3)), "lab")


@pytest.mark.parametrize("turn", [1, -1])
@pytest.mark.parametrize("ended", [{"record_status": "retired"}, {"status": "removed"}])
def test_cfg018_hardware_in_between_ends_nothing(turn: int, ended: dict[str, Any]) -> None:
    """CFG-018, row 4: R2 ended too and is in the bundle still; R1 goes on as R3.

    Args:
        turn: The order of the bundle.
        ended: How R2 ended.

    Returns:
        None

    Raises:
        None
    """
    world = polled()
    rows = [device(3, "r1", R1, replaces=(2, 1)), device(2, "r1", R1, replaces=(1,), **ended)]
    done = world.apply(doc(devices=rows[::turn]))
    assert steps(done) == ["update device r1"]
    assert state(world, "r1") == ("enabled", "3")


@pytest.mark.parametrize("tombed", [True, False])
def test_cfg018_a_retired_record_and_a_tombstone_are_the_same(tombed: bool) -> None:
    """CFG-018, row 10: R1 is retired either way, and goes on as R2.

    Args:
        tombed: Whether a tombstone says so, and not the record.

    Returns:
        None

    Raises:
        None
    """
    world, heir = polled(), device(2, "r1", R1, replaces=(1,))
    old = [] if tombed else [device(1, "r1", R1, record_status="retired")]
    tombs = [tomb("device", 1)] if tombed else []
    assert steps(world.apply(doc(devices=[*old, heir], tombstones=tombs))) == ["update device r1"]
    assert state(world, "r1") == ("enabled", "2")


def test_cfg018_a_tombstone_that_retires_is_never_made_milder() -> None:
    """CFG-018: the new hardware was only taken from vakr, and the old one is retired.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    world = polled()
    world.apply(doc(devices=[device(2, "r2", R2, status="removed", replaces=(1,))],
                    tombstones=[tomb("device", 1, "retired")]))  # fmt: skip
    assert world.device("r1").admin_state is AdminState.RETIRED


def test_cfg018_the_device_before_a_retired_one_is_retired_too() -> None:
    """CFG-018: vakr has two of a line, and the newer one's own tombstone ends it.

    The box of the hardware after both is cleared. That says nothing of the older one: what
    took its place ended for good, as it would without that hardware in the bundle.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    tombs = [tomb("device", 1, "replaced", 2), tomb("device", 2, "retired")]
    heir = device(3, "c", "192.0.2.3", replaces=(2, 1), status="removed")
    for rows in ([heir], []):
        world = World()
        world.apply(doc(devices=[device(1, "a", "192.0.2.1"), device(2, "b", "192.0.2.2")]))
        world.apply(doc(devices=rows, tombstones=tombs))
        states = {name: world.device(name).admin_state for name in ("a", "b")}
        assert states == dict.fromkeys(("a", "b"), AdminState.RETIRED)


def test_cfg018_the_last_hardware_decides_how_a_device_ends() -> None:
    """CFG-018, rows 2 and 10: R2 is retired and R3 was cleared, so R1 is disabled.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    for turn in (1, -1):
        world = polled()
        rows = [device(2, "r2", R1, replaces=(1,), record_status="retired"),
                device(3, "r3", R1, replaces=(2, 1), status="removed")]  # fmt: skip
        world.apply(doc(devices=rows[::turn]))
        assert world.device("r1").admin_state is AdminState.DISABLED


def test_cfg018_a_removed_device_ends_no_other_one() -> None:
    """CFG-018: R4 was cleared, and its line has R1, which goes on as R2, and R3 of the bundle.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    world = polled(device(1, "r1", R1), device(3, "r3", R3))
    rows = [device(2, "r1", R1, replaces=(1,)), device(3, "r3", R3, status="asleep"),
            device(4, "r4", R2, replaces=(1, 3), status="removed")]  # fmt: skip
    done = world.apply(doc(devices=rows))
    assert steps(done) == ["update device r1"]
    assert state(world, "r3") == ("enabled", "3")


@pytest.mark.parametrize(
    ("heir", "state_now", "says"),
    [
        ([], "disabled", "the new one is not registered with vakr: tick vakr's box on it"),
        ([device(2, "r2", R2, status=None)], "disabled", "tick vakr's box on it"),
        ([device(2, "r2", R2, status="asleep")], "enabled", "can't read the state of the new one"),
        ([device(2, "r2", "224.0.0.1")], "enabled", "which waits; until then vakr goes on with it"),
    ],
)
def test_cfg018_a_replaced_device_whose_heir_vakr_cannot_take(
    heir: list[Row], state_now: str, says: str
) -> None:
    """CFG-018, rows 4, 5 and 9: it stops only where hirdir says that nothing took its place.

    Args:
        heir: What took its place.
        state_now: The state of the old device.
        says: Part of the note about it.

    Returns:
        None

    Raises:
        None
    """
    world = polled()
    done = world.apply(doc(devices=heir, tombstones=[tomb("device", 1, "replaced", 2)]))
    assert state(world, "r1") == (state_now, "1")
    assert any(says in text for text in noted(done, "r1"))


@pytest.mark.parametrize(
    "wrong", [{"address": "224.0.0.1"}, {"name": "r2"}, {"name": "two\nlines"}]
)
def test_meta021_hirdirs_stop_is_never_held_back(wrong: dict[str, str]) -> None:
    """META-021, E.43 #11: the device waits for another reason, and stops all the same.

    Args:
        wrong: What vakr can't take.

    Returns:
        None

    Raises:
        None
    """
    world = polled(device(1, "r1", R1), device(2, "r2", R2))
    row = {"name": "r1", "address": R1} | wrong
    stop = device(1, row["name"], row["address"], admin_state="disabled")
    done = world.apply(doc(devices=[stop, device(2, "r2", R2)]))
    assert "disable device r1" in steps(done)
    assert any(w.hid == H(1) for w in done.waiting)
    stopped = world.device("r1")
    assert (stopped.admin_state, stopped.poll_address) == (AdminState.DISABLED, R1)
    assert world.device("r2").admin_state is AdminState.ENABLED


@pytest.mark.parametrize("turn", [1, -1])
def test_e43_twins_wait_whatever_else_is_so(turn: int) -> None:
    """E.43 #17: a name and an address join three; and one of two waits for its address too.

    Args:
        turn: The order of the bundle.

    Returns:
        None

    Raises:
        None
    """
    three = [device(3, "n0", R1), device(2, "n0", R2), device(1, "n2", R2)]
    plan = World().apply(doc(devices=three[::turn]))
    assert sorted(w.hid for w in plan.waiting) == [H(1), H(2), H(3)]
    assert waits(plan)["device n2"] == (f"another device in hirdir has the address '{R2}' too "
                                        f"({H(2)}); change one of them there")  # fmt: skip
    two = [device(1, "n0", "224.0.0.1"), device(2, "n0", R2)]
    assert World().apply(doc(devices=two[::turn])).changes == ()


def test_e43_one_address_for_two_is_fine_while_one_is_stopped() -> None:
    """E.43 #17: hirdir stopped one of them, or an admin did in vakr. Capitals don't count.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    rows = [device(1, "r1", fqdn="R.example.net", admin_state="disabled"),
            device(2, "r2", fqdn="r.EXAMPLE.net")]  # fmt: skip
    assert World().apply(doc(devices=rows)).waiting == ()
    world = polled(device(1, "r1", fqdn="R.example.net"))
    world.change(world.device("r1"), lambda d: replace(d, own_admin_state=AdminState.DISABLED))
    del rows[0]["admin_state"]
    assert world.apply(doc(devices=rows)).waiting == ()
    plan = World().plan(doc(devices=rows))
    assert all("another device in hirdir has the address" in w.reason for w in plan.waiting)
    assert len(plan.waiting) == 2


def test_e43_a_name_that_nobody_holds_any_more_is_free() -> None:
    """E.43 #18: the tombstone of R1 is gone from the bundle, and R2 has its name and address.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    world = polled()
    world.apply(doc(tombstones=[tomb("device", 1, "not_shared")]))
    old = world.device("r1")
    world.apply(doc(devices=[device(2, "r1", R1)]))
    assert state(world, "r1") == ("enabled", "2")
    assert world.device(f"r1-{old.id.hex[-12:]}").admin_state is AdminState.DISABLED


def test_e43_a_device_that_is_still_polled_keeps_its_name() -> None:
    """E.43 #18: hirdir says nothing of R1 any more. The plan says how R2 can have its name.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    world, bundle = polled(), doc(devices=[device(2, "r1", R2)])
    assert waits(world.apply(bundle))["device r1"] == (
        "the device 'r1' has the name 'r1'. vakr polls it still, although hirdir doesn't give it "
        "to vakr any more; disable it in vakr, and this one takes it over")  # fmt: skip
    world.change(world.device("r1"), lambda d: replace(d, own_admin_state=AdminState.DISABLED))
    world.apply(bundle)
    assert state(world, "r1") == ("enabled", "2")


def test_e43_a_site_that_waits_keeps_its_name_and_code() -> None:
    """E.43 #18: S1 waits for its region. A new site that would take its name and code waits.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    world = World()
    world.apply(doc(sites=[site(1, "Alpha", "exa")]))
    world.store(samples.region("Americas", code=None))
    sites = [site(1, "Bravo", "exb", 5), site(2, "Alpha", "exa")]
    plan = world.apply(doc(regions=[region(5, "Americas")], sites=sites))
    assert plan.changes == ()
    assert "and keeps it for now" in waits(plan)["site Alpha"]
    assert (world.site("Alpha").code, str(world.site("Alpha").hid)) == ("exa", H(1))


def test_e43_unknown_words_change_nothing() -> None:
    """E.43 #3: a status on each kind of record, and a reason on each kind of tombstone.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    rows = {"regions": [region(5, "West")], "sites": [site(6, "Alpha", "exa")],
            "devices": [device(1, "r1", R1)]}  # fmt: skip
    odd = {kind: [one | {"record_status": "archived"} for one in those]
           for kind, those in rows.items()}  # fmt: skip
    plan = World().apply(doc(**odd))
    assert plan.changes == ()
    assert "which vakr doesn't know, so nothing changes" in waits(plan)["region West"]
    world = World()
    world.apply(doc(**rows))
    assert world.apply(doc(**odd)).changes == ()
    ends = [tomb("region", 5, "sold"), tomb("site", 6, "sold"), tomb("device", 1, "sold")]
    done = world.apply(doc(tombstones=ends))
    assert (done.changes, len(done.notes)) == ((), 3)
    assert {n.text for n in done.notes} == {
        "hirdir ended it for a reason that vakr doesn't know, so nothing changes"}  # fmt: skip


def test_e43_a_replaced_device_that_vakr_cannot_read_goes_on_under_its_heir() -> None:
    """E.43 #3: the plan doesn't say that nothing changes of a device that does change.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    world = World()
    world.apply(doc(devices=[device(1, "r1", "192.0.2.1")]))
    plan = world.plan(doc(devices=[device(1, "r1", "192.0.2.1", record_status="draft"),
                                   device(2, "r1-new", "192.0.2.2", replaces=[1])]))  # fmt: skip
    assert steps(plan) == ["update device r1-new"]
    assert not [note for note in plan.notes if "nothing changes" in note.text]


def test_e43_a_draft_site_is_taken_and_a_draft_device_is_not() -> None:
    """E.43 #3: a device may be at a draft site already; a draft device is not in service.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    draft: dict[str, Any] = {"record_status": "draft"}
    plan = World().apply(doc(regions=[region(5, "West", **draft)],
                             sites=[site(6, "Alpha", "exa", 5, **draft)],
                             devices=[device(1, "r1", R1, 6, **draft)]))  # fmt: skip
    assert steps(plan) == ["add region West", "add site Alpha"]
    assert noted(plan, "r1") == [
        "it is a draft in hirdir, not in service yet, so vakr doesn't take it"
    ]


def test_e37_nothing_new_goes_to_a_place_that_ended() -> None:
    """E.37 #14, E.41 #8: a site and a region that waits to come back; or one left out.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    world = World()
    world.apply(doc(regions=[region(5, "West")], sites=[site(6, "Alpha", "exa", 5)]))
    world.apply(doc(tombstones=[tomb("region", 5), tomb("site", 6)]))
    world.store(samples.site("Alpha", code="mine"), samples.region("North", code=None))
    back = doc(regions=[region(5, "North")], sites=[site(6, "Alpha", "exa"), site(7, "B", "b", 5)],
               devices=[device(1, "r1", R1, 6)])  # fmt: skip
    plan = world.apply(back)
    assert plan.changes == ()
    assert waits(plan)["device r1"] == "its site waits, or has ended"
    assert waits(plan)["site B"] == "its region waits, or has ended"
    alone = site(6, "Alpha", "exc")
    del alone["region_id"]
    alone["name"] = "Gamma"
    world.apply(doc(sites=[alone]))
    assert world.site("Gamma").region_id is None  # its region is retired, so it can't stay there


def test_e43_a_closed_site_ends_with_its_devices() -> None:
    """E.43: a device that hirdir retired doesn't hold its site; one of vakr's own does.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    ends = [tomb("site", 6), tomb("device", 1)]
    world = polled(device(1, "r1", R1, 6), sites=[site(6, "Alpha", "exa")])
    at = world.site("Alpha").id
    world.apply(doc(tombstones=ends))
    assert world.site("Alpha").retired
    assert world.device("r1").site_id == at  # its history says where it was
    world.apply(doc(devices=[device(1, "r1", R1)]))
    assert world.device("r1").site_id is None  # in use again, and not at a retired site
    other = polled(device(1, "r1", R1, 6), sites=[site(6, "Alpha", "exa")])
    mine = samples.device("lab", site_id=other.site("Alpha").id, poll_address=R3)
    other.store(replace(mine, own_admin_state=AdminState.RETIRED))
    done = other.apply(doc(tombstones=ends))
    assert noted(done, "Alpha") == ["hirdir ended it, but it stays while it holds device lab"]


def test_meta020_what_vakr_manages_is_never_hirdirs_to_end() -> None:
    """META-020: records that keep their key after hirdir was left (E.43 #33).

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    world, own = World(), {"managed_by": API_MANAGED}
    world.store(
        samples.region("West", code=None, hid=UUID(H(5)), **own),
        samples.site("Alpha", code="exa", hid=UUID(H(6)), **own),
        samples.device("r1", hid=UUID(H(1)), poll_address=R1, **own),
        samples.device("r2", hid=UUID(H(2)), poll_address=R2, **own),
    )
    ends = [tomb("region", 5), tomb("site", 6), tomb("device", 1)]
    plan = world.apply(doc(tombstones=ends, devices=[device(2, "r2", R2, status="removed")]))
    assert plan.changes == ()
    assert noted(plan, "r1") == [
        "hirdir doesn't give it to vakr any more, and vakr manages it; it is polled as before"
    ]
    assert noted(world.apply(doc()), "r1") == [
        "hirdir has no record that matches it; it is polled as before"]  # fmt: skip


def test_meta019_every_way_that_two_devices_may_be_one() -> None:
    """META-019, E.43 #8: names and addresses agree across their fields, and capitals don't count.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    mine = samples.device("wan1", poll_address="Exa-WAN-01")
    same: list[tuple[dict[str, Any], str]] = [
        ({"hostname": "WAN1"}, "the same name"), ({"fqdn": "Wan1"}, "the same name"),
        ({"hostname": "exa-wan-01"}, "the same address"),
        ({"fqdn": "EXA-wan-01"}, "the same address"),
        ({"hostname": "wan1", "fqdn": "exa-wan-01"}, "the same name and address"),
    ]  # fmt: skip
    for fields, why in same:
        world = World()
        world.store(mine)
        plan = world.apply(doc(devices=[device(1, "EXA WAN 1", R1, **fields)]))
        assert f"'wan1' ({why})" in waits(plan)["device EXA WAN 1"]
        assert noted(plan, "wan1") == []  # it isn't called a device without a match as well
    world = World()
    other = samples.device("EXA WAN 1", poll_address=R1)
    world.store(mine, other)
    known_as = [{"system": "vakr", "status": "registered", "id": str(mine.id).upper()}]
    plan = world.apply(doc(devices=[device(1, "EXA WAN 1", R1, registrations=known_as)]))
    assert "'wan1' (the same ID)" in waits(plan)["device EXA WAN 1"]
    assert "EXA WAN 1'" not in waits(plan)["device EXA WAN 1"]


def test_e43_a_registration_id_is_used_once() -> None:
    """E.43 #7: an ID that another device of vakr's has already is not taken a second time.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    world = polled()
    known_as = [{"system": "vakr", "status": "registered", "id": str(world.device("r1").id)}]
    rows = [device(1, "r1", R1), device(2, "r2", R2, registrations=known_as)]
    world.apply(doc(devices=rows))
    assert world.device("r2").id != world.device("r1").id


def test_e43_the_form_of_a_device() -> None:
    """E.43 #3, #4: left out on a new one it is single; a word vakr doesn't know keeps it.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    new = device(1, "r1", R1)
    del new["form"]
    world = polled(new)
    assert world.device("r1").from_source.form is DeviceForm.SINGLE
    for word in ("stack", "cloud"):
        world.apply(doc(devices=[device(1, "r1", R1, form=word)]))
        assert world.device("r1").from_source.form is DeviceForm.STACK
    world.apply(doc(devices=[new]))
    assert world.device("r1").from_source.form is DeviceForm.STACK


def test_e43_what_the_bundle_leaves_out_of_a_place_stays() -> None:
    """E.43 #4: a region's code and parent, and a site's region.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    world = World()
    rows = {"regions": [region(4, "Top"), region(5, "West", 4, code="w")],
            "sites": [site(6, "Alpha", "exa", 5)]}  # fmt: skip
    world.apply(doc(**rows))
    west, alpha = rows["regions"][1], rows["sites"][0]
    del west["code"], west["parent_id"], alpha["region_id"]
    assert world.apply(doc(**rows)).changes == ()
    assert world.region("West").code == "w"


def test_e41_regions_that_would_nest_wrongly_wait() -> None:
    """E.41 #7: a loop that arises because one region waits where it is, and a level too many.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    world = World()
    world.apply(doc(regions=[region(1, "A"), region(2, "B", 1)]))
    world.store(samples.region("Mine", code=None))
    plan = world.apply(doc(regions=[region(1, "A", 2), region(2, "Mine")]))
    assert plan.changes == ()  # B can't take its new name, so A can't go into it
    assert {"region A", "region Mine"} == waits(plan).keys()
    deep = [region(n, f"L{n}", n - 1 if n > 1 else None) for n in range(1, 18)]
    plan = World().apply(doc(regions=deep))
    assert any("regions nest at most 16 levels deep" in why for why in waits(plan).values())


def test_meta015_a_move_between_sites_of_one_name_is_told_apart() -> None:
    """META-015, E.43 #13: the plan never shows a change without saying what changes.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    places = {"regions": [region(4, "East"), region(5, "West")],
              "sites": [site(6, "Alpha", "e", 4), site(7, "Alpha", "w", 5)]}  # fmt: skip
    world = polled(device(1, "r1", R1, 6), **places)
    (change,) = world.apply(doc(devices=[device(1, "r1", R1, 7)], **places)).changes
    assert change.details == ("site: Alpha (East, code e) -> Alpha (West, code w)",)


def test_e43_the_rest_is_noted_as_it_is() -> None:
    """E.43 #12: a stopped device isn't called polled, and one that went on isn't called gone.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    world = polled(device(1, "r1", R1), device(2, "r2", R2, admin_state="disabled"))
    done = world.apply(doc(devices=[device(3, "r1", R1, replaces=(1,))]))
    assert noted(done, "r2") == ["hirdir says nothing of it any more; it stays as it is"]
    assert noted(done, "r1") == ["hirdir gives it no site; give it one there"]
    assert world.device("r2").managed_by == HIRDIR


def test_cfg018_a_switch_that_joins_a_stack_does_not_become_it() -> None:
    """CFG-018, row 3: `merged` names the stack, and the stack is a device of its own.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    world = polled(device(1, "sw1", R1))
    stack = device(2, "stack", R2, form="stack")
    done = world.apply(doc(devices=[stack], tombstones=[tomb("device", 1, "merged", 2)]))
    assert steps(done) == ["add device stack", "retire device sw1"]


@pytest.mark.parametrize("turn", [1, -1])
def test_cfg018_hardware_that_is_still_there_goes_on_as_itself(turn: int) -> None:
    """CFG-018, row 4: R2 and R3 say that they took R1's place, and R1 is in use still.

    Args:
        turn: The order of the bundle.

    Returns:
        None

    Raises:
        None
    """
    world = polled()
    rows = [device(1, "r1", R1), device(2, "r2", R2, replaces=(1,)),
            device(3, "r3", R3, replaces=(2,))]  # fmt: skip
    done = world.apply(doc(devices=rows[::turn]))
    assert sorted(steps(done)) == ["add device r2", "add device r3"]
    world = polled()
    done = world.apply(doc(devices=rows[1:][::turn]))  # now R1 went on as R2, and not as R3
    assert sorted(steps(done)) == ["add device r3", "update device r2"]


def test_meta019_vakrs_own_address_is_not_taken_by_a_change() -> None:
    """META-019, E.43 #17: a known device would move to the address of one of vakr's own.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    world = polled()
    world.store(samples.device("lab", poll_address="lab.example.net"))
    plan = world.apply(doc(devices=[device(1, "r1", fqdn="LAB.example.net")]))
    assert "vakr's own device 'lab' has the address 'LAB.example.net'" in waits(plan)["device r1"]
    assert world.device("r1").poll_address == R1


def test_meta019_every_way_that_two_places_may_be_one() -> None:
    """META-019, E.43 #8: a region by its path, else its name; a site by its code, else its name.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    world = World()
    top = samples.region("WEST", code=None)
    inner = samples.region("south", code=None, parent_id=top.id)
    far = samples.region("SOUTH", code=None)
    world.store(top, inner, far, samples.site("alpha", code="x"), samples.site("Beta", code="EXB"))
    bundle = doc(regions=[region(4, "Ost"), region(5, "West"), region(6, "South", 4)],
                 sites=[site(7, "Alpha", "exa"), site(8, "Bravo", "exb")])  # fmt: skip
    found = waits(world.plan(bundle))
    assert "'WEST' (the same path)" in found["region West"]
    assert found["region South"].count("the same name") == 2
    assert "'alpha' (the same name)" in found["site Alpha"]
    assert "'Beta' (the same code)" in found["site Bravo"]
    inside = doc(regions=[region(5, "West", 9), region(9, "Nord")])
    assert "'WEST' (the same name)" in waits(world.plan(inside))["region West"]


def test_cfg018_places_come_back() -> None:
    """CFG-018, row 6: a region and a site that had ended are in use again, with their history.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    rows = {"regions": [region(5, "West")], "sites": [site(6, "Alpha", "exa", 5)]}
    world = World()
    world.apply(doc(**rows))
    ids = (world.region("West").id, world.site("Alpha").id)
    world.apply(doc(tombstones=[tomb("region", 5), tomb("site", 6)]))
    assert world.names()["regions"] == world.names()["sites"] == []
    assert steps(world.apply(doc(**rows))) == ["restore region West", "restore site Alpha"]
    assert (world.region("West").id, world.site("Alpha").id) == ids


def test_e43_two_sites_of_one_name_in_one_region_wait() -> None:
    """E.43 #17: the plan names both; in two regions the same name is fine (META-015).

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    sites = [site(6, "Alpha", "a"), site(7, "Alpha", "b"), site(8, "Alpha", "c", 5)]
    plan = World().apply(doc(regions=[region(5, "West")], sites=sites))
    assert [w.hid for w in plan.waiting] == [H(6), H(7)]
    assert "another site in hirdir has the name 'Alpha' too" in plan.waiting[0].reason


def test_e43_an_operator_left_out_stays() -> None:
    """E.43 #4: as each field that a bundle may leave out.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    one = device(1, "r1", R1, operator_id=H(9), hostname="r1")
    who = {"id": H(9), "hid": H(9), "name": "Example Ops", "label": "Example Ops"}
    world = polled(one, operators=[who])
    before = world.device("r1").from_source
    assert before.operator_hid == UUID(H(9))
    world.apply(doc(devices=[device(1, "r1", R1)]))
    assert world.device("r1").from_source == before


def test_e43_a_name_put_aside_is_never_too_long() -> None:
    """E.43 #18: the end of the ID stays whole, and the name is cut.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    key = UUID(H(1))
    name = aside("n" * MAX_NAME_LENGTH, key)
    assert (len(name), name[-13:]) == (MAX_NAME_LENGTH, f"-{key.hex[-12:]}")


def test_e43_the_record_in_use_has_the_key() -> None:
    """E.43 #6: a retired record may have had the same key before.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    gone = samples.site("Old", code="a", hid=UUID(H(6)), retired=True)
    here = samples.site("New", code="b", hid=UUID(H(6)))
    assert by_hid([here, gone]) == by_hid([gone, here]) == {UUID(H(6)): here}


def test_sec015_a_name_from_hirdir_cannot_steer_a_terminal() -> None:
    """E.43: a control character is shown as a question mark.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    plan = World().plan(doc(devices=[device(1, "r1\x1b[2J", R1)]))
    lines = "".join(source_lines(plan))
    assert "r1?[2J" in lines
    assert "\x1b" not in lines


@pytest.mark.parametrize("tombed", [True, False])
def test_e43_a_device_whose_heir_cannot_be_read_stays_whole(tombed: bool) -> None:
    """E.43 #3: "nothing changes" holds for its circuit too, which is on the heir in hirdir.

    Args:
        tombed: Whether a tombstone names the heir, and not the heir its past.

    Returns:
        None

    Raises:
        None
    """
    world = polled()
    port = world.port("r1", "GigabitEthernet0/0/1")
    world.apply(doc(devices=[device(1, "r1", R1)], circuits=[circuit(9, (1, "Gi0/0/1"))]))
    note = world.note(port)
    for words in ({"status": "asleep"}, {"record_status": "draft"}, {"admin_state": "odd"}):
        said: dict[str, Any] = {"replaces": () if tombed else (1,), **words}
        tombs = [tomb("device", 1, "replaced", 2)] if tombed else []
        plan = world.apply(doc(devices=[device(2, "r1", R1, **said)], tombstones=tombs,
                               circuits=[circuit(9, (2, "Gi0/0/1"))]))  # fmt: skip
        assert plan.changes == ()
        assert any("can't read the state of the new one" in text for text in noted(plan, "r1"))
        assert world.note(port) == note


def test_meta015_places_that_were_made_again_are_told_apart() -> None:
    """E.43 #13, #18: the new region and site have the names and the code of the old ones.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    world = polled(device(1, "r1", R1, 6), regions=[region(5, "West")],
                   sites=[site(6, "Alpha", "exa", 5), site(7, "Beta", "exb", 5)])  # fmt: skip
    old, west = world.site("Alpha").id, world.region("West").id
    plan = world.apply(doc(
        regions=[region(15, "West")], devices=[device(1, "r1", R1, 16)],
        sites=[site(16, "Alpha", "exa", 15), site(7, "Beta", "exb", 15)],
        tombstones=[tomb("region", 5), tomb("site", 6)]))  # fmt: skip
    told = {c.name: c.details for c in plan.changes if c.kind in ("site", "device")}
    assert told["r1"][0].startswith("site: Alpha (West-")
    assert told["r1"][0].endswith(" -> Alpha (West, code exa)")
    assert told["Beta"][0].endswith(f": West [{H(5)[-12:]}] -> West [{H(15)[-12:]}]")
    assert told["Beta"][0].startswith("region: West [")
    with world.uow() as uow:
        left, gone = uow.sites.get(old), uow.regions.get(west)
    assert left is not None  # only what the new ones need is given away: here the code
    assert gone is not None  # and here the name
    assert (left.name, left.code, left.retired) == ("Alpha", None, True)
    assert (gone.name, gone.retired) == (f"West-{west.hex[-12:]}", True)


def test_e43_the_newest_of_two_retired_records_counts() -> None:
    """E.43 #6: both had the key once. The plan comes to rest, whatever their names are.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    for names in (("a", "b"), ("b", "a")):
        world = World()
        ended = FromSource(admin_state=AdminState.RETIRED)
        for name in names:
            world.store(samples.device(name, hid=UUID(H(1)), poll_address=R1, managed_by=HIRDIR,
                                       from_source=ended))  # fmt: skip
        newest = max(world.device(name).id for name in names)
        world.apply(doc(devices=[device(1, "r1", R1, admin_state="retired")]))
        world.apply(doc(devices=[device(1, "r1", R1)]))
        assert world.device("r1").id == newest


def test_meta021_a_new_device_that_hirdir_stopped() -> None:
    """META-021: the plan says that it comes disabled; a retired one doesn't come at all.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    world = World(credential="lab")
    rows = [device(1, "r1", R1, admin_state="disabled"), device(2, "r2", R2, admin_state="retired")]
    (change,) = world.apply(doc(devices=rows)).changes
    assert change.details == (R1, "no site", "hirdir's state: disabled")
    assert world.names()["devices"] == ["r1"]


def test_meta021_hirdirs_ping_is_the_sources_state() -> None:
    """META-021, E.45 #11: hirdir's ``ping`` is stored as its state, and vakr's own stays.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    world = World(credential="lab")
    (change,) = world.apply(doc(devices=[device(1, "r1", R1, admin_state="ping")])).changes
    assert change.details == (R1, "no site", "hirdir's state: ping")
    found = world.device("r1")
    assert (found.from_source.admin_state, found.own_admin_state, found.admin_state) == (
        AdminState.PING, AdminState.ENABLED, AdminState.PING)  # fmt: skip
    (change,) = world.apply(doc(devices=[device(1, "r1", R1, admin_state="enabled")])).changes
    assert "hirdir's state: ping -> enabled" in change.details
    assert world.device("r1").admin_state is AdminState.ENABLED


def test_meta021_a_stop_from_every_side_counts() -> None:
    """META-021, E.43 #17: R2 and R3 both replace R1, and hirdir disabled both.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    for last, now in (("disabled", AdminState.DISABLED), ("retired", AdminState.DISABLED),
                      ("enabled", AdminState.ENABLED)):  # fmt: skip
        world = polled()
        rows = [device(2, "r2", R2, replaces=(1,), admin_state="disabled"),
                device(3, "r3", R3, replaces=(1,), admin_state=last)]  # fmt: skip
        assert len(world.apply(doc(devices=rows)).waiting) == 2
        assert world.device("r1").admin_state is now


def test_meta021_a_stop_never_becomes_milder_by_the_way() -> None:
    """META-021, E.37 #14: R1 is retired, at a retired site. Its box is cleared, or it waits.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    ends = [tomb("site", 6), tomb("device", 1)]
    for row in (
        device(1, "r1", R1, status="removed"),
        device(1, "r1", "224.0.0.1", admin_state="disabled"),
        device(1, "r1", R1, admin_state="retired"),
    ):
        world = polled(device(1, "r1", R1, 6), sites=[site(6, "Alpha", "exa")])
        world.apply(doc(tombstones=ends))
        assert world.apply(doc(devices=[row], tombstones=ends[:1])).changes == ()
        assert world.device("r1").site_id == world.site("Alpha").id
    assert world.apply(doc(tombstones=[tomb("device", 1, "not_shared")])).changes == ()


def test_e43_the_note_says_what_becomes_of_the_old_device() -> None:
    """E.43 #11: the heir waits and hirdir disabled it, so vakr doesn't go on with the old one.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    heir = device(2, "r2", "224.0.0.1", replaces=(1,), admin_state="disabled")
    done = polled().apply(doc(devices=[heir]))
    assert "hirdir replaced it with r2, which waits; until then it stays stopped" in noted(
        done, "r1"
    )


def test_cfg018_the_new_hardware_ended_too() -> None:
    """CFG-018, row 5: vakr never saw R2. There is no box to tick, and the device is retired.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    for reason, now in (("deleted", AdminState.RETIRED), ("not_shared", AdminState.DISABLED)):
        world = polled()
        ends = [tomb("device", 1, "replaced", 2), tomb("device", 2, reason)]
        done = world.apply(doc(tombstones=ends))
        assert world.device("r1").admin_state is now
        assert noted(done, "r1") == []


def test_meta020_an_adopted_device_goes_on_under_the_key_of_its_heir() -> None:
    """META-020, E.43 #33: hirdir replaced the hardware while vakr was on its own.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    world = World()
    world.store(samples.device("lab", hid=UUID(H(1)), poll_address=R1, managed_by=API_MANAGED))
    was = world.device("lab")
    assert world.apply(doc()).changes == ()
    plan = world.apply(doc(devices=[device(2, "lab", R2, replaces=(1,))]))
    assert "managed by: vakr -> hirdir" in plan.changes[0].details
    now = world.device("lab")
    assert (now.id, now.hid, now.managed_by) == (was.id, UUID(H(2)), HIRDIR)


def test_e43_a_site_made_again_has_its_name_and_code() -> None:
    """E.43 #18: the old one is retired, and gives both away.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    world = World()
    world.apply(doc(sites=[site(6, "Alpha", "exa")]))
    old = world.site("Alpha").id
    world.apply(doc(sites=[site(7, "Alpha", "exa")], tombstones=[tomb("site", 6, "deleted")]))
    assert (world.site("Alpha").hid, world.site("Alpha").code) == (UUID(H(7)), "exa")
    gone = world.site(f"Alpha-{old.hex[-12:]}")
    assert (gone.id, gone.code, gone.retired) == (old, None, True)


def test_cfg018_hirdirs_own_word_ends_a_device_whose_heir_cannot_be_read() -> None:
    """CFG-018, rows 2 and 3: nothing holds back a device that is deleted or no longer shared.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    for reason, now in (("deleted", AdminState.RETIRED), ("not_shared", AdminState.DISABLED)):
        world = polled()
        heir = device(2, "r2", R2, replaces=(1,), status="asleep")
        done = world.apply(doc(devices=[heir], tombstones=[tomb("device", 1, reason)]))
        assert world.device("r1").admin_state is now
        assert noted(done, "r1") == []


def test_e43_one_line_is_enough_for_a_device_with_two_heirs_that_cannot_be_read() -> None:
    """E.43 #3: the plan says it once.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    heirs = [device(n, f"r{n}", f"192.0.2.{n}", replaces=(1,), status="asleep") for n in (2, 3)]
    assert len(noted(polled().apply(doc(devices=heirs)), "r1")) == 1


@pytest.mark.parametrize("cleared", [True, False])
def test_e43_a_closed_site_lets_go_of_a_device_that_hirdir_disabled(cleared: bool) -> None:
    """E.43: its box was cleared, or it is no longer shared. It comes back where hirdir has it.

    Args:
        cleared: Whether the box was cleared, and not a tombstone written.

    Returns:
        None

    Raises:
        None
    """
    world = polled(device(1, "r1", R1, 6), sites=[site(6, "Alpha", "exa")])
    closed = world.site("Alpha").id
    rows = [device(1, "r1", R1, status="removed")] if cleared else []
    ends = [tomb("site", 6), *([] if cleared else [tomb("device", 1, "not_shared")])]
    done = world.apply(doc(devices=rows, tombstones=ends))
    assert steps(done) == ["disable device r1", "retire site Alpha"]
    assert world.device("r1").site_id == closed  # its history says where it was
    assert world.apply(doc(tombstones=ends[:1])).changes == ()  # and later it is not spoken of
    editor = DeviceEditor(world.uow, world.clock, lambda: Checks(frozenset({"lab"})))
    editor.update(world.device("r1").id, {"comment": "In the store room."}, version=None,
                  actor="cli:netops")  # fmt: skip  # an admin can edit it still
    assert world.device("r1").comment == "In the store room."
    world.apply(doc(devices=[device(1, "r1", R1, 7)], sites=[site(7, "Beta", "exb")]))
    back = world.device("r1")
    assert (back.admin_state, back.site_id) == (AdminState.ENABLED, world.site("Beta").id)


def test_e43_a_site_stays_for_a_device_that_is_only_switched_off() -> None:
    """E.43: hirdir disabled it, and vakr's box is ticked: hirdir gives it a site first.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    world = polled(device(1, "r1", R1, 6), sites=[site(6, "Alpha", "exa")])
    off = device(1, "r1", R1, admin_state="disabled")
    done = world.apply(doc(devices=[off], tombstones=[tomb("site", 6)]))
    assert steps(done) == ["disable device r1"]
    assert noted(done, "Alpha") == ["hirdir ended it, but it stays while it holds device r1"]
