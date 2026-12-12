"""Sites name a stored region and keep an optional code, in every writer: META-014, META-015.

Dependencies:
    pytest; vakr.inventory; the in-memory adapter; tests.contract samples.

Example:
    $ uv run pytest tests/unit/inventory/test_site_regions.py
"""

from dataclasses import replace

import pytest

from tests.contract import contract_samples as samples
from tests.unit.inventory.bulk_fixtures import CHECKS, CLOCK, plan_text, toml_doc
from vakr.adapters.memory import memory_uow_factory
from vakr.domain.inventory import API_MANAGED
from vakr.domain.regions import Region
from vakr.inventory.apply import apply_inventory
from vakr.inventory.edits.device_bulk import DeviceBulkEditor
from vakr.inventory.edits.devices import DeviceEditor
from vakr.inventory.edits.regions import RegionEditor
from vakr.inventory.edits.sites import SiteEditor
from vakr.inventory.errors import InventoryError
from vakr.inventory.export_data import load_export
from vakr.inventory.export_render import export_toml
from vakr.inventory.snapshot import EMPTY, load_snapshot
from vakr.inventory.validate import validate
from vakr.ports.metadata import MetadataUnitOfWorkFactory

AMERICAS = samples.region("Americas", code="AM")
CENTRAL = samples.region("Central", parent_id=AMERICAS.id)
EMEA = samples.region("EMEA")
CENTRAL_EU = samples.region("Central", parent_id=EMEA.id)
OLD = samples.region("Old", retired=True)


def stored(*regions: Region) -> MetadataUnitOfWorkFactory:
    """Open a store that holds regions.

    Args:
        *regions: The regions, parents first.

    Returns:
        MetadataUnitOfWorkFactory: The store.

    Raises:
        None
    """
    factory = memory_uow_factory()
    with factory() as uow:
        for region in regions:
            uow.regions.add(region)
        uow.commit()
    return factory


def site_file(region: str, code: str = "") -> str:
    """Write an ``inventory.toml`` with one site.

    Args:
        region: The site's region.
        code: A ``code`` line, or nothing.

    Returns:
        str: The TOML text.

    Raises:
        None
    """
    return f'config_version = 3\n[[sites]]\nname = "lab"\nregion = "{region}"\n{code}'


def device_file(site: str) -> str:
    """Write an ``inventory.toml`` with one device.

    Args:
        site: The text that names its site.

    Returns:
        str: The TOML text.

    Raises:
        None
    """
    return ('config_version = 3\n[[devices]]\nname = "r1"\naddress = "192.0.2.1"\n'
            f'reachability = "icmp_only"\nsite = "{site}"\n')  # fmt: skip


def test_cfg013_the_file_names_a_stored_region_in_any_form() -> None:
    """CFG-013, E.41 #5: a path and an export's form of one region are no change.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    factory = stored(AMERICAS, CENTRAL, EMEA, CENTRAL_EU)
    plan, _ = apply_inventory(
        factory, toml_doc(site_file("americas > central")), CHECKS, "a", CLOCK
    )
    assert plan.summary == "1 create"
    with factory() as uow:
        site = samples.site_named(uow, "lab")
        text = export_toml(load_export(uow, "file"), None)
    assert site is not None
    assert (site.region_id, site.code) == (CENTRAL.id, None)  # a blank code stays blank
    assert 'region = "Americas > Central"' in text
    assert "code =" not in text
    for same in (site_file("Americas>CENTRAL"), text):
        plan, _ = apply_inventory(factory, toml_doc(same), CHECKS, "a", CLOCK)
        assert plan.summary == "no changes"
    assert plan_text(factory, text.encode(), "bulk.toml") == ["bulk.toml: no changes"]


@pytest.mark.parametrize(
    ("region", "why"),
    [
        ("APAC", "no region 'APAC'"),
        ("Old", "region 'Old' is retired"),
        ("Central", "'Central' matches 2 regions: Americas > Central, EMEA > Central"),
    ],
)
def test_cfg013_a_region_that_cannot_be_used_is_refused(region: str, why: str) -> None:
    """CFG-013: the file and a manual edit refuse it at ``region``, with the reason.

    Args:
        region: The reference.
        why: The start of the reason.

    Returns:
        None

    Raises:
        None
    """
    factory = stored(AMERICAS, CENTRAL, EMEA, CENTRAL_EU, OLD)
    with pytest.raises(InventoryError) as by_file:
        apply_inventory(factory, toml_doc(site_file(region)), CHECKS, "a", CLOCK)
    with pytest.raises(InventoryError) as by_hand:
        SiteEditor(factory, CLOCK).create({"name": "lab", "region": region}, actor="a")
    assert [i.path for i in by_file.value.issues] == ["sites[0].region"]
    assert [i.path for i in by_hand.value.issues] == ["region"]
    for refused in (by_file, by_hand):
        assert refused.value.issues[0].reason.startswith(why)


def test_e41_a_region_is_judged_only_where_storage_was_read() -> None:
    """E.41 #9: ``vakr config validate`` reads no storage, so it can't call a region missing.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    doc = toml_doc(site_file("Americas"))
    assert validate(doc, EMPTY, CHECKS).problems == ()
    with stored()() as uow:
        (found,) = validate(doc, load_snapshot(uow, doc), CHECKS).problems
    assert (found.path, found.reason) == ("sites[0].region", "no region 'Americas'")


def test_meta015_a_code_another_site_has_is_refused() -> None:
    """META-015: by hand at ``code``, without regard to case; twice in a file at the second.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    factory = stored()
    sites = SiteEditor(factory, CLOCK)
    sites.create({"name": "dal1", "code": "DAL1"}, actor="a")
    other = sites.create({"name": "dal2"}, actor="a").site
    for refused in (
        lambda: sites.create({"name": "dal3", "code": "dal1"}, actor="a"),
        lambda: sites.update(other.id, {"code": "Dal1"}, version=1, actor="a"),
    ):
        with pytest.raises(InventoryError) as caught:
            refused()
        (issue,) = caught.value.issues
        assert issue.path == "code"
        assert "already the code of site" in issue.reason
    twice = (
        'config_version = 3\n[[sites]]\nname = "a"\ncode = "X"\n[[sites]]\nname = "b"\ncode = "x"\n'
    )
    with pytest.raises(InventoryError) as caught:
        apply_inventory(factory, toml_doc(twice), CHECKS, "a", CLOCK)
    assert [i.path for i in caught.value.issues] == ["sites[1].code"]


def test_e41_a_retired_site_in_a_retired_region_can_still_be_changed() -> None:
    """E.41 #8: a site that keeps its region is not refused because that region is retired.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    factory = stored(AMERICAS)
    site = samples.site("lab", region_id=AMERICAS.id, retired=True)
    with factory() as uow:
        uow.sites.add(site)
        uow.regions.update(replace(AMERICAS, retired=True), writer=API_MANAGED)
        uow.commit()
    sites = SiteEditor(factory, CLOCK)
    changed = sites.update(site.id, {"description": "closed"}, version=1, actor="a")
    assert (changed.site.region_id, changed.changes) == (AMERICAS.id, ("description changed",))


def test_cfg013_a_device_names_one_of_two_sites_by_code_path_or_uuid() -> None:
    """CFG-013, E.41 #5: by hand, one at a time and in bulk; the bare name is refused at ``site``.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    factory = stored(AMERICAS, EMEA)
    sites = SiteEditor(factory, CLOCK)
    one = sites.create({"name": "lab", "region": "AM", "code": "L1"}, actor="a")
    two = sites.create({"name": "lab", "region": "EMEA"}, actor="a")
    assert one.warnings == ()
    (warning,) = two.warnings
    assert (warning.path, "Americas > lab" in warning.reason) == ("name", True)
    devices = DeviceEditor(factory, CLOCK, lambda: CHECKS)
    base = {"name": "r1", "address": "192.0.2.1", "reachability": "icmp_only"}
    with pytest.raises(InventoryError, match="matches 2 sites: Americas > lab, EMEA > lab"):
        devices.create({**base, "site": "lab"}, actor="a")
    made = devices.create({**base, "site": str(two.site.id)}, actor="a").stored
    key = made.device.id
    assert (made.device.site_id, made.site) == (two.site.id, "EMEA > lab")
    for same in (str(two.site.id), "emea>lab", " EMEA > lab "):
        kept = devices.update(key, {"site": same}, version=1, actor="a")
        assert kept.changes == ()
    moved = devices.update(key, {"site": "l1"}, version=1, actor="a")
    assert moved.changes == ("site: EMEA > lab -> L1",)
    bulk = DeviceBulkEditor(factory, CLOCK, lambda: CHECKS)
    assert bulk.move([key], str(two.site.id), actor="a").changed == (key,)
    assert bulk.move([key], "EMEA > lab", actor="a").unchanged == (key,)
    with pytest.raises(InventoryError) as caught:
        bulk.move([key], "lab", actor="a")
    assert [i.path for i in caught.value.issues] == ["site"]


def test_meta015_a_site_name_is_free_in_another_region() -> None:
    """META-015: by hand, a name is refused in its own region only, and names the other site.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    sites = SiteEditor(stored(AMERICAS, EMEA), CLOCK)
    sites.create({"name": "lab", "region": "AM"}, actor="a")
    other = sites.create({"name": "lab", "region": "EMEA"}, actor="a").site
    for refused in (
        lambda: sites.create({"name": "lab", "region": "Americas"}, actor="a"),
        lambda: sites.update(other.id, {"region": "AM"}, version=1, actor="a"),
    ):
        with pytest.raises(InventoryError, match="already the name of site Americas > lab"):
            refused()


@pytest.mark.parametrize(
    "said", ["Americas > Central > lab", "L1", "lab"], ids=["path", "code", "name"]
)
def test_meta010_an_edit_warns_when_a_text_of_the_file_stops_working(said: str) -> None:
    """META-010, E.41: whatever text the file uses, the edit that breaks it says so.

    Args:
        said: The text by which the file names the site.

    Returns:
        None

    Raises:
        None
    """
    factory = stored(AMERICAS, CENTRAL, EMEA)
    sites, regions = SiteEditor(factory, CLOCK), RegionEditor(factory, CLOCK)
    lab = sites.create({"name": "lab", "code": "L1", "region": "Central"}, actor="a").site
    other = sites.create({"name": "other"}, actor="a").site
    apply_inventory(factory, toml_doc(device_file(said)), CHECKS, "a", CLOCK)
    quiet = regions.update(CENTRAL.id, {"description": "x"}, version=None, actor="a")
    assert quiet.warnings == ()
    middle = {"name": "Middle"}
    found = {
        "Americas > Central > lab": regions.update(CENTRAL.id, middle, version=None, actor="a"),
        "L1": sites.update(other.id, {"name": "L1"}, version=None, actor="a"),
        "lab": sites.update(other.id, {"code": "LAB"}, version=None, actor="a"),
    }
    for text, record in found.items():
        (warning,) = [w for w in record.warnings if "inventory.toml" in w.reason]
        assert repr(text) in warning.reason
        assert "1 device(s)" in warning.reason
    with pytest.raises(InventoryError):
        apply_inventory(factory, toml_doc(device_file(said)), CHECKS, "a", CLOCK)
    (named,) = [w for w in found["lab"].warnings if "inventory.toml" in w.reason]
    working = named.reason.rpartition("write '")[2].partition("'")[0]
    apply_inventory(factory, toml_doc(device_file(working)), CHECKS, "a", CLOCK)
    with factory() as uow:
        device = uow.devices.get_by_name("r1")
    assert device is not None
    assert device.site_id == lab.id


def test_meta010_an_edit_warns_about_the_regions_and_sites_of_the_file() -> None:
    """META-010: a file's site and region that name a changed region count too; by hand ones don't.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    factory = stored(AMERICAS)
    text = ('config_version = 3\n[[regions]]\nname = "Filed"\nparent = "Americas"\n'
            '[[sites]]\nname = "s"\nregion = "AM"\n')  # fmt: skip
    apply_inventory(factory, toml_doc(text), CHECKS, "a", CLOCK)
    regions, sites = RegionEditor(factory, CLOCK), SiteEditor(factory, CLOCK)
    sites.create({"name": "by hand", "region": "AM"}, actor="a")
    (warning,) = regions.update(AMERICAS.id, {"name": "Amer"}, version=None, actor="a").warnings
    assert warning.path == "name"
    assert "'Americas'" in warning.reason
    assert "1 region(s) and 1 site(s)" in warning.reason
    (warning,) = regions.update(AMERICAS.id, {"code": None}, version=None, actor="a").warnings
    assert warning.path == "code"
    assert "'AM'" in warning.reason
    assert regions.create({"name": "New"}, actor="a").warnings == ()
    (warning,) = regions.create({"name": "Amer", "parent": "Filed"}, actor="a").warnings
    assert "'Amer'" in warning.reason  # the new region makes the old text fit two
