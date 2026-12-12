"""Regions and sites declared in a file: META-010, META-014, META-015, CFG-012, CFG-013, E.41.

Dependencies:
    pytest; vakr.inventory; the in-memory and SQLite adapters.

Example:
    $ uv run pytest tests/unit/inventory/test_file_places.py
"""

from collections.abc import Iterator
from pathlib import Path

import pytest

from tests.contract import contract_samples as samples
from tests.unit.adapters.sqlite.sqlite_testkit import factory, migrated_store
from tests.unit.inventory.bulk_fixtures import CHECKS, CLOCK, apply_raw, plan_text, toml_doc
from tests.unit.inventory.test_region_races import before_write, edit
from vakr.domain.ids import RegionId, SiteId
from vakr.domain.inventory import API_MANAGED, Site
from vakr.domain.paging import PageRequest
from vakr.domain.region_tree import RegionTree
from vakr.domain.regions import Region
from vakr.inventory import placing_regions
from vakr.inventory.apply import apply_inventory
from vakr.inventory.errors import InventoryError
from vakr.inventory.export_data import load_export
from vakr.inventory.export_render import export_toml
from vakr.inventory.model import FILE_OWNER
from vakr.inventory.render import plan_lines
from vakr.inventory.snapshot import EMPTY
from vakr.inventory.validate import file_problems, validate, validate_alone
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
        "  create region Americas > Central: in Americas",
        "  create region EMEA: at the top",
        "  create region EMEA > Central: in EMEA",
        "  create site Americas > Central > lab: no code; region Americas > Central",
        "  create site EMEA > Central > lab: no code; region EU-C",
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


@pytest.mark.parametrize("extra", ["", 'time_zone = "UTC"\n'], ids=["unchanged", "changed"])
def test_meta015_an_import_compares_the_codes_that_it_leaves_out(
    store: MetadataUnitOfWorkFactory, extra: str
) -> None:
    """META-015: a row without ``code`` keeps its code, so another row can't take it.

    Args:
        store: The store.
        extra: Another field of that row.

    Returns:
        None

    Raises:
        None
    """
    apply_raw(store, b'config_version = 3\n[[sites]]\nname = "s1"\ncode = "X"\n', "bulk.toml")
    raw = f'config_version = 3\n[[sites]]\nname = "s1"\n{extra}[[sites]]\nname = "s2"\ncode = "x"\n'
    with pytest.raises(InventoryError) as caught:
        plan_text(store, raw.encode(), "bulk.toml")
    assert [str(i) for i in caught.value.issues] == [
        "sites[1].code: site code already used by sites[0]"]  # fmt: skip
    moved = raw.replace('name = "s1"\n', 'name = "s1"\ncode = ""\n')
    with pytest.raises(InventoryError):
        plan_text(store, moved.encode(), "bulk.toml")  # an empty code is not a way to clear one
    assert places(store)[1]["s1"].code == "X"


@pytest.mark.parametrize(
    ("table", "key", "place"), [("sites", "region", "lab"), ("regions", "parent", "Lab")]
)
def test_meta010_a_row_that_does_not_say_which_is_refused(
    store: MetadataUnitOfWorkFactory, table: str, key: str, place: str
) -> None:
    """META-010: with several of one name, or the name twice in the import, no new one is made.

    Args:
        store: The store.
        table: ``sites`` or ``regions``.
        key: The key that says where it is.
        place: The name.

    Returns:
        None

    Raises:
        None
    """
    head = 'config_version = 3\n[[regions]]\nname = "A"\n[[regions]]\nname = "B"\n'
    row = f'[[{table}]]\nname = "{place}"\n'
    apply_raw(store, f'{head}{row}{key} = "B"\n'.encode(), "bulk.toml")
    before = len(places(store)[1]) + len(places(store)[0].regions)
    vague = f'{row}description = "which one?"\n'
    with pytest.raises(InventoryError) as caught:
        apply_raw(store, f'config_version = 3\n{row}{key} = "A"\n{vague}'.encode(), "bulk.toml")
    assert [i.path for i in caught.value.issues] == [f"{table}[1].name"]
    assert "uuid" in caught.value.issues[0].reason
    apply_raw(store, f'{head}{row}{key} = "A"\nuuid = "{samples.site().id}"\n'.encode(), "b.toml")
    with pytest.raises(InventoryError) as caught:
        apply_raw(store, f"config_version = 3\n{vague}".encode(), "bulk.toml")
    assert [i.path for i in caught.value.issues] == [f"{table}[0].name"]
    assert f"2 stored {table}" in caught.value.issues[0].reason
    assert len(places(store)[1]) + len(places(store)[0].regions) == before + 1


def test_meta009_a_retired_record_is_never_moved(store: MetadataUnitOfWorkFactory) -> None:
    """META-009, E.41: a retired name elsewhere is ignored; in the same place it says what to do.

    Args:
        store: The store.

    Returns:
        None

    Raises:
        None
    """
    gone = samples.region("EMEA", retired=True)
    lab = samples.site("Lab", code=None, retired=True)
    with store() as uow:
        uow.regions.add(gone)
        uow.sites.add(lab)
        uow.commit()
    here = 'config_version = 3\n[[regions]]\nname = "EMEA"\n[[sites]]\nname = "Lab"\n'
    for run in (lambda: apply(store, here), lambda: apply_raw(store, here.encode(), "bulk.toml")):
        with pytest.raises(InventoryError) as caught:
            run()
        assert [i.path for i in caught.value.issues] == ["regions[0].name", "sites[0].name"]
        for issue in caught.value.issues:
            assert "is retired" in issue.reason
            assert "rename or restore it" in issue.reason
    elsewhere = ('config_version = 3\n[[regions]]\nname = "World"\n[[regions]]\nname = "EMEA"\n'
                 'parent = "World"\n[[sites]]\nname = "Lab"\nregion = "World"\n')  # fmt: skip
    apply_raw(store, elsewhere.encode(), "bulk.toml")
    tree, sites = places(store)
    assert tree.find(gone.id) == gone
    assert sites["Lab"] == lab
    assert "World/Lab" in sites


def test_e41_an_apply_sees_a_region_moved_meanwhile(
    store: MetadataUnitOfWorkFactory, monkeypatch: pytest.MonkeyPatch
) -> None:
    """E.41 #7: the tree is judged again after the writes, so two moves never make a loop.

    Args:
        store: The store.
        monkeypatch: Lets another admin act between the checks and the first write.

    Returns:
        None

    Raises:
        None
    """
    a, b = samples.region("A", managed_by=FILE_OWNER), samples.region("B")
    with store() as uow:
        uow.regions.add(a)
        uow.regions.add(b)
        uow.commit()
    before_write(monkeypatch, lambda: edit(store, "B", parent="A"))
    (line,) = problems(store, '[[regions]]\nname = "A"\nparent = "B"\n')
    assert line.startswith("regions[0].parent: would put a region inside itself")
    assert {r.name: r.parent_id for r in places(store)[0].regions} == {"A": None, "B": a.id}


def test_e41_a_file_may_not_pass_a_thousand_regions(
    store: MetadataUnitOfWorkFactory, monkeypatch: pytest.MonkeyPatch
) -> None:
    """E.41: the new region above the bound is refused; the stored ones can still change.

    Args:
        store: The store.
        monkeypatch: Lowers the bound.

    Returns:
        None

    Raises:
        None
    """
    two = '[[regions]]\nname = "A"\n[[regions]]\nname = "B"\n'
    apply(store, two)
    monkeypatch.setattr(placing_regions, "MAX_REGIONS", 2)
    (line,) = problems(store, two + '[[regions]]\nname = "C"\n')
    assert line == "regions[2].name: vakr holds at most 2 regions (E.41)"
    assert apply(store, two.replace('"B"\n', '"B"\ncode = "b"\n'))[0].startswith(
        "inventory.toml: 1"
    )


def test_cfg013_a_parent_is_read_among_the_final_regions(store: MetadataUnitOfWorkFactory) -> None:
    """CFG-013: a later entry that takes the parent's name makes the text fit two: refused.

    Args:
        store: The store.

    Returns:
        None

    Raises:
        None
    """
    apply(store, '[[regions]]\nname = "A"\n[[regions]]\nname = "T"\n')
    text = ('[[regions]]\nname = "A"\n[[regions]]\nname = "T"\n[[regions]]\nname = "C"\n'
            'parent = "A"\n[[regions]]\nname = "A"\nparent = "T"\n')  # fmt: skip
    (line,) = problems(store, text)
    assert line.startswith("regions[2].parent: 'A' matches 2 regions")


@pytest.mark.parametrize(
    "text",
    [
        '[[sites]]\nname = "s"\nregion = "nowhere"\n',
        '[[sites]]\nname = "s"\ncode = "X"\n[[sites]]\nname = "s"\ncode = "x"\n',
        '[[regions]]\nname = "A"\nparent = "B"\n[[regions]]\nname = "B"\nparent = "A"\n',
        '[[devices]]\nname = "r1"\naddress = "192.0.2.1"\nreachability = "icmp_only"\nsite = "x"\n',
    ],
    ids=["unknown region", "repeated name and code", "loop", "unknown site"],
)
def test_conf009_places_are_judged_only_where_storage_was_read(
    store: MetadataUnitOfWorkFactory, text: str
) -> None:
    """CONF-009, E.41: the services never act on the file's places, so no start depends on them.

    Args:
        store: The store.
        text: A file that ``vakr inventory apply`` refuses.

    Returns:
        None

    Raises:
        None
    """
    doc = toml_doc(f"config_version = 3\n{text}")
    assert problems(store, text) != []
    assert validate(doc, EMPTY, CHECKS).problems != ()  # a node with no database yet
    assert file_problems(doc) == []
    assert (validate_alone(doc, CHECKS).problems, validate_alone(doc, CHECKS).warnings) == ((), ())


def test_meta010_an_import_never_respells_a_region_that_it_finds_by_name(
    store: MetadataUnitOfWorkFactory,
) -> None:
    """META-010, E.41: an old export that spells a region in two ways changes nothing about it.

    Args:
        store: The store.

    Returns:
        None

    Raises:
        None
    """
    apply(store, '[[regions]]\nname = "US-South"\n')
    old = ('[[sites]]\nname = "dal1"\nregion = "US-SOUTH"\n'
           '[[sites]]\nname = "dal2"\nregion = "US-South"\n')  # fmt: skip
    plan = apply_raw(store, old.encode(), "bulk.toml")  # no version: region texts are declared
    assert plan.summary == "2 create, 1 unchanged"
    tree, sites = places(store)
    assert [r.name for r in tree.regions] == ["US-South"]
    assert set(sites) == {"US-South/dal1", "US-South/dal2"}
    by_id = f'config_version = 3\n[[regions]]\nname = "US-SOUTH"\nuuid = "{tree.regions[0].id}"\n'
    with pytest.raises(InventoryError, match=r"regions\[0\]\.name: .*inventory\.toml"):
        apply_raw(store, by_id.encode(), "bulk.toml")  # a UUID does rename, and the file owns it
    assert apply(store, '[[regions]]\nname = "us-south"\n')[1] == (
        "  update region us-south: name: US-South -> us-south")  # fmt: skip


LATE = [
    ("Z", "z", ""), ("Q", "q", "Z"), ("A", "a1", "Z > Q"), ("A", "a2", ""), ("M", "m1", "a1"),
    ("M", "m2", "a2"), ("B", "b1", "m1"), ("B", "b2", "A > M"), ("E", "e", "A > M > B"),
]  # fmt: skip
"""Name, code, parent. ``A > M > B`` is ``b1`` until ``a1`` is in its place, and ``b2`` after it."""


def test_cfg013_a_path_is_read_again_until_every_parent_is_in_its_place(
    store: MetadataUnitOfWorkFactory, monkeypatch: pytest.MonkeyPatch
) -> None:
    """CFG-013: a path means what it means in the end; one that does not settle is refused.

    Args:
        store: The store.
        monkeypatch: Lowers the number of rounds.

    Returns:
        None

    Raises:
        None
    """
    text = "".join(
        f'[[regions]]\nname = "{name}"\ncode = "{code}"\n'
        f'uuid = "01900000-0000-7000-8000-0000000000{n:02}"\n'
        + (f'parent = "{up}"\n' if up else "")
        for n, (name, code, up) in enumerate(LATE)
    )  # fmt: skip
    with monkeypatch.context() as patched:
        patched.setattr(placing_regions, "_ROUNDS", 3)
        lines = problems(store, text)
    assert "regions[8].parent: 'A > M > B' depends on too many other parents; give a UUID" in lines
    apply(store, text)
    tree, _ = places(store)
    (inner,) = [r for r in tree.regions if r.code == "e"]
    assert tree.names(inner.id) == ("A", "M", "B", "E")
    assert [r.code for r in tree.path(inner.id)] == ["a2", "m2", "b2", "e"]
