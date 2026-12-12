"""Regions added, moved, retired and restored by hand: META-014, CFG-012, E.41 #6 to #9.

Dependencies:
    pytest; ``vakr.inventory.edits``; the in-memory adapter; tests.contract samples.

Example:
    $ uv run pytest tests/unit/inventory/test_region_edits.py
"""

from dataclasses import replace
from typing import Any

import pytest

from tests.contract import contract_samples as samples
from tests.unit.query.query_testkit import Fleet
from vakr.domain.errors import ConflictError, NotFoundError
from vakr.domain.ids import RegionId, new_id
from vakr.domain.inventory import API_MANAGED
from vakr.domain.paging import PageRequest
from vakr.domain.region_tree import RegionTree
from vakr.domain.regions import MAX_REGION_CODE, Region
from vakr.inventory.edits import region_writes
from vakr.inventory.edits.ownership import FileManagedError
from vakr.inventory.edits.region_writes import RegionInUseError
from vakr.inventory.edits.regions import RegionEditor
from vakr.inventory.edits.sites import SiteEditor
from vakr.inventory.errors import InventoryError
from vakr.inventory.model import FILE_OWNER


@pytest.fixture
def fleet() -> Fleet:
    """Open an empty store.

    Args:
        None

    Returns:
        Fleet: The store and its clock.

    Raises:
        None
    """
    return Fleet()


def editor(fleet: Fleet) -> RegionEditor:
    """Return the region editor over a store.

    Args:
        fleet: The store.

    Returns:
        RegionEditor: The editor.

    Raises:
        None
    """
    return RegionEditor(fleet.uow, fleet.clock)


def add(fleet: Fleet, name: str, **fields: Any) -> Region:
    """Add a region by hand.

    Args:
        fleet: The store.
        name: Its name.
        **fields: Its other fields.

    Returns:
        Region: The stored region.

    Raises:
        None
    """
    return editor(fleet).create({"name": name, **fields}, actor="alice").region


def refused(fleet: Fleet, region: Region, **changes: Any) -> list[tuple[str, str]]:
    """Make a change that must be refused, and prove that it wrote nothing.

    Args:
        fleet: The store.
        region: The region.
        **changes: The fields.

    Returns:
        list[tuple[str, str]]: Each problem's field and reason.

    Raises:
        AssertionError: If the change is accepted or stored.
    """
    with pytest.raises(InventoryError) as caught:
        editor(fleet).update(region.id, changes, version=None, actor="alice")
    with fleet.uow() as uow:
        assert uow.regions.get(region.id) == region
    return [(i.path, i.reason) for i in caught.value.issues]


def test_meta014_an_admin_adds_moves_retires_and_restores_a_region(fleet: Fleet) -> None:
    """META-014, META-009, SEC-018, DB-003: API-managed, versioned, audited, nothing for nothing.

    Args:
        fleet: The store.

    Returns:
        None

    Raises:
        None
    """
    regions = editor(fleet)
    top = add(fleet, "Americas", code="AM")
    made = regions.create({"name": "Central", "parent": "am", "description": "x"}, actor="alice",
                          request_id="r1")  # fmt: skip
    inner = made.region
    assert (inner.parent_id, inner.managed_by, inner.version) == (top.id, API_MANAGED, 1)
    assert made.changes == ("created", "parent: none -> Americas", "description changed")
    found = regions.get(top.id)
    assert found is not None
    assert (found.parent, found.sites, found.regions) == (None, 0, 1)
    moved = regions.update(inner.id, {"parent": None, "code": "C"}, version=1, actor="bob")
    assert moved.changes == ("code: none -> C", "parent: Americas -> none")
    assert regions.update(inner.id, {"code": "C"}, version=2, actor="bob").changes == ()
    gone = regions.retire(inner.id, version=2, actor="bob")
    assert (gone.region.retired, gone.region.version) == (True, 3)
    assert regions.retire(inner.id, version=3, actor="bob").changes == ()
    back = regions.update(inner.id, {"retired": False}, version=3, actor="bob")
    assert back.changes == ("retired: True -> False",)
    with pytest.raises(ConflictError):
        regions.update(inner.id, {"code": None}, version=1, actor="bob")
    with pytest.raises(NotFoundError):
        regions.update(RegionId(new_id(RegionId)), {"code": None}, version=1, actor="bob")
    assert regions.get(RegionId(new_id(RegionId))) is None
    with fleet.uow() as uow:
        events = uow.audit.list_page(PageRequest()).items
    assert sorted(e.action for e in events) == [
        "region.create", "region.create", "region.retire", "region.update", "region.update",
    ]  # fmt: skip
    assert {e.request_id for e in events} == {None, "r1"}


@pytest.mark.parametrize(
    ("fields", "at", "why"),
    [
        ({}, "name", "required"),
        ({"name": "US > South"}, "name", "'>'"),
        ({"name": "x" * 256}, "name", "1-255"),
        ({"name": "x", "code": "c" * (MAX_REGION_CODE + 1)}, "code", "1-40"),
        ({"name": "x", "parent": "Nowhere"}, "parent", "no region 'Nowhere'"),
        ({"name": "x", "parent": "Old"}, "parent", "region 'Old' is retired"),
        ({"name": "AMERICAS"}, "name", "already region Americas"),
        ({"name": "x", "uuid": str(new_id(RegionId))}, "uuid", "not an editable field"),
    ],
)
def test_cfg012_a_region_that_breaks_a_rule_is_not_added(
    fleet: Fleet, fields: dict[str, Any], at: str, why: str
) -> None:
    """CFG-012, E.41: each refusal names the field and the reason.

    Args:
        fleet: The store.
        fields: The new region.
        at: The refused field.
        why: A part of the reason.

    Returns:
        None

    Raises:
        None
    """
    add(fleet, "Americas")
    fleet.add("regions", samples.region("Old", retired=True))
    with pytest.raises(InventoryError) as caught:
        editor(fleet).create(fields, actor="alice")
    (issue,) = caught.value.issues
    assert issue.path == at
    assert why in issue.reason


def test_cfg012_a_move_is_checked_as_a_whole(fleet: Fleet) -> None:
    """CFG-012, E.41 #7: a loop, a 17th level below the moved region, and a taken name.

    Args:
        fleet: The store.

    Returns:
        None

    Raises:
        None
    """
    chain = [add(fleet, "L1")]
    for level in range(2, 16):
        chain.append(add(fleet, f"L{level}", parent=str(chain[-1].id)))
    moved = add(fleet, "M1")
    add(fleet, "M2", parent="M1")
    ((at, why),) = refused(fleet, chain[0], parent="L15")
    assert (at, "inside itself" in why) == ("parent", True)
    ((at, why),) = refused(fleet, chain[0], parent="L1")
    assert (at, "inside itself" in why) == ("parent", True)
    ((at, why),) = refused(fleet, moved, parent="L15")
    assert (at, "this makes 17" in why) == ("parent", True)
    add(fleet, "m1", parent="L1")
    ((at, why),) = refused(fleet, moved, parent="L1")
    assert (at, "L1 > m1" in why) == ("name", True)


def test_meta009_a_region_with_something_in_use_is_not_retired(fleet: Fleet) -> None:
    """E.41 #8: 409 with the counts; retired sites and regions inside don't hold it.

    Args:
        fleet: The store.

    Returns:
        None

    Raises:
        None
    """
    regions, sites = editor(fleet), SiteEditor(fleet.uow, fleet.clock)
    top, inner = add(fleet, "Americas"), add(fleet, "Central", parent="Americas")
    site = sites.create({"name": "dal1", "region": "Americas"}, actor="alice").site
    with pytest.raises(RegionInUseError) as caught:
        regions.retire(top.id, version=1, actor="alice")
    assert (caught.value.sites, caught.value.regions) == (1, 1)
    sites.retire(site.id, version=1, actor="alice")
    regions.retire(inner.id, version=1, actor="alice")
    assert regions.retire(top.id, version=1, actor="alice").region.retired
    for field, restore in (
        ("parent", lambda: regions.update(inner.id, {"retired": False}, version=2, actor="a")),
        ("region", lambda: sites.update(site.id, {"retired": False}, version=2, actor="a")),
    ):
        with pytest.raises(InventoryError) as blocked:
            restore()
        (issue,) = blocked.value.issues
        assert issue.path == field
        assert "Americas" in issue.reason
        assert "retired: restore it first" in issue.reason


def test_meta008_a_file_managed_region_is_read_only(fleet: Fleet) -> None:
    """META-008, E.41 #9: the refusal names the file and fields; a site by hand may be in it.

    Args:
        fleet: The store.

    Returns:
        None

    Raises:
        None
    """
    filed = fleet.add("regions", samples.region("EMEA", managed_by=FILE_OWNER))
    with pytest.raises(FileManagedError) as caught:
        editor(fleet).update(filed.id, {"code": "EU", "description": "x"}, version=1, actor="a")
    assert caught.value.fields == ("code", "description")
    made = SiteEditor(fleet.uow, fleet.clock).create({"name": "fra1", "region": "EMEA"}, actor="a")
    assert made.site.region_id == filed.id


def test_e41_a_stored_name_with_the_separator_stays(fleet: Fleet) -> None:
    """E.41 #6: an old name with ``>`` blocks no other change; a new one is refused.

    Args:
        fleet: The store.

    Returns:
        None

    Raises:
        None
    """
    old = fleet.add("regions", samples.region("US > South"))
    site = fleet.add("sites", samples.site("lab > 1", region_id=old.id))
    sites = SiteEditor(fleet.uow, fleet.clock)
    assert editor(fleet).update(old.id, {"code": "US"}, version=1, actor="a").region.code == "US"
    assert sites.update(site.id, {"code": "L1"}, version=1, actor="a").site.code == "L1"
    with pytest.raises(InventoryError) as caught:
        sites.update(site.id, {"name": "lab > 2"}, version=2, actor="a")
    assert [i.path for i in caught.value.issues] == ["name"]


def test_meta010_a_rename_warns_when_the_file_names_places_inside(fleet: Fleet) -> None:
    """META-010, E.41: a name in the path of a file-managed site changed; another field warns not.

    Args:
        fleet: The store.

    Returns:
        None

    Raises:
        None
    """
    top, inner = add(fleet, "Americas"), add(fleet, "Central", parent="Americas")
    fleet.add("sites", samples.site("dal1", region_id=inner.id, managed_by=FILE_OWNER))
    assert editor(fleet).update(top.id, {"code": "AM"}, version=1, actor="a").warnings == ()
    (warning,) = editor(fleet).update(top.id, {"name": "Amer"}, version=2, actor="a").warnings
    assert (warning.path, "1 site(s) of the file" in warning.reason) == ("name", True)
    assert "'Americas > Central'" in warning.reason


def test_e41_the_thousandth_region_is_the_last(
    fleet: Fleet, monkeypatch: pytest.MonkeyPatch
) -> None:
    """E.41: a region above the bound is refused; one that exists can still change.

    Args:
        fleet: The store.
        monkeypatch: Lowers the bound.

    Returns:
        None

    Raises:
        None
    """
    monkeypatch.setattr(region_writes, "MAX_REGIONS", 2)
    first = add(fleet, "A")
    add(fleet, "B")
    with pytest.raises(InventoryError, match="at most 2 regions"):
        add(fleet, "C")
    assert editor(fleet).update(first.id, {"name": "AA"}, version=1, actor="a").region.name == "AA"


def test_meta014_damaged_data_can_be_repaired_and_described(fleet: Fleet) -> None:
    """E.41: a stored loop blocks no change of another field, and a move out of it is allowed.

    Args:
        fleet: The store.

    Returns:
        None

    Raises:
        None
    """
    a = fleet.add("regions", samples.region("A"))
    b = fleet.add("regions", samples.region("B", parent_id=a.id))
    with fleet.uow() as uow:
        looped = uow.regions.update(replace(a, parent_id=b.id), writer=API_MANAGED)
        uow.commit()
    regions = editor(fleet)
    assert regions.update(b.id, {"description": "x"}, version=1, actor="a").changes
    assert regions.update(looped.id, {"parent": None}, version=2, actor="a").changes
    with fleet.uow() as uow:
        tree = RegionTree(uow.regions.list_page(PageRequest()).items)
    assert tree.names(b.id) == ("A", "B")
