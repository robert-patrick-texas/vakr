"""Telemetry schema 6: dropped packets in the interface samples (E.57 #6 to #9).

Covers MIG-002 (a database at schema 5 with rows, staged and moved,
migrates twice), the additive rule (E.14), the day partition of the update
that gains the columns, partitions that lack them in every kind of read, a
partition that an older release makes after a rollback, and rollups.

Dependencies:
    pytest, sqlite3; vakr.adapters.sqlite.telemetry; telemetry_testkit.

Example:
    $ uv run pytest tests/unit/adapters/sqlite/telemetry/test_interface_discards_schema.py
"""

import dataclasses
import sqlite3
from contextlib import closing
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path

import pytest

from tests.contract import contract_samples as s
from tests.unit.adapters.sqlite.telemetry.telemetry_testkit import T0, raw, write
from vakr.adapters.sqlite.encoding import encode_time
from vakr.adapters.sqlite.migrations import SchemaFamily, SqliteMigrationManager
from vakr.adapters.sqlite.migrations.compat import additive_problems
from vakr.adapters.sqlite.telemetry import (
    TELEMETRY_FILE,
    SqliteTelemetry,
    SqliteTelemetryStore,
    telemetry_family,
    telemetry_migrations,
)
from vakr.adapters.sqlite.telemetry.layout import DISCARD_COLUMNS, KEY_COLUMNS, all_columns
from vakr.adapters.sqlite.telemetry.partitions import BOUNDARY, set_state
from vakr.adapters.sqlite.telemetry.replication_log import log_rows, read_page
from vakr.domain.enums import ObservationType
from vakr.domain.ids import CollectorId, DeviceId, InterfaceId, new_id
from vakr.domain.observations import InterfaceObservation
from vakr.domain.paging import PageRequest
from vakr.domain.series import Metric, Series, TimeWindow
from vakr.ports.telemetry.rankings import DropTotals

HOUR = timedelta(hours=1)
OLD_COLUMNS = tuple(c for c in all_columns("obs_iface") if c not in DISCARD_COLUMNS)
DROPS = {"in_discards": 7, "out_discards": 2**32 - 1, "in_discard_delta": 0,
         "out_discard_delta": 120, "in_discard_rate": 0.0, "out_discard_rate": 2.0}  # fmt: skip


@dataclass
class Old:
    """A database as the release before leaves it, with two samples of one port.

    Attributes:
        path: The file, at schema 5.
        device: The device.
        iface: The port.
        col: The collector.
        moved: A sample in the day partition of ``T0``.
        staged: A sample in staging, two hours later the same day.
    """

    path: Path
    device: DeviceId
    iface: InterfaceId
    col: CollectorId
    moved: InterfaceObservation
    staged: InterfaceObservation


def _insert_old(conn: sqlite3.Connection, table: str, o: InterfaceObservation) -> None:
    """Insert a sample with the columns of schema 5 alone, as the release before does.

    Args:
        conn: Connection.
        table: Staging or a day partition.
        o: The sample.

    Returns:
        None

    Raises:
        sqlite3.Error: If the insert fails.
    """
    row = dict.fromkeys(OLD_COLUMNS)
    row |= {"series_key": 1, "collector_key": 1, "ts_us": encode_time(o.timestamp),
            "observation_uuid": o.observation_id.bytes, "poll_uuid": o.poll_id.bytes,
            "device_key": 1, "ifindex_observed": o.if_index, "in_bps": o.in_bps,
            "baseline_state": 1, "quality_flags": 0}  # fmt: skip
    marks = ", ".join("?" * len(row))
    conn.execute(f"INSERT INTO {table} ({', '.join(row)}) VALUES ({marks})", tuple(row.values()))  # noqa: S608


def _old_partition(conn: sqlite3.Connection, at: datetime) -> str:
    """Create a day partition from the template, as the release before does.

    Args:
        conn: Connection.
        at: A time in its day.

    Returns:
        str: Its name.

    Raises:
        sqlite3.Error: If a statement fails.
    """
    name = f"obs_iface_d{at:%Y%m%d}"
    ddl = conn.execute("SELECT ddl FROM partition_template WHERE family = 'obs_iface'").fetchone()
    conn.execute(ddl[0].replace("{table}", name))
    start = encode_time(at.replace(hour=0, minute=0))
    conn.execute(
        "INSERT INTO partition_catalog (table_name, family, start_us, end_us, template_version) "
        "VALUES (?, 'obs_iface', ?, ?, 1)", (name, start, start + 86_400_000_000),
    )  # fmt: skip
    return name


@pytest.fixture
def old(tmp_path: Path) -> Old:
    """Build the database of the release before, with one moved and one staged sample.

    Args:
        tmp_path: Directory for the file.

    Returns:
        Old: The database and its samples.

    Raises:
        None
    """
    path, new = tmp_path / TELEMETRY_FILE, telemetry_family()
    five = SchemaFamily(new.name, new.application_id, new.migrations[:5], new.compat_from)
    SqliteMigrationManager(path, five).migrate()
    dev, iface, col = s.device().id, new_id(InterfaceId), new_id(CollectorId)
    moved = s.sample(dev, iface, col, T0 + HOUR)
    staged = s.sample(dev, iface, col, T0 + 3 * HOUR)
    with closing(sqlite3.connect(path)) as conn, conn:
        conn.execute("INSERT INTO dict_collector VALUES (1, ?)", (col.bytes,))
        conn.execute("INSERT INTO dict_device VALUES (1, ?)", (dev.bytes,))
        conn.execute("INSERT INTO dict_interface VALUES (1, ?, 1)", (iface.bytes,))
        _insert_old(conn, _old_partition(conn, T0), moved)
        _insert_old(conn, "obs_iface_hot", staged)
        log_rows(conn, [(1, 1, 1, encode_time(o.timestamp), o.observation_id.bytes)
                        for o in (moved, staged)])  # fmt: skip
        set_state(conn, BOUNDARY, encode_time(T0 + 2 * HOUR))
    return Old(path, dev, iface, col, moved, staged)


def _drops(backend: SqliteTelemetry, old: Old, *, raw_points: bool) -> Series:
    """Read the outbound drops of the port over its first day.

    Args:
        backend: The store's ports.
        old: The port.
        raw_points: One point per sample, else buckets.

    Returns:
        Series: The series.

    Raises:
        None
    """
    window = TimeWindow(T0, T0 + timedelta(days=1))
    if raw_points:
        return backend.query.interface_series(old.iface, old.col, Metric.OUT_DISCARDS, window)
    return backend.history.downsampled_series(old.iface, old.col, Metric.OUT_DISCARDS, window)


def test_e14_migration_0006_is_additive() -> None:
    """E.14 #2, E.57 #7: nullable columns and a table of its own; the release before runs on it.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    migration = telemetry_family().migrations[5]
    assert migration.name == "interface_discards"
    assert additive_problems(migration.sql) == []


def test_mig002_schema_5_with_rows_migrates_twice_and_old_rows_read_not_measured(old: Old) -> None:
    """MIG-002, E.57 #6: every read of an old partition gives no drops, never 0, and all the rest.

    Args:
        old: The database of the release before.

    Returns:
        None

    Raises:
        None
    """
    for _ in range(2):  # the second run finds nothing to do
        telemetry_migrations(old.path).migrate()
    store = SqliteTelemetryStore(old.path)
    backend = SqliteTelemetry(store)
    window = TimeWindow(T0, T0 + timedelta(days=1))
    page = backend.query.read_raw(ObservationType.INTERFACE, old.iface, window, PageRequest())
    got = [o for o in page.items if isinstance(o, InterfaceObservation)]
    assert [o.observation_id for o in got] == [old.moved.observation_id, old.staged.observation_id]
    assert {(o.in_discards, o.out_discard_delta, o.out_discard_rate) for o in got} == {(None,) * 3}
    assert [o.in_bps for o in got] == [old.moved.in_bps, old.staged.in_bps]
    assert [p.value for p in _drops(backend, old, raw_points=True).points] == [None, None]
    assert {p.value for p in _drops(backend, old, raw_points=False).points} == {None}
    totals = backend.history.discard_totals(old.col, window, [old.iface])
    assert totals.get(old.iface, DropTotals()) == DropTotals()  # not measured, never 0
    samples = backend.rollup_source.interface_samples(
        TimeWindow(T0 + HOUR, T0 + HOUR + timedelta(minutes=15)), PageRequest())  # fmt: skip
    assert samples.items[0].samples[0].values[-2:] == (None, None)
    with store.reading() as conn:  # MPOS-004: both still follow from the log
        rows, _more = read_page(conn, 1, 0, 10)
    assert [r.row is not None and len(r.row) == len(all_columns("obs_iface")) for r in rows] == [
        True, True]  # fmt: skip
    store.close()


def test_e57_the_partition_of_the_day_of_the_update_keeps_drops_at_once(old: Old) -> None:
    """E.57 #7: the next move adds the columns to today's partition; old rows there stay NULL.

    Args:
        old: The database of the release before.

    Returns:
        None

    Raises:
        None
    """
    telemetry_migrations(old.path).migrate()
    store = SqliteTelemetryStore(old.path)
    backend = SqliteTelemetry(store)
    new = s.sample(old.device, old.iface, old.col, T0 + 4 * HOUR, **DROPS)
    write(backend, [new])
    backend.maintain(T0 + 5 * HOUR)
    name = "obs_iface_d20261001"
    columns = [r[1] for r in raw(old.path, f"PRAGMA table_info({name})")]
    assert columns == [*KEY_COLUMNS, *all_columns("obs_iface")[len(KEY_COLUMNS) :]]
    assert raw(old.path, "SELECT has_discards FROM partition_catalog") == [(1,)]
    assert raw(old.path, "SELECT version FROM partition_template WHERE family = 'obs_iface'") == [
        (1,)]  # no new template: that would be breaking (E.14 #3)  # fmt: skip
    assert [p.value for p in _drops(backend, old, raw_points=True).points] == [None, None, 2.0]
    state = backend.current.interface_state(old.iface, old.col, now=T0 + 5 * HOUR)
    assert state is not None
    assert state.observation == new  # every bit, 2^32 - 1 included
    window = TimeWindow(T0, T0 + timedelta(days=1))
    totals = backend.history.discard_totals(old.col, window, [old.iface])
    assert totals == {old.iface: DropTotals(0, 120)}
    store.close()


def test_e57_a_rollback_loses_the_drops_in_staging_and_nothing_else(old: Old) -> None:
    """E.57 #8: the older release moves staged samples by the columns that it knows.

    The upgrade guide and the changelog say so. This is why.

    Args:
        old: The database of the release before.

    Returns:
        None

    Raises:
        None
    """
    telemetry_migrations(old.path).migrate()
    store = SqliteTelemetryStore(old.path)
    staged = s.sample(old.device, old.iface, old.col, T0 + 4 * HOUR, **DROPS)
    write(SqliteTelemetry(store), [staged])
    store.close()
    columns = ", ".join(OLD_COLUMNS)
    with closing(sqlite3.connect(old.path)) as conn, conn:  # the older release's mover
        conn.execute(f"INSERT INTO obs_iface_d20261001 ({columns}) "  # noqa: S608
                     f"SELECT {columns} FROM obs_iface_hot")  # fmt: skip
        conn.execute("DELETE FROM obs_iface_hot")
        set_state(conn, BOUNDARY, encode_time(T0 + 5 * HOUR))
    store = SqliteTelemetryStore(old.path)  # this release again
    state = SqliteTelemetry(store).current.interface_state(old.iface, old.col, now=T0 + 5 * HOUR)
    assert state is not None
    assert state.observation == dataclasses.replace(staged, **dict.fromkeys(DROPS))
    store.close()


def test_e57_a_partition_an_older_release_made_after_a_rollback_is_widened_later(old: Old) -> None:
    """E.57 #8: a partition with no mark reads as not measured, and gains the columns on a write.

    Args:
        old: The database of the release before.

    Returns:
        None

    Raises:
        None
    """
    telemetry_migrations(old.path).migrate()
    next_day = T0 + timedelta(days=1, hours=1)
    rolled_back = s.sample(old.device, old.iface, old.col, next_day)
    with closing(sqlite3.connect(old.path)) as conn, conn:  # the older release runs meanwhile
        _insert_old(conn, _old_partition(conn, next_day), rolled_back)
        set_state(conn, BOUNDARY, encode_time(next_day + HOUR))
    store = SqliteTelemetryStore(old.path)
    backend = SqliteTelemetry(store)
    window = TimeWindow(T0 + timedelta(days=1), T0 + timedelta(days=2))
    series = backend.query.interface_series(old.iface, old.col, Metric.IN_DISCARDS, window)
    assert [p.value for p in series.points] == [None]
    late = s.sample(old.device, old.iface, old.col, next_day + timedelta(minutes=1), **DROPS)
    write(backend, [late])  # behind the boundary: straight into the day partition
    series = backend.query.interface_series(old.iface, old.col, Metric.IN_DISCARDS, window)
    assert [p.value for p in series.points] == [None, 0.0]
    store.close()
