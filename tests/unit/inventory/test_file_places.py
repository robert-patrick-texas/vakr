"""Regions and sites declared in a file: META-010, META-014, META-015, CFG-012, CFG-013, E.41.

Dependencies:
    pytest; vakr.inventory; the in-memory and SQLite adapters.

Example:
    $ uv run pytest tests/unit/inventory/test_file_places.py
"""

import tomllib
from collections.abc import Iterator
from pathlib import Path

import pytest

from tests.contract import contract_samples as samples
from tests.unit.adapters.sqlite.sqlite_testkit import factory, migrated_store
from tests.unit.inventory.bulk_fixtures import CHECKS, CLOCK, apply_raw, plan_text, toml_doc
from vakr.domain.ids import RegionId, SiteId
from vakr.domain.inventory import API_MANAGED, Site
from vakr.domain.paging import PageRequest
from vakr.domain.region_tree import RegionTree
from vakr.domain.regions import Region
from vakr.inventory.apply import apply_inventory
from vakr.inventory.errors import InventoryError
from vakr.inventory.export_data import load_export
from vakr.inventory.export_render import export_toml
from vakr.inventory.model import FILE_OWNER
from vakr.inventory.render import plan_lines
from vakr.inventory.snapshot import EMPTY
from vakr.inventory.validate import validate
from vakr.ports.metadata import MetadataUnitOfWorkFactory

NESTED = """
[[regions]]
name = "Central"
parent = "americas"
[[regions]]
name = "Central"
parent = "EMEA"
code = "EU-C"
[[regions]]
name = "EMEA"
[[regions]]
name = "Americas"
code = "AM"
[[sites]]
name = "lab"
region = "Americas > Central"
[[sites]]
name = "lab"
region = "eu-c"
[[devices]]
name = "sw1"
address = "192.0.2.1"
reachability = "icmp_only"
site = "EMEA > Central > lab"
"""
"""Parents declared after the regions inside them, and two sites of one name."""


@pytest.fixture
def store(tmp_path: Path) -> Iterator[MetadataUnitOfWorkFactory]:
    """Open an empty SQLite store, where unique keys apply to each write.

    Args:
        tmp_path: Directory for the database.

    Yields:
        MetadataUnitOfWorkFactory: Opens units of work on it.

    Returns:
        Iterator[MetadataUnitOfWorkFactory]: The factory, once.

    Raises:
        None
    """
    opened = migrated_store(tmp_path / "metadata.db")
    yield factory(opened)
    opened.close()


def apply(store: MetadataUnitOfWorkFactory, text: str) -> list[str]:
    """Apply a file and return the lines of its plan.

    Args:
        store: The store.
        text: The file.

    Returns:
        list[str]: The plan.

    Raises:
        InventoryError: If the file is refused.
    """
    text = text if "config_version" in text else f"config_version = 3\n{text}"
    return plan_lines(apply_inventory(store, toml_doc(text), CHECKS, "cli:a", CLOCK)[0])


def problems(store: MetadataUnitOfWorkFactory, text: str) -> list[str]:
    """Return the problems of a file that must be refused, as ``path: reason`` lines.

    Args:
        store: The store.
        text: The file.

    Returns:
        list[str]: The lines.

    Raises:
        AssertionError: If the file is accepted.
    """
    with pytest.raises(InventoryError) as caught:
        apply(store, text)
    return [str(i) for i in caught.value.issues]


def places(store: MetadataUnitOfWorkFactory) -> tuple[RegionTree, dict[str, Site]]:
    """Read every region, and every site by its path.

    Args:
        store: The store.

    Returns:
        tuple[RegionTree, dict[str, Site]]: The regions and the sites.

    Raises:
        None
    """
    with store() as uow:
        tree = RegionTree(uow.regions.list_page(PageRequest()).items)
        sites = uow.sites.list_page(PageRequest()).items
    return tree, {"/".join((*tree.names(s.region_id), s.name)): s for s in sites}


def test_meta014_a_file_declares_nested_regions_in_any_order(
    store: MetadataUnitOfWorkFactory,
) -> None:
    """META-014, CFG-013: parents may come later; a path tells sites of one name apart.

    Args:
        store: The store.

    Returns:
        None

    Raises:
        None
    """
    assert apply(store, NESTED) == [
        "inventory.toml: 7 create",
        "  create region Americas: at the top",
        "  create region Central: in Americas",
        "  create region EMEA: at the top",
        "  create region Central: in EMEA",
        "  create site lab: no code; region Americas > Central",
        "  create site lab: no code; region EU-C",
        "  create device sw1: 192.0.2.1 at site EMEA > Central > lab",
    ]
    _, sites = places(store)
    assert set(sites) == {"Americas/Central/lab", "EMEA/Central/lab"}
    with store() as uow:
        device = uow.devices.get_by_name("sw1")
        text = export_toml(load_export(uow, "file"), None)
    assert device is not None
    assert device.site_id == sites["EMEA/Central/lab"].id
    assert sites["EMEA/Central/lab"].managed_by == FILE_OWNER
    assert apply(store, NESTED) == ["inventory.toml: no changes"]
    for again in (text, text.replace('parent = "Americas"', 'parent = "AM"')):
        assert apply(store, again) == ["inventory.toml: no changes"]
    assert plan_text(store, text.encode(), "bulk.toml") == ["bulk.toml: no changes"]


def test_meta010_an_export_rebuilds_the_places_in_an_empty_store(
    store: MetadataUnitOfWorkFactory, tmp_path: Path
) -> None:
    """META-010: an export, imported elsewhere, gives the same IDs, paths, and codes.

    Args:
        store: The store.
        tmp_path: Directory for the second database.

    Returns:
        None

    Raises:
        None
    """
    apply(store, NESTED)
    with store() as uow:
        text = export_toml(load_export(uow, "all"), None)
    other = migrated_store(tmp_path / "other.db")
    apply_raw(factory(other), text.encode(), "bulk.toml")
    here, there = places(store), places(factory(other))
    other.close()
    assert {r.id: here[0].names(r.id) for r in here[0].regions} == {
        r.id: there[0].names(r.id) for r in there[0].regions}  # fmt: skip
    assert {k: s.id for k, s in here[1].items()} == {k: s.id for k, s in there[1].items()}


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ('[[regions]]\nname = "A"\nparent = "B"\n[[regions]]\nname = "B"\nparent = "A"\n',
         ["regions[0].parent: the parents form a loop", "regions[1].parent: the parents form"]),
        ('[[regions]]\nname = "A"\nparent = "X"\n', ["regions[0].parent: no region 'X'"]),
        ('[[regions]]\nname = "A"\n[[regions]]\nname = "a"\n', ["already region"] * 2),
        ('[[regions]]\nname = "A > B"\n', ["regions[0].name: must not contain '>'"]),
        ('[[regions]]\nname = "A"\ncode = "N"\n[[regions]]\nname = "B"\ncode = "n"\n'
         '[[sites]]\nname = "s"\nregion = "N"\n', ["sites[0].region: 'N' matches 2 regions: A, B"]),
        ('[[sites]]\nname = "s"\n[[sites]]\nname = "s"\n',
         ["sites[1].name: site name already used by sites[0]"]),
        ('[[sites]]\nname = "s > t"\n', ["sites[0].name: must not contain '>'"]),
        ('[[sites]]\nname = "s"\nregion = "X"\n', ["sites[0].region: no region 'X'"]),
    ],
)  # fmt: skip
def test_cfg012_each_problem_is_reported_at_its_entry(
    store: MetadataUnitOfWorkFactory, text: str, expected: list[str]
) -> None:
    """CFG-012, CFG-013, CFG-004: the place and the reason, and nothing is written.

    Args:
        store: The store.
        text: The file.
        expected: A part of each problem, in order.

    Returns:
        None

    Raises:
        None
    """
    found = problems(store, text)
    assert len(found) == len(expected), found
    assert all(part in line for part, line in zip(expected, found, strict=True)), found
    assert places(store)[0].regions == ()


def test_cfg012_sixteen_levels_in_one_file_are_the_most(store: MetadataUnitOfWorkFactory) -> None:
    """CFG-012: a file may nest 16 regions, the innermost first; a 17th is refused.

    Args:
        store: The store.

    Returns:
        None

    Raises:
        None
    """

    def nested(levels: int) -> str:
        """Write nested regions, the innermost one first.

        Args:
            levels: How many.

        Returns:
            str: The file.

        Raises:
            None
        """
        return "".join(f'[[regions]]\nname = "L{n}"\n' + (f'parent = "L{n - 1}"\n' if n > 1 else "")
                       for n in range(levels, 0, -1))  # fmt: skip

    (line,) = problems(store, nested(17))
    assert line.startswith("regions[0].parent: ")
    assert "this makes 17" in line
    assert apply(store, nested(16))[0] == "inventory.toml: 16 create"


def test_meta014_a_moved_region_or_site_stays_the_same_record(
    store: MetadataUnitOfWorkFactory,
) -> None:
    """META-001: without a UUID, a file moves a record whose name it has once; IDs stay.

    Args:
        store: The store.

    Returns:
        None

    Raises:
        None
    """
    before = ('[[regions]]\nname = "A"\n[[regions]]\nname = "B"\n[[regions]]\nname = "C"\n'
              'parent = "A"\n[[sites]]\nname = "s"\nregion = "A"\n')  # fmt: skip
    apply(store, before)
    tree, sites = places(store)
    after = before.replace('name = "C"\nparent = "A"', 'name = "c"\nparent = "B"').replace(
        'region = "A"', 'region = "C"')  # fmt: skip
    assert apply(store, after) == [
        "inventory.toml: 2 update, 2 unchanged",
        "  update region c: name: C -> c; parent: A -> B",
        "  update site s: region: A -> c",
    ]
    moved, now = places(store)
    assert {r.id for r in moved.regions} == {r.id for r in tree.regions}
    assert now["B/c/s"].id == sites["A/s"].id


CODES = ('[[sites]]\nname = "dallas"\ncode = "DAL1"\n', '[[sites]]\nname = "zeta"\ncode = "Z1"\n')


def test_meta015_two_sites_swap_codes_in_one_file(store: MetadataUnitOfWorkFactory) -> None:
    """META-015: each record is written alone, so changed codes first move out of the way.

    Args:
        store: The store.

    Returns:
        None

    Raises:
        None
    """
    apply(store, "".join(CODES))
    ids = {k: s.id for k, s in places(store)[1].items()}
    swapped = "".join(CODES).replace("DAL1", "x").replace("Z1", "dal1").replace('"x"', '"Z1"')
    assert apply(store, swapped) == [
        "inventory.toml: 2 update",
        "  update site dallas: code: DAL1 -> Z1",
        "  update site zeta: code: Z1 -> dal1",
    ]
    sites = places(store)[1]
    assert {k: s.code for k, s in sites.items()} == {"dallas": "Z1", "zeta": "dal1"}
    assert {k: s.id for k, s in sites.items()} == ids
    assert apply(store, swapped) == ["inventory.toml: no changes"]


def test_meta014_names_of_sites_and_regions_swap_in_one_file(
    store: MetadataUnitOfWorkFactory,
) -> None:
    """META-001, META-014: by UUID, two sites and two regions exchange names; the rest stays.

    Args:
        store: The store.

    Returns:
        None

    Raises:
        None
    """
    text = "".join(
        f'[[{kind}]]\nname = "{name}"\nuuid = "01900000-0000-7000-8000-0000000000{n}"\n'
        for kind, name, n in (("regions", "A", "a1"), ("regions", "B", "b1"),
                              ("sites", "s", "a2"), ("sites", "t", "b2"))
    )  # fmt: skip
    apply(store, text)
    tree, sites = places(store)
    other = text
    for one, two in (("A", "B"), ("s", "t")):
        other = other.replace(f'"{one}"', '"_"').replace(f'"{two}"', f'"{one}"')
        other = other.replace('"_"', f'"{two}"')
    assert apply(store, other)[0] == "inventory.toml: 4 update"
    after, now = places(store)
    assert {after.names(r.id)[0]: r.id for r in after.regions} == {
        {"A": "B", "B": "A"}[r.name]: r.id for r in tree.regions}  # fmt: skip
    assert (now["s"].id, now["t"].id) == (sites["t"].id, sites["s"].id)


@pytest.mark.parametrize("owner", [FILE_OWNER, API_MANAGED], ids=["left the file", "by hand"])
def test_meta015_a_code_of_a_site_outside_the_file_is_refused_before_the_apply(
    store: MetadataUnitOfWorkFactory, owner: samples.ManagedBy
) -> None:
    """META-015, CFG-004: validate and the import's plan name the other site and the way out.

    Args:
        store: The store.
        owner: Who manages the site that has the code.

    Returns:
        None

    Raises:
        None
    """
    zeta = samples.site("zeta", code="DAL1", managed_by=owner)
    with store() as uow:
        uow.sites.add(zeta)
        uow.commit()
    (line,) = problems(store, CODES[0].replace("DAL1", "dal1"))
    assert line.startswith("sites[0].code: ")
    assert "zeta" in line
    assert str(zeta.id) in line
    with pytest.raises(InventoryError, match=r"sites\[0\]\.code: .*zeta"):
        plan_text(store, ("config_version = 3\n" + CODES[0]).encode(), "bulk.toml")
    if owner == FILE_OWNER:  # both ways out that the message names
        assert "uuid" in line
        assert apply(store, f'{CODES[0]}uuid = "{zeta.id}"\n')[1] == (
            "  update site dallas: name: zeta -> dallas")  # fmt: skip
        assert apply(store, CODES[0] + '[[sites]]\nname = "zeta"\n')[0].endswith("1 unchanged")


def test_meta015_a_site_back_in_the_file_without_its_code_frees_it(
    store: MetadataUnitOfWorkFactory,
) -> None:
    """META-015: ``dallas`` is written before ``zeta`` gives up the code, and the apply works.

    Args:
        store: The store.

    Returns:
        None

    Raises:
        None
    """
    apply(store, '[[sites]]\nname = "zeta"\ncode = "DAL1"\n')
    assert apply(store, CODES[0] + '[[sites]]\nname = "zeta"\n') == [
        "inventory.toml: 1 create, 1 update",
        "  create site dallas: code DAL1",
        "  update site zeta: code: DAL1 -> none",
    ]


def test_conf008_a_region_by_hand_is_not_the_files(store: MetadataUnitOfWorkFactory) -> None:
    """CONF-008, E.41 #9: a file can't declare it, and may put a site in it.

    Args:
        store: The store.

    Returns:
        None

    Raises:
        None
    """
    region = samples.region("EMEA", managed_by=API_MANAGED)
    with store() as uow:
        uow.regions.add(region)
        uow.commit()
    (line,) = problems(store, '[[regions]]\nname = "emea"\n')
    assert line.startswith("regions[0].name: ")
    assert "CONF-008" in line
    # An old file declares what its sites name, so the person may never have written this entry.
    assert line.endswith(
        "if you wrote no such entry, put config_version = 3 at the top of the file"
    )
    apply(store, '[[sites]]\nname = "fra1"\nregion = "EMEA"\n')
    assert places(store)[1]["EMEA/fra1"].region_id == region.id


def test_meta010_an_import_changes_only_what_it_gives(store: MetadataUnitOfWorkFactory) -> None:
    """META-010: a row by name keeps the parent and the region that it leaves out.

    Args:
        store: The store.

    Returns:
        None

    Raises:
        None
    """
    top = samples.region("Americas")
    inner = samples.region("Central", parent_id=top.id)
    other = samples.region("Central", parent_id=samples.region().id)
    site = samples.site("lab", region_id=inner.id, code=None)
    with store() as uow:
        for region in (top, inner):
            uow.regions.add(region)
        uow.sites.add(site)
        uow.commit()
    raw = (b'config_version = 3\n[[regions]]\nname = "Central"\ncode = "C"\n'
           b'[[sites]]\nname = "lab"\ncode = "L1"\n')  # fmt: skip
    apply_raw(store, raw, "bulk.toml")
    tree, sites = places(store)
    assert tree.names(inner.id) == ("Americas", "Central")
    assert (sites["Americas/Central/lab"].id, sites["Americas/Central/lab"].code) == (site.id, "L1")
    with store() as uow:
        uow.regions.add(Region(other.id, "EMEA", API_MANAGED))
        uow.regions.add(Region(RegionId(samples.region().id), "Central", API_MANAGED,
                               parent_id=other.id))  # fmt: skip
        uow.sites.add(Site(SiteId(samples.site().id), "lab", None, API_MANAGED))
        uow.commit()
    with pytest.raises(InventoryError) as caught:
        apply_raw(store, raw, "bulk.toml")
    assert [i.path for i in caught.value.issues] == ["regions[0].name", "sites[0].name"]
    assert all("uuid" in i.reason for i in caught.value.issues)


def test_policy003_a_shared_site_name_warns(store: MetadataUnitOfWorkFactory) -> None:
    """POLICY-003, E.41: the second site of a name is accepted with advice, once.

    Args:
        store: The store.

    Returns:
        None

    Raises:
        None
    """
    first = '[[regions]]\nname = "A"\n[[sites]]\nname = "lab"\nregion = "A"\n'
    apply(store, first)
    second = toml_doc(first + '[[sites]]\nname = "lab"\n')
    _, findings = apply_inventory(store, second, CHECKS, "a", CLOCK)
    (warning,) = findings.warnings
    assert warning.path == "sites[1].name"
    assert "A > lab" in warning.reason
    assert apply_inventory(store, second, CHECKS, "a", CLOCK)[1].warnings == ()


def test_conf009_without_storage_an_unknown_place_is_not_judged() -> None:
    """CONF-009: a site created in the web UI may be named; what the file decides is judged.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    device = '[[devices]]\nname = "r1"\naddress = "192.0.2.1"\nreachability = "icmp_only"\nsite = '
    for text in (f'{device}"made-in-ui"\n', '[[sites]]\nname = "s"\nregion = "stored"\n',
                 '[[regions]]\nname = "r"\nparent = "stored"\n'):  # fmt: skip
        assert validate(toml_doc(f"config_version = 3\n{text}"), EMPTY, CHECKS).problems == ()
    old = validate(toml_doc('[[regions]]\nname = "US > South"\n'), EMPTY, CHECKS)
    assert (old.problems, [w.path for w in old.warnings]) == ((), ["regions[0].name"])
    twice = NESTED.replace('"EMEA > Central > lab"', '"lab"')
    (found,) = validate(toml_doc(twice), EMPTY, CHECKS).problems
    assert (found.path, "matches 2 sites" in found.reason) == ("devices[0].site", True)
    assert tomllib.loads(NESTED)
