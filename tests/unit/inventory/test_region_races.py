"""Two writers at once, on SQLite: a region is never left in use inside a retired one (E.41 #7).

Each test lets another admin commit between a writer's checks and its first
write. The writer reads the regions again after its own write, so it sees that
change, refuses, and commits nothing.

Dependencies:
    pytest; the SQLite metadata adapter; tests.unit.adapters.sqlite.sqlite_testkit.

Example:
    $ uv run pytest tests/unit/inventory/test_region_races.py
"""

import tomllib
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import pytest

from tests.unit.adapters.sqlite.sqlite_testkit import factory, migrated_store
from tests.unit.query.query_testkit import Fleet
from vakr.adapters.sqlite.metadata.table import SqliteTable
from vakr.domain.errors import DomainError
from vakr.domain.paging import PageRequest
from vakr.domain.region_tree import RegionTree
from vakr.domain.regions import Region
from vakr.inventory.apply import apply_inventory
from vakr.inventory.edits.region_writes import RegionInUseError
from vakr.inventory.edits.regions import RegionEditor
from vakr.inventory.edits.sites import SiteEditor
from vakr.inventory.errors import InventoryError
from vakr.inventory.import_apply import apply_import
from vakr.inventory.import_file import parse_import
from vakr.inventory.parse import parse_document
from vakr.inventory.validate import Checks
from vakr.ports.metadata import MetadataUnitOfWorkFactory

CLOCK = Fleet().clock
SITE_FILE = b'[[sites]]\nname = "lab"\nregion = "Americas"\n'


@pytest.fixture
def uow(tmp_path: Path) -> Iterator[MetadataUnitOfWorkFactory]:
    """Open a migrated SQLite store with the regions ``Americas`` and ``EMEA``.

    Args:
        tmp_path: Directory for the database.

    Yields:
        MetadataUnitOfWorkFactory: Opens units of work on it.

    Returns:
        Iterator[MetadataUnitOfWorkFactory]: The factory, once.

    Raises:
        None
    """
    store = migrated_store(tmp_path / "metadata.db")
    made = factory(store)
    for name in ("Americas", "EMEA"):
        RegionEditor(made, CLOCK).create({"name": name}, actor="alice")
    yield made
    store.close()


def named(uow: MetadataUnitOfWorkFactory, name: str) -> Region:
    """Return a stored region.

    Args:
        uow: The store.
        name: Its name.

    Returns:
        Region: The region.

    Raises:
        StopIteration: If there is none.
    """
    with uow() as r:
        return next(x for x in r.regions.list_page(PageRequest()).items if x.name == name)


def before_write(monkeypatch: pytest.MonkeyPatch, act: Callable[[], object]) -> None:
    """Run ``act`` once, after a writer's reads and just before its first write.

    Args:
        monkeypatch: Pytest's patcher.
        act: What the other admin does.

    Returns:
        None

    Raises:
        None
    """
    fired: list[bool] = []

    def racing(real: Callable[..., Any]) -> Callable[..., Any]:
        """Wrap one write.

        Args:
            real: The repository's own method.

        Returns:
            Callable[..., Any]: The method that lets the other admin act first.

        Raises:
            None
        """

        def write(self: object, *args: object, **kwargs: object) -> object:
            """Let the other admin act once, then write.

            Args:
                self: The repository.
                *args: The write's arguments.
                **kwargs: Its keyword arguments.

            Returns:
                object: What the real write returned.

            Raises:
                None
            """
            if not fired:
                fired.append(True)
                act()
            return real(self, *args, **kwargs)

        return write

    for method in ("add", "update"):
        monkeypatch.setattr(SqliteTable, method, racing(getattr(SqliteTable, method)))


def edit(uow: MetadataUnitOfWorkFactory, name: str, **changes: Any) -> object:
    """Change a region by hand.

    Args:
        uow: The store.
        name: The region.
        **changes: The fields.

    Returns:
        object: The record.

    Raises:
        DomainError: If the change is refused.
    """
    region = named(uow, name)
    return RegionEditor(uow, CLOCK).update(region.id, changes, version=None, actor="bob")


WRITERS: dict[str, Callable[[MetadataUnitOfWorkFactory], object]] = {
    "a new site": lambda u: SiteEditor(u, CLOCK).create(
        {"name": "lab", "region": "Americas"}, actor="alice"
    ),
    "a new region": lambda u: RegionEditor(u, CLOCK).create(
        {"name": "Central", "parent": "Americas"}, actor="alice"
    ),
    "a moved region": lambda u: edit(u, "EMEA", parent="Americas"),
    "an apply": lambda u: apply_inventory(
        u, parse_document(tomllib.loads(SITE_FILE.decode()), "inventory.toml"), Checks(), "a", CLOCK
    ),
    "an import": lambda u: apply_import(
        u, parse_import(SITE_FILE, "bulk.toml", None, None), Checks(), "a", CLOCK
    ),
}


@pytest.mark.parametrize("writer", WRITERS.values(), ids=WRITERS.keys())
def test_e41_nothing_is_put_into_a_region_retired_meanwhile(
    uow: MetadataUnitOfWorkFactory,
    monkeypatch: pytest.MonkeyPatch,
    writer: Callable[[MetadataUnitOfWorkFactory], object],
) -> None:
    """E.41 #7: every writer sees the retirement after its own write, and commits nothing.

    Args:
        uow: The store.
        monkeypatch: Lets the other admin act between the checks and the write.
        writer: The change that races the retirement.

    Returns:
        None

    Raises:
        None
    """
    before_write(monkeypatch, lambda: edit(uow, "Americas", retired=True))
    with pytest.raises(InventoryError, match="retired"):
        writer(uow)
    assert named(uow, "Americas").retired
    with uow() as r:
        assert r.sites.list_page(PageRequest()).total == 0
        assert all(x.parent_id is None for x in r.regions.list_page(PageRequest()).items)


def test_e41_a_region_filled_meanwhile_is_not_retired(
    uow: MetadataUnitOfWorkFactory, monkeypatch: pytest.MonkeyPatch
) -> None:
    """E.41 #7, #8: what the region holds is counted after the write.

    Args:
        uow: The store.
        monkeypatch: Lets the other admin act between the checks and the write.

    Returns:
        None

    Raises:
        None
    """
    before_write(monkeypatch, lambda: WRITERS["a new site"](uow))
    with pytest.raises(RegionInUseError) as caught:
        edit(uow, "Americas", retired=True)
    assert (caught.value.sites, caught.value.regions) == (1, 0)
    assert not named(uow, "Americas").retired


def test_e41_two_moves_at_once_never_make_a_loop(
    uow: MetadataUnitOfWorkFactory, monkeypatch: pytest.MonkeyPatch
) -> None:
    """E.41 #7, CFG-012: each move is allowed alone; the second one sees the first.

    Args:
        uow: The store.
        monkeypatch: Lets the other admin act between the checks and the write.

    Returns:
        None

    Raises:
        None
    """
    before_write(monkeypatch, lambda: edit(uow, "EMEA", parent="Americas"))
    with pytest.raises((InventoryError, DomainError), match="inside itself"):
        edit(uow, "Americas", parent="EMEA")
    with uow() as r:
        tree = RegionTree(r.regions.list_page(PageRequest()).items)
    assert [tree.problems(x.id) for x in tree.regions] == [(), ()]
