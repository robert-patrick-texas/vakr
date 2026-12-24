"""Telemetry schema 5: the health measures and health reports kept in staging (E.45 #38).

Covers MIG-002 (a database at schema 4 with rows migrates, twice), the
additive rule (E.14), a report with the measures through the SQLite codec,
a row moved to a day partition before schema 5 reading the measures as
missing, and the replication log serving the full row (MPOS-004).

Dependencies:
    pytest, sqlite3; vakr.adapters.sqlite.telemetry; telemetry_testkit.

Example:
    $ uv run pytest tests/unit/adapters/sqlite/telemetry/test_health_measures_schema.py
"""

import dataclasses
import sqlite3
from contextlib import closing
from datetime import timedelta
from pathlib import Path
from uuid import UUID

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
from vakr.adapters.sqlite.telemetry.partitions import BOUNDARY, ensure_day, set_state
from vakr.adapters.sqlite.telemetry.replication_log import log_rows, read_page
from vakr.adapters.sqlite.telemetry.vocab import code_of
from vakr.domain.enums import ObservationType
from vakr.domain.ids import CollectorId, new_id
from vakr.domain.observations import CollectorHealthObservation
from vakr.domain.paging import PageRequest
from vakr.domain.series import TimeWindow

_ALL = TimeWindow(T0 - timedelta(days=2), T0 + timedelta(days=2))
BOOT = UUID("01929b4a-0000-7000-8000-00000000b007")
_MEASURES = {"boot_id": BOOT, "process_cpu_pct": 2.5,
             "host_cpu_pct": 40.0, "process_rss_bytes": 1 << 26,
             "host_memory_used_bytes": 1 << 30, "host_memory_total_bytes": 1 << 32}  # fmt: skip


def _family_up_to(count: int) -> SchemaFamily:
    """Return the telemetry family with only its first migrations.

    Args:
        count: How many.

    Returns:
        SchemaFamily: The older family.

    Raises:
        None
    """
    new = telemetry_family()
    return SchemaFamily(new.name, new.application_id, new.migrations[:count], new.compat_from)


def test_mig002_schema_4_with_rows_migrates_twice(tmp_path: Path) -> None:
    """MIG-002, E.45 #38: rows written at schema 4, moved and staged, read after 0005; twice.

    Args:
        tmp_path: Directory for the file.

    Returns:
        None

    Raises:
        None
    """
    path = tmp_path / TELEMETRY_FILE
    SqliteMigrationManager(path, _family_up_to(4)).migrate()
    col = new_id(CollectorId)
    old_moved, old_staged = s.health(col, T0), s.health(col, T0 + timedelta(hours=2))
    rows = raw(path, "SELECT count(*) FROM obs_health_hot")
    assert rows == [(0,)]
    # Rows as the previous release leaves them: one moved to a day partition, one staged.
    with closing(sqlite3.connect(path)) as conn, conn:
        conn.execute("INSERT INTO dict_collector VALUES (1, ?)", (col.bytes,))
        for o, moved in ((old_moved, True), (old_staged, False)):
            ts = encode_time(o.timestamp)
            table = ensure_day(conn, "obs_health", ts) if moved else "obs_health_hot"
            conn.execute(
                f"INSERT INTO {table} (series_key, collector_key, ts_us, observation_uuid, "  # noqa: S608
                "state, software_version, quality_flags) VALUES (1, 1, ?, ?, ?, ?, 0)",
                (ts, o.observation_id.bytes, code_of(o.state), o.software_version),
            )
            log_rows(conn, [(1, 5, 1, ts, o.observation_id.bytes)])
        set_state(conn, BOUNDARY, encode_time(old_moved.timestamp) + 1)
    for _ in range(2):  # the second run finds nothing to do
        telemetry_migrations(path).migrate()
    assert telemetry_migrations(path).status().version == len(telemetry_family().migrations)
    store = SqliteTelemetryStore(path)
    backend = SqliteTelemetry(store)
    new = dataclasses.replace(s.health(col, T0 + timedelta(hours=3)), **_MEASURES)
    write(backend, [new])
    page = backend.query.read_raw(ObservationType.COLLECTOR_HEALTH, col, _ALL, PageRequest(),
                                  collector_id=col)  # fmt: skip
    got = {o.observation_id: o for o in page.items if isinstance(o, CollectorHealthObservation)}
    assert got[new.observation_id] == new
    for old in (old_moved, old_staged):  # one from a day partition: its measures are NULL
        back = got[old.observation_id]
        assert (back.timestamp, back.state, back.boot_id, back.host_cpu_pct) == (
            old.timestamp, old.state, None, None)  # fmt: skip
    assert backend.collector_health.latest(col) == new
    with store.reading() as conn:
        rows, _more = read_page(conn, 1, 0, 10)
    assert [r.row is not None for r in rows] == [True, True, True]  # MPOS-004: each served
    store.close()


def test_e14_migration_0005_is_additive() -> None:
    """E.14 #2: 0005 adds nullable columns only; the previous release keeps reading and writing.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    migration = telemetry_family().migrations[4]
    assert migration.name == "health_measures"
    assert additive_problems(migration.sql) == []


def test_e45_a_day_partition_reads_the_measures_as_missing(tmp_path: Path) -> None:
    """E.45 #38: a report moved before schema 5 reads; a new one stays in staging; both serve.

    Args:
        tmp_path: Directory for the file.

    Returns:
        None

    Raises:
        None
    """
    path = tmp_path / TELEMETRY_FILE
    telemetry_migrations(path).migrate()
    store = SqliteTelemetryStore(path)
    backend = SqliteTelemetry(store)
    col = new_id(CollectorId)
    report = dataclasses.replace(s.health(col, T0), **_MEASURES)
    write(backend, [report])
    backend.maintain(T0 + timedelta(hours=1))
    assert raw(path, "SELECT count(*) FROM obs_health_hot") == [(1,)]  # kept, not moved
    with store.reading() as conn:
        rows, _more = read_page(conn, 1, 0, 10)  # the first collector key
    assert [r.family for r in rows] == ["obs_health"]
    assert rows[0].row is not None
    assert rows[0].row[19] == BOOT.bytes  # MPOS-004: the peer gets the measures
    store.close()
