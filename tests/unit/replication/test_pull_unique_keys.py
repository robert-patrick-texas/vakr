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
from typing import Any
from uuid import UUID, uuid7

import pytest

from tests.contract import contract_auth_samples as accounts
from tests.contract import contract_samples as samples
from tests.contract.contract_dashboards import dashboard
from tests.unit.adapters.sqlite.sqlite_testkit import raw_rows, raw_write
from tests.unit.replication.repl_testkit import FakePrimary, open_store, puller
from vakr.adapters.sqlite.metadata import replica
from vakr.adapters.sqlite.metadata.replica_set import TABLES, UNIQUE_TEXTS
from vakr.app.collector.identity import ensure_collector
from vakr.domain.errors import StorageError
from vakr.domain.paging import PageRequest
from vakr.replication.metadata_pull import PullError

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


def test_mpos003_a_site_of_the_peers_own_does_not_stop_the_copy(nodes) -> None:
    """MPOS-003: migration 0010 gave the peer's own site a region that the primary lacks.

    Args:
        nodes: The stores.

    Returns:
        None

    Raises:
        None
    """
    pf, qf, folder = nodes
    own = samples.region("UP")
    extra = samples.site("extra", code="X1", region_id=own.id)
    top = samples.site("same", code="X2", region_id=own.id)  # its name is taken at the top, too
    with pf() as uow:
        uow.sites.add(samples.site("same", code=None))
        uow.commit()
    with qf() as uow:
        uow.regions.add(own)
        uow.sites.add(extra)
        uow.sites.add(top)
        uow.commit()
    record = folder / "pull.json"
    for _ in range(2):
        assert puller(FakePrimary(pf), qf, record).pull_once() == "applied", record.read_text()
    with qf() as uow:
        assert uow.regions.get(own.id) is None
        assert uow.sites.get(extra.id) == replace(extra, region_id=None)
        kept = uow.sites.get(top.id)
    assert (kept.region_id, kept.code) == (None, "X2")
    assert kept.name.startswith("same-")
    assert raw_rows(folder / "west.db", "PRAGMA foreign_key_check") == []


def test_mpos003_a_copy_that_fails_keeps_the_region_guard(
    nodes, monkeypatch: pytest.MonkeyPatch
) -> None:
    """MPOS-003, META-009: a failure between the drop and the restore of the guard undoes both.

    Args:
        nodes: The stores.
        monkeypatch: Makes the removal fail after it deleted.

    Returns:
        None

    Raises:
        None
    """
    pf, qf, folder = nodes
    own = samples.region("UP")
    with qf() as uow:
        uow.regions.add(own)
        uow.commit()
    real = replica.delete_rows

    def failing(*args: Any) -> int:
        """Delete, then fail as a full disk would.

        Args:
            *args: What ``delete_rows`` takes.

        Returns:
            int: Never.

        Raises:
            StorageError: Always.
        """
        real(*args)
        raise StorageError("disk full", retryable=False)

    schema = "SELECT name, sql FROM sqlite_schema ORDER BY name"
    before = raw_rows(folder / "west.db", schema)
    record = folder / "pull.json"
    with monkeypatch.context() as patched:
        patched.setattr(replica, "delete_rows", failing)
        with pytest.raises(PullError, match="disk full"):
            puller(FakePrimary(pf), qf, record).pull_once()
    assert raw_rows(folder / "west.db", schema) == before
    with qf() as uow:
        assert uow.regions.get(own.id) == own
    assert puller(FakePrimary(pf), qf, record).pull_once() == "applied"


def test_e39_a_replacing_copy_takes_regions_and_swapped_codes(nodes) -> None:
    """E.39, MPOS-003: a demoted primary's own regions, inner ones too, go; swapped codes land.

    Args:
        nodes: The stores.

    Returns:
        None

    Raises:
        None
    """
    pf, qf, folder = nodes
    puller(FakePrimary(pf), qf, folder / "pull.json").pull_once()
    own = samples.region("Own")
    inner = samples.region("Inner", parent_id=own.id)
    with qf() as uow:
        uow.regions.add(own)
        uow.regions.add(inner)
        uow.sites.add(samples.site("cut off", code="X1", region_id=inner.id))
        uow.commit()
    swap(folder / "east.db", "site", "code")
    with pf() as uow:
        state = uow.replica.state()
        pages = {t: (uow.replica.page(t, None, 1000),) for t in uow.replica.tables()}
    with qf() as uow:
        result = uow.replica.apply(pages, state.digest, replace=True)
        uow.commit()
        assert uow.replica.state().digest == state.digest
    removed = sorted((d.table, d.label) for d in result.discarded if d.change == "removed")
    assert removed == [("region", "Inner"), ("region", "Own"), ("site", "cut off")]
    with pytest.raises(sqlite3.IntegrityError, match="never deleted"):
        raw_write(folder / "west.db", "DELETE FROM region")


@pytest.mark.parametrize(
    ("table", "column", "taken", "after"),
    [
        ("tag", "name", "a", None),
        ("device_group", "name", "a", None),
        ("collection_policy", "name", "a", None),
        ("device", "name", "a", None),
        ("local_user", "username", "a", None),
        ("region", "name", "up", ""),
        ("site", "code", "up", ""),
        ("site", "name", "same", "same-{}"),
    ],
)
def test_mpos003_only_a_site_of_the_peers_own_makes_room_and_a_region_goes(
    nodes, caplog: pytest.LogCaptureFixture, table: str, column: str, taken: str, after: str | None
) -> None:
    """MPOS-003: a site gives way, a region goes; anything else stops the copy and is named.

    Args:
        nodes: The stores.
        caplog: Captures the log.
        table: The table.
        column: The unique column.
        taken: The value that the peer's own record has too.
        after: What the peer's own record has then; ``None`` when the copy stops.

    Returns:
        None

    Raises:
        None
    """
    pf, qf, folder = nodes
    west, own = folder / "west.db", uuid7().bytes
    with pf() as uow:
        uow.sites.add(samples.site("same", code=None))
        uow.commit()
    columns = [r[1] for r in raw_rows(west, f"PRAGMA table_info({table})")]
    query = f"SELECT {', '.join(columns)} FROM {table}"  # noqa: S608
    like = raw_rows(folder / "east.db", f"{query} LIMIT 1")[0]
    row = dict(zip(columns, like, strict=True)) | {"id": own}
    if table == "site":
        row |= {"region_id": None, "name": "mine", "code": "M1"}
    if table == "device":
        row |= {"poll_address": "own.example.net", "site_id": None}
    if table == "region":
        row |= {"parent_id": None, "code": None}
    row[column] = taken
    marks = ", ".join("?" * len(columns))
    raw_write(west, f"INSERT INTO {table} ({', '.join(columns)}) VALUES ({marks})",  # noqa: S608
              tuple(row[c] for c in columns))  # fmt: skip
    record, pull = folder / "pull.json", puller(FakePrimary(pf), qf, folder / "pull.json")
    one = f"SELECT {column} FROM {table} WHERE id = ?"  # noqa: S608
    if after is None:
        named = rf"this node's own {table} with {column} 'a' \({UUID(bytes=own)}\) already"
        with pytest.raises(PullError, match=named):
            pull.pull_once()
        assert raw_rows(west, one, (own,)) == [(taken,)]
        with pf() as uow, qf() as peer:  # the guide's way out: take the primary's records whole
            pages = {t: (uow.replica.page(t, None, 1000),) for t in uow.replica.tables()}
            peer.replica.apply(pages, uow.replica.state().digest, replace=True)
            peer.commit()
        assert raw_rows(west, one, (own,)) == []
        assert pull.pull_once() == "unchanged"
        return
    with caplog.at_level("WARNING"):
        assert pull.pull_once() == "applied", record.read_text()
    rest = f"{query} WHERE id <> ? ORDER BY id"
    assert raw_rows(west, rest, (own,)) == raw_rows(folder / "east.db", rest, (own,))
    (logged,) = [r.getMessage() for r in caplog.records if "node's own" in r.getMessage()]
    assert repr(taken) in logged
    if table == "region":  # the primary lacks it, so it goes
        assert raw_rows(west, one, (own,)) == []
        assert "removed" in logged
        return
    ((value,),) = raw_rows(west, one, (own,))
    assert value == (after.format(own[-6:].hex()) or None)
    assert (value or "no code") in logged


def test_mpos002_a_copy_that_meets_two_collectors_of_one_name_says_so(nodes) -> None:
    """MPOS-002: a collector's record is each node's own, so it stays; the error names it.

    Args:
        nodes: The stores.

    Returns:
        None

    Raises:
        None
    """
    pf, qf, folder = nodes
    own = samples.collector("a")
    with qf() as uow:
        uow.collectors.add(own)
        uow.commit()
    with pytest.raises(PullError, match=f"this node's own collector with name 'a' .{own.id}."):
        puller(FakePrimary(pf), qf, folder / "pull.json").pull_once()
    store, fresh = open_store(folder / "fresh.db")  # the guide's way out: another name, a new file
    ensure_collector(fresh, own.id, "a2", "west")
    assert puller(FakePrimary(pf), fresh, folder / "pull.json").pull_once() == "applied"
    with fresh() as uow:
        assert uow.collectors.get(own.id).name == "a2"
    store.close()


def test_mpos003_a_copy_that_is_rolled_back_logs_no_change(
    nodes, caplog: pytest.LogCaptureFixture
) -> None:
    """MPOS-003: a site that gave way and a region that went are logged once the copy is committed.

    Args:
        nodes: The stores.
        caplog: Captures the log.

    Returns:
        None

    Raises:
        None
    """
    pf, qf, folder = nodes
    own = samples.region("Own")
    with qf() as uow:
        uow.regions.add(own)
        uow.sites.add(samples.site("mine", code="UP", region_id=own.id))
        uow.tags.add(samples.tag("other"))
        uow.devices.add(samples.device("a", poll_address="own.example.net"))
        uow.commit()
    pull = puller(FakePrimary(pf), qf, folder / "pull.json")
    with caplog.at_level("INFO"):
        for _ in range(2):
            with pytest.raises(PullError, match="device"):
                pull.pull_once()
        assert caplog.records == []
        raw_write(folder / "west.db", "UPDATE device SET name = 'free'")
        for _ in range(2):  # the second pull finds nothing to give up
            assert pull.pull_once() == "applied"
    warned = [r for r in caplog.records if r.levelname == "WARNING"]
    events = [(vars(r)["event_id"], r.getMessage()) for r in warned]
    assert events == [
        ("replication.own_record_changed",
         "region 'Own' of this node's own is not on the primary: removed"),
        ("replication.own_record_changed",
         "site of this node's own gives way to the primary's: code 'UP' is now no code"),
    ]  # fmt: skip


def test_mpos003_a_key_in_hirdir_that_moved_reaches_the_peer(nodes) -> None:
    """MPOS-003, META-016: a key goes from a device that ended to another, in one pull.

    The device with the lower ID is written first. It takes the key while the
    peer's copy of the other still has it and is still in use.

    Args:
        nodes: The stores.

    Returns:
        None

    Raises:
        None
    """
    pf, qf, folder = nodes
    record, hid = folder / "pull.json", uuid7()
    with pf() as uow:
        low, high = sorted(uow.devices.list_page(PageRequest()).items, key=lambda d: d.id)
    raw_write(folder / "east.db", "UPDATE device SET hid = ?, version = version + 1 WHERE id = ?",
              (hid.bytes, high.id.bytes))  # fmt: skip
    assert puller(FakePrimary(pf), qf, record).pull_once() == "applied"
    for sql, key in (("admin_state = 'retired', own_admin_state = 'retired'", high.id),
                     (f"hid = x'{hid.hex}'", low.id)):  # fmt: skip
        raw_write(folder / "east.db", f"UPDATE device SET {sql}, version = version + 1 "  # noqa: S608
                                      "WHERE id = ?", (key.bytes,))  # fmt: skip

    assert puller(FakePrimary(pf), qf, record).pull_once() == "applied", record.read_text()

    assert puller(FakePrimary(pf), qf, record).pull_once() == "unchanged"
    query = "SELECT * FROM device ORDER BY id"
    assert raw_rows(folder / "west.db", query) == raw_rows(folder / "east.db", query)
    with qf() as uow:
        found = uow.devices.get_by_hid(hid)
    assert found is not None
    assert found.id == low.id


def test_mpos003_a_key_of_the_peers_own_gives_way(nodes) -> None:
    """MPOS-003, META-016: a node that was the primary once keeps its device, without the key.

    Args:
        nodes: The stores.

    Returns:
        None

    Raises:
        None
    """
    pf, qf, folder = nodes
    hid = uuid7()
    own = samples.device("own", poll_address="own.example.net", hid=hid)
    with qf() as uow:
        uow.devices.add(own)
        uow.commit()
    raw_write(folder / "east.db", "UPDATE device SET hid = ? WHERE name = 'a'", (hid.bytes,))

    assert puller(FakePrimary(pf), qf, folder / "pull.json").pull_once() == "applied"

    with qf() as uow:
        found, kept = uow.devices.get_by_hid(hid), uow.devices.get(own.id)
    assert found is not None
    assert found.name == "a"
    assert kept == replace(own, hid=None)
