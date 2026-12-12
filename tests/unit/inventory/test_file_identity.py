"""Every record of a file ends where the file says, by identity and not by text: META-001, E.41.

A name, a code or a path can mean one record before an apply and another one
after it. So the generated test renames, swaps and moves regions and sites by
UUID, and lets the same texts change their meaning. After one apply each stored
record must be at the ID that the file says, and a second one changes nothing.

Dependencies:
    hypothesis: The generated inventories.
    pytest; vakr.inventory; the in-memory and SQLite adapters.

Example:
    $ uv run pytest tests/unit/inventory/test_file_identity.py
"""

from collections.abc import Callable
from dataclasses import dataclass, replace
from uuid import UUID

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from tests.contract import contract_samples as samples
from tests.unit.inventory.bulk_fixtures import CHECKS, CLOCK, apply_raw, toml_doc
from tests.unit.inventory.test_file_places import apply, places, problems, store
from vakr.adapters.memory import memory_uow_factory
from vakr.domain.ownership import API_MANAGED
from vakr.domain.paging import PageRequest
from vakr.inventory.apply import apply_inventory
from vakr.inventory.export_data import load_export
from vakr.inventory.export_render import export_toml
from vakr.inventory.placing_match import Spot
from vakr.inventory.plan_model import InventoryPlan
from vakr.inventory.validate import file_problems, validate_alone
from vakr.inventory.write_places import make_room
from vakr.ports.metadata import MetadataUnitOfWorkFactory

__all__ = ["store"]

type Apply = Callable[[MetadataUnitOfWorkFactory, str], InventoryPlan]


def by_file(store: MetadataUnitOfWorkFactory, text: str) -> InventoryPlan:
    """Apply a file as ``inventory.toml``.

    Args:
        store: The store.
        text: The file.

    Returns:
        InventoryPlan: What changed.

    Raises:
        InventoryError: If it is refused.
    """
    return apply_inventory(store, toml_doc(text), CHECKS, "cli:a", CLOCK)[0]


def by_import(store: MetadataUnitOfWorkFactory, text: str) -> InventoryPlan:
    """Import the same file.

    Args:
        store: The store.
        text: The file.

    Returns:
        InventoryPlan: What changed.

    Raises:
        InventoryError: If it is refused.
    """
    return apply_raw(store, text.encode(), "bulk.toml")


def uid(kind: int, number: int) -> str:
    """Return a fixed UUID.

    Args:
        kind: 1 for a region, 2 for a site.
        number: Which one.

    Returns:
        str: The UUID.

    Raises:
        None
    """
    return f"01900000-0000-7000-8000-000000000{kind}{number:02}"


@dataclass(frozen=True)
class World:
    """What a file says, by the number of each record.

    Attributes:
        regions: Name, code, and parent of each region.
        sites: Name, code, and region of each site.
        devices: The site of each device.
    """

    regions: tuple[tuple[str, str, int | None], ...]
    sites: tuple[tuple[str, str, int | None], ...]
    devices: tuple[int | None, ...]

    def region_path(self, number: int | None) -> tuple[str, ...]:
        """Return the names from the top down to a region.

        Args:
            number: The region, or ``None``.

        Returns:
            tuple[str, ...]: The names.

        Raises:
            None
        """
        if number is None:
            return ()
        name, _, parent = self.regions[number]
        return (*self.region_path(parent), name)

    def texts(self, kind: int) -> list[tuple[str, str, str]]:
        """Return the name, the code, and the path of every region or site.

        Args:
            kind: 1 for regions, 2 for sites.

        Returns:
            list[tuple[str, str, str]]: The texts, by number.

        Raises:
            None
        """
        if kind == 1:
            return [(name, code, " > ".join(self.region_path(n)))
                    for n, (name, code, _) in enumerate(self.regions)]  # fmt: skip
        return [(name, code, " > ".join((*self.region_path(where), name)))
                for name, code, where in self.sites]  # fmt: skip

    def refer(self, kind: int, number: int | None, form: int) -> str | None:
        """Write a reference that means one record in this world alone.

        Args:
            kind: 1 for a region, 2 for a site.
            number: The record, or ``None`` for no reference.
            form: 0 for the name, 1 for the code, 2 for the path, 3 for the UUID.

        Returns:
            str | None: The text; the UUID when the wanted form fits two records.

        Raises:
            None
        """
        if number is None:
            return None
        found = self.texts(kind)
        text = found[number][form] if form < 3 else ""
        fits = sum(text.lower() in {t.lower() for t in texts} for texts in found)
        return text if text and fits == 1 else uid(kind, number)

    def toml(self, forms: tuple[int, ...]) -> str:
        """Write the world as a file.

        Args:
            forms: The form of each reference, in turn.

        Returns:
            str: The file.

        Raises:
            None
        """
        turn, lines = iter(forms * 4), ["config_version = 3"]
        for table, kind, rows, key in (("regions", 1, self.regions, "parent"),
                                       ("sites", 2, self.sites, "region")):  # fmt: skip
            for number, (name, code, where) in enumerate(rows):
                lines += [f"[[{table}]]", f'name = "{name}"', f'uuid = "{uid(kind, number)}"']
                lines += [f'code = "{code}"'] if code else []
                said = self.refer(1, where, next(turn))
                lines += [f'{key} = "{said}"'] if said else []
        for number, site in enumerate(self.devices):
            said = self.refer(2, site, next(turn))
            lines += ["[[devices]]", f'name = "d{number}"', f'address = "192.0.2.{number + 1}"']
            lines += ['reachability = "icmp_only"', *([f'site = "{said}"'] if said else [])]
        return "\n".join(lines) + "\n"


@st.composite
def worlds(draw: st.DrawFn, full: bool = False) -> World:
    """Make an inventory whose names, codes and paths are as unique as vakr asks.

    Args:
        draw: Hypothesis's draw.
        full: State every field that a later file may change, because an import
            keeps what a row leaves out.

    Returns:
        World: The inventory.

    Raises:
        None
    """
    names = st.sampled_from(["A", "B", "C"])
    nothing, nowhere = ([], []) if full else ([""], [None])
    codes = st.sampled_from([*nothing, "A", "X", "Y", "Z"])
    below = draw(st.permutations([1, 2] if full else [0, 1, 2]))  # any one above any other
    order = [0, *below] if full else below
    placed: dict[int, tuple[str, str, int | None]] = {}
    for at, number in enumerate(order):
        parent = draw(st.sampled_from([*(nowhere if at else [None]), *order[:at]]))
        taken = {n for n, _, p in placed.values() if p == parent}
        name = draw(names.filter(lambda n, taken=taken: n not in taken))
        placed[number] = (name, draw(codes), parent)
    regions = [placed[n] for n in range(3)]
    sites: list[tuple[str, str, int | None]] = []
    for _ in range(4):
        where = draw(st.sampled_from([*nowhere, 0, 1, 2]))
        taken = {n for n, _, w in sites if w == where}
        name = draw(st.sampled_from(["s", "t", "u", "v"]).filter(lambda n, t=taken: n not in t))
        used = {c for _, c, _ in sites if c}
        code = draw(
            st.sampled_from([*nothing, "S", "X", "Y", "Z"]).filter(lambda c, u=used: c not in u)
        )
        sites.append((name, code, where))
    at_sites = st.sampled_from([*nowhere, 0, 1, 2, 3])
    devices = draw(st.lists(at_sites, min_size=3, max_size=3))
    return World(tuple(regions), tuple(sites), tuple(devices))


FORMS = st.lists(st.integers(0, 3), min_size=3, max_size=10).map(tuple)


@pytest.mark.parametrize(
    ("run", "full"), [(by_file, False), (by_import, True)], ids=["apply", "import"]
)
@settings(max_examples=200, deadline=None)
@given(data=st.data())
def test_e41_every_record_ends_where_the_file_says(
    run: Apply, full: bool, data: st.DataObject
) -> None:
    """META-001, CFG-011, E.41: after each file the store holds its IDs; again changes nothing.

    Args:
        run: How the file gets into the store.
        full: Whether each file states every field.
        data: Draws the files, one after another, and the forms of their references.

    Returns:
        None

    Raises:
        None
    """
    store = memory_uow_factory()
    files = st.lists(st.tuples(worlds(full), FORMS), min_size=2, max_size=4)
    for world, forms in data.draw(files):
        text = world.toml(forms)
        run(store, text)
        with store() as uow:
            regions = uow.regions.list_page(PageRequest()).items
            sites = uow.sites.list_page(PageRequest()).items
            devices = uow.devices.list_page(PageRequest()).items
        ids = [None, *(UUID(uid(1, n)) for n in range(3))]
        assert {r.id: (r.name, r.code, r.parent_id) for r in regions} == {
            UUID(uid(1, n)): (name, code or None, ids[parent + 1] if parent is not None else None)
            for n, (name, code, parent) in enumerate(world.regions)}, text  # fmt: skip
        assert {s.id: (s.name, s.code, s.region_id) for s in sites} == {
            UUID(uid(2, n)): (name, code or None, ids[where + 1] if where is not None else None)
            for n, (name, code, where) in enumerate(world.sites)}, text  # fmt: skip
        assert {d.name: d.site_id for d in devices} == {
            f"d{n}": UUID(uid(2, site)) if site is not None else None
            for n, site in enumerate(world.devices)}, text  # fmt: skip
        assert run(store, text).changes == (), text
        stands_alone(store, text)


def stands_alone(store: MetadataUnitOfWorkFactory, text: str) -> None:
    """Assert that a file that passed with storage, and its export, pass without it.

    Args:
        store: The store after the file.
        text: The file.

    Returns:
        None

    Raises:
        AssertionError: If ``vakr config validate`` would refuse one, and stop the services.
    """
    with store() as uow:
        exports = [export_toml(load_export(uow, owner), None) for owner in ("file", "all")]
    for one in (text, *exports):
        assert file_problems(toml_doc(one)) == [], one
        assert validate_alone(toml_doc(one), CHECKS).problems == (), one


@settings(max_examples=100, deadline=None)
@given(world=worlds(), forms=FORMS)
def test_conf009_a_file_among_regions_made_by_hand_passes_without_storage(
    world: World, forms: tuple[int, ...]
) -> None:
    """CONF-009: whatever text names a region that the file does not declare, the services start.

    Args:
        world: The regions, which are made by hand, and the sites and devices of the file.
        forms: The forms of the references.

    Returns:
        None

    Raises:
        None
    """
    store, text = memory_uow_factory(), world.toml(forms)
    cut = text.index("[[sites]]")
    by_import(store, text[:cut])
    filed = "config_version = 3\n" + text[cut:]
    by_file(store, filed)
    stands_alone(store, filed)


def site(name: str, number: int | None = None, region: str = "", code: str = "") -> str:
    """Write a site table.

    Args:
        name: Its name.
        number: Its UUID's number, or ``None`` for no UUID.
        region: The text that names its region.
        code: Its code.

    Returns:
        str: The table.

    Raises:
        None
    """
    keys = (("uuid", uid(2, number) if number is not None else ""), ("region", region),
            ("code", code))  # fmt: skip
    return f'[[sites]]\nname = "{name}"\n' + "".join(f'{k} = "{v}"\n' for k, v in keys if v)


def region(name: str, number: int | None = None, parent: str = "", code: str = "") -> str:
    """Write a region table.

    Args:
        name: Its name.
        number: Its UUID's number, or ``None`` for no UUID.
        parent: The text that names its parent.
        code: Its code.

    Returns:
        str: The table.

    Raises:
        None
    """
    keys = (("uuid", uid(1, number) if number is not None else ""), ("parent", parent),
            ("code", code))  # fmt: skip
    return f'[[regions]]\nname = "{name}"\n' + "".join(f'{k} = "{v}"\n' for k, v in keys if v)


def device(name: str, last: int, at: str) -> str:
    """Write a device table.

    Args:
        name: Its name.
        last: The last number of its address.
        at: The text that names its site.

    Returns:
        str: The table.

    Raises:
        None
    """
    return (f'[[devices]]\nname = "{name}"\naddress = "192.0.2.{last}"\n'
            f'reachability = "icmp_only"\nsite = "{at}"\n')  # fmt: skip


def test_meta001_a_device_follows_the_text_to_the_site_that_has_it_now(
    store: MetadataUnitOfWorkFactory,
) -> None:
    """META-001: ``Lab`` is another site after a rename; the plan says so, with the UUID.

    Args:
        store: The store.

    Returns:
        None

    Raises:
        None
    """
    apply(store, site("Lab", 1) + device("d1", 1, "Lab"))
    renamed = site("Lab-old", 1) + site("Lab", 2) + device("d1", 1, "Lab")
    assert apply(store, renamed)[1:] == [
        "  create site Lab: no code",
        "  update site Lab-old: name: Lab -> Lab-old",
        f"  update device d1: site: Lab -> Lab ({uid(2, 2)})",
    ]
    assert apply(store, renamed) == ["inventory.toml: no changes"]


def test_meta014_swapped_regions_take_no_site_along(store: MetadataUnitOfWorkFactory) -> None:
    """META-014: by text nothing changed for the sites, by identity both move; no ``~`` name stays.

    Args:
        store: The store.

    Returns:
        None

    Raises:
        None
    """
    sites = site("Lab", 1, "A") + site("Lab", 2, "B")
    apply(store, region("A", 1) + region("B", 2) + sites)
    swapped = region("B", 1) + region("A", 2) + sites
    assert apply(store, swapped)[1:] == [
        "  update region A: name: B -> A",
        "  update region B: name: A -> B",
        f"  update site A > Lab: region: A -> A ({uid(1, 2)})",
        f"  update site B > Lab: region: B -> B ({uid(1, 1)})",
    ]
    assert {path: str(s.id) for path, s in places(store)[1].items()} == {
        "A/Lab": uid(2, 1), "B/Lab": uid(2, 2)}  # fmt: skip
    assert apply(store, swapped) == ["inventory.toml: no changes"]


def test_meta001_an_old_name_is_free_for_a_new_record(store: MetadataUnitOfWorkFactory) -> None:
    """META-001: an entry without a UUID never means a record that another entry names by its UUID.

    Args:
        store: The store.

    Returns:
        None

    Raises:
        None
    """
    apply(store, region("R", 1) + site("Lab", 1, "R") + device("d1", 1, "Lab"))
    after = (region("R-old", 1) + region("R") + site("Lab-old", 1, "R-old") + site("Lab", None, "R")
             + device("d1", 1, "Lab-old"))  # fmt: skip
    assert apply(store, after)[0] == "inventory.toml: 2 create, 2 update, 1 unchanged"
    tree, sites = places(store)
    assert str(sites["R-old/Lab-old"].id) == uid(2, 1)
    assert sites["R/Lab"].region_id not in {None, sites["R-old/Lab-old"].region_id}
    assert len(tree.regions) == 2
    (line,) = problems(store, site("Lab-old", 1, "R-old") + site("Lab-old", None, "R-old"))
    assert line == "sites[1].name: site name already used by sites[0]"


def test_e41_room_is_made_only_among_the_records_that_are_written() -> None:
    """E.41: a record that the plan leaves alone is never moved aside, whatever another one takes.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    kept, taker = samples.site("kept", code="X"), samples.site("taker", code="x")
    spots = {"sites[0]": Spot(kept, kept, {}), "sites[1]": Spot(None, taker, {})}
    with memory_uow_factory()() as uow:
        uow.sites.add(kept)
        make_room(uow, spots, {"sites[1]"}, API_MANAGED)
        assert uow.sites.get(kept.id) == kept
        changed = Spot(kept, replace(kept, code=None), {"code": None})
        make_room(uow, spots | {"sites[0]": changed}, {"sites[0]", "sites[1]"}, API_MANAGED)
        assert uow.sites.get(kept.id) == replace(kept, code=None, version=2)
