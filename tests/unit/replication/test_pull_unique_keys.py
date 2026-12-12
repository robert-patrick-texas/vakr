"""Pulls that meet a unique name or code: swaps, and regions the primary lacks (MPOS-003, E.41).

The copy writes row by row, and a unique index applies to each row at once.
Between two pulls, two records may have exchanged a name or a code, and two
nodes that migrated out of step each made their own regions. Neither may stop
replication. Real SQLite stores on both sides.

Dependencies:
    pytest; tests.unit.replication.repl_testkit.

Example:
    $ uv run pytest tests/unit/replication/test_pull_unique_keys.py
"""

import json
import sqlite3
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path

import pytest

from tests.contract import contract_auth_samples as accounts
from tests.contract import contract_samples as samples
from tests.contract.contract_dashboards import dashboard
from tests.unit.adapters.sqlite.sqlite_testkit import raw_rows, raw_write
from tests.unit.replication.repl_testkit import FakePrimary, open_store, puller
from vakr.adapters.sqlite.metadata.replica_set import TABLES, UNIQUE_TEXTS
from vakr.domain.paging import PageRequest

NOW = datetime(2026, 10, 22, tzinfo=UTC)


@pytest.fixture
def nodes(tmp_path: Path):
    """A primary with two records of each kind that has a unique name, and an empty peer.

    Args:
        tmp_path: Where the databases live.

    Returns:
        tuple: The primary's and the peer's factories, and the folder.

    Raises:
        None
    """
    primary, pf = open_store(tmp_path / "east.db")
    peer, qf = open_store(tmp_path / "west.db")
    up, down = samples.region("Up"), samples.region("Down")
    with pf() as uow:
        for name in ("a", "b"):
            uow.tags.add(samples.tag(name))
            uow.groups.add(samples.group(name))
            uow.collectors.add(samples.collector(name))
            uow.policies.add(samples.policy(name))
            uow.devices.add(samples.device(name, poll_address=f"{name}.example.net"))
            uow.dashboards.add(dashboard(name))
            uow.users.add(accounts.user(name))
        for region in (up, down):
            uow.regions.add(region)
            uow.regions.add(samples.region("same", parent_id=region.id))
            uow.sites.add(samples.site("same", code=region.name, region_id=region.id))
        uow.commit()
    yield pf, qf, tmp_path
    primary.close()
    peer.close()


def swap(db: Path, table: str, column: str) -> None:
    """Exchange a column's values between two rows, in three steps as an editor would.

    Args:
        db: The primary's database.
        table: The table.
        column: The column with the key or a part of it.

    Returns:
        None

    Raises:
        None
    """
    where = " WHERE name = 'same'" if column.endswith("_id") else ""
    rows = raw_rows(db, f"SELECT id, {column} FROM {table}{where} ORDER BY id LIMIT 2")  # noqa: S608
    (one, first), (two, second) = rows
    assert first != second
    aside = None if column.endswith("_id") else "aside"
    for key, value in ((one, aside), (two, first), (one, second)):
        raw_write(db, f"UPDATE {table} SET {column} = ?, version = version + 1 "  # noqa: S608
                      "WHERE id = ?", (value, key))  # fmt: skip


@pytest.mark.parametrize(
    ("table", "column"),
    [
        ("tag", "name"),
        ("device_group", "name"),
        ("collector", "name"),
        ("collection_policy", "name"),
        ("device", "name"),
        ("dashboard", "name"),
        ("local_user", "username"),
        ("region", "name"),
        ("region", "parent_id"),
        ("site", "code"),
        ("site", "region_id"),
    ],
)
def test_mpos003_records_that_swapped_a_key_reach_the_peer(nodes, table: str, column: str) -> None:
    """MPOS-003, E.41: a swap between two pulls is copied, and the next pull has nothing to do.

    Args:
        nodes: The stores.
        table: The table with the swap.
        column: The swapped column.

    Returns:
        None

    Raises:
        None
    """
    pf, qf, folder = nodes
    record = folder / "pull.json"
    assert puller(FakePrimary(pf), qf, record).pull_once() == "applied"
    swap(folder / "east.db", table, column)
    assert puller(FakePrimary(pf), qf, record).pull_once() == "applied", record.read_text()
    assert puller(FakePrimary(pf), qf, record).pull_once() == "unchanged"
    query = f"SELECT * FROM {table} ORDER BY id"  # noqa: S608
    assert raw_rows(folder / "west.db", query) == raw_rows(folder / "east.db", query)


def test_mpos003_every_replicated_unique_key_can_be_swapped(tmp_path: Path) -> None:
    """MPOS-003: a replicated table with a unique index is never left out of the swap rule.

    Args:
        tmp_path: Directory for the database.

    Returns:
        None

    Raises:
        None
    """
    store, _ = open_store(tmp_path / "east.db")
    store.close()
    unique = {
        table
        for table, _ in TABLES
        for index in raw_rows(tmp_path / "east.db", f"PRAGMA index_list({table})")
        if index[2] and index[3] != "pk"
    }
    assert unique == set(UNIQUE_TEXTS)


def test_mpos003_regions_the_primary_lacks_are_removed(nodes) -> None:
    """MPOS-003, META-014: nodes that migrated out of step end equal; the guard is back.

    Args:
        nodes: The stores.

    Returns:
        None

    Raises:
        None
    """
    pf, qf, folder = nodes
    with pf() as uow:
        site = uow.sites.list_page(PageRequest()).items[0]
        up = next(r for r in uow.regions.list_page(PageRequest()).items if r.name == "Up")
    own = samples.region("UP")  # the peer's own migration made it, under another ID
    inner = samples.region("Left over", parent_id=own.id)
    with qf() as uow:
        uow.regions.add(own)
        uow.regions.add(inner)
        uow.sites.add(replace(site, region_id=own.id))
        uow.commit()
    record = folder / "pull.json"
    assert puller(FakePrimary(pf), qf, record).pull_once() == "applied", record.read_text()
    assert json.loads(record.read_text())["pulls"]["failed"] == 0
    with qf() as uow:
        assert uow.regions.get(own.id) is None
        assert uow.regions.get(inner.id) is None
        assert uow.regions.get(up.id) == up
        assert uow.sites.get(site.id) == site
    assert puller(FakePrimary(pf), qf, record).pull_once() == "unchanged"
    with pytest.raises(sqlite3.IntegrityError, match="never deleted"):
        raw_write(folder / "west.db", "DELETE FROM region")
