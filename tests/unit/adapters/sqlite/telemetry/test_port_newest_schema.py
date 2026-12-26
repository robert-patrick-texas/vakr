"""Telemetry schema 8: the index of staging by port, and the newest sample (MIG-002, E.14, E.69).

A database at the schema of the release before, with samples in staging and in a day table,
migrates twice and keeps its rows. The release before goes on writing to the new schema. The
reads of one port use the index, and the scan of a ranking does not.

Dependencies:
    pytest, sqlite3; vakr.adapters.sqlite.telemetry; telemetry_testkit.

Example:
    $ uv run pytest tests/unit/adapters/sqlite/telemetry/test_port_newest_schema.py
"""

from collections.abc import Callable
from datetime import timedelta
from pathlib import Path

import pytest

from tests.contract import contract_samples as s
from tests.unit.adapters.sqlite.telemetry.telemetry_testkit import T0, open_store, raw, write
from vakr.adapters.sqlite.migrations import SchemaFamily, SqliteMigrationManager
from vakr.adapters.sqlite.migrations.compat import additive_problems
from vakr.adapters.sqlite.telemetry import (
    TELEMETRY_FILE,
    SqliteTelemetry,
    SqliteTelemetryStore,
    telemetry_family,
    telemetry_migrations,
)
from vakr.domain.ids import CollectorId, InterfaceId, new_id
from vakr.domain.series import Metric, TimeWindow

BEFORE = 7
"""The telemetry schema of the release before."""
INDEX = "obs_iface_hot_port"


def _before() -> SchemaFamily:
    """Return the telemetry family of the release before.

    Args:
        None

    Returns:
        SchemaFamily: Its migrations alone.

    Raises:
        None
    """
    new = telemetry_family()
    return SchemaFamily(new.name, new.application_id, new.migrations[:BEFORE], new.compat_from)


def _samples(path: Path) -> dict[str, list[tuple[object, ...]]]:
    """Return every stored interface sample, by table.

    Args:
        path: The database file.

    Returns:
        dict[str, list[tuple[object, ...]]]: The rows of each table.

    Raises:
        None
    """
    named = "SELECT name FROM sqlite_schema WHERE type = 'table' AND name LIKE 'obs_iface%'"
    return {t: raw(path, f"SELECT * FROM {t} ORDER BY ts_us") for (t,) in raw(path, named)}  # noqa: S608


def test_mig002_a_database_of_the_release_before_keeps_its_samples(tmp_path: Path) -> None:
    """MIG-002, E.69: schema 7 with rows migrates twice; the new tables start empty.

    Args:
        tmp_path: Directory for the file.

    Returns:
        None

    Raises:
        None
    """
    path = tmp_path / TELEMETRY_FILE
    SqliteMigrationManager(path, _before()).migrate()
    dev, iface, col = s.device().id, new_id(InterfaceId), new_id(CollectorId)
    store = SqliteTelemetryStore(path, family=_before())
    backend = SqliteTelemetry(store)
    write(backend, [s.sample(dev, iface, col, T0 + s.MINUTE * n) for n in range(5)])
    backend.maintain(T0 + s.MINUTE * 4)  # two of them move to the table of the day
    store.close()
    before = _samples(path)
    assert sorted(len(rows) for rows in before.values()) == [2, 3]
    assert [m.name for m in telemetry_migrations(path).migrate()] == ["port_newest"]
    assert list(telemetry_migrations(path).migrate()) == []
    assert _samples(path) == before
    assert raw(path, "SELECT * FROM port_newest") == []
    assert raw(path, "SELECT * FROM port_newest_mark") == []
    assert telemetry_migrations(path).check_integrity().ok


def test_e14_migration_0008_is_additive(tmp_path: Path) -> None:
    """E.14 #2: the release before writes and moves samples on schema 8; the index stays right.

    Args:
        tmp_path: Directory for the file.

    Returns:
        None

    Raises:
        None
    """
    step = next(m for m in telemetry_family().migrations if m.name == "port_newest")
    assert step.version == BEFORE + 1
    assert additive_problems(step.sql) == []
    assert telemetry_family().additive(step.version)
    path = tmp_path / TELEMETRY_FILE
    telemetry_migrations(path).migrate()
    dev, iface, col = s.device().id, new_id(InterfaceId), new_id(CollectorId)
    store = SqliteTelemetryStore(path, family=_before())
    backend = SqliteTelemetry(store)
    write(backend, [s.sample(dev, iface, col, T0 + s.MINUTE * n) for n in range(5)])
    assert backend.maintain(T0 + s.MINUTE * 4).moved == 2
    store.close()
    assert telemetry_migrations(path).check_integrity().ok  # an index out of step is an error
    found = raw(path, f"SELECT ts_us FROM obs_iface_hot INDEXED BY {INDEX} "  # noqa: S608
                "WHERE series_key = 1 AND collector_key = 1")  # fmt: skip
    assert len(found) == 3


def _plans(store: SqliteTelemetryStore, work: Callable[[], object]) -> list[str]:
    """Return how SQLite goes through staging in each query of a piece of work.

    Args:
        store: The store; its next read uses the connection of the last one.
        work: Reads from the store.

    Returns:
        list[str]: The steps of the plans that name ``obs_iface_hot``.

    Raises:
        None
    """
    seen: list[str] = []
    with store.reading() as conn:
        conn.set_trace_callback(seen.append)
    work()
    with store.reading() as conn:
        conn.set_trace_callback(None)
        asked = [sql for sql in seen if sql.lstrip().startswith(("SELECT", "WITH"))]
        steps = [row[3] for sql in asked for row in conn.execute(f"EXPLAIN QUERY PLAN {sql}")]
    return [step for step in steps if "obs_iface_hot" in step]


@pytest.mark.parametrize("read", ["graph", "last traffic", "one state", "ranking"])
def test_e69_the_index_serves_one_port_and_not_the_ranking(tmp_path: Path, read: str) -> None:
    """E.69 #1: a graph and the reads of one port seek it; a ranking scans the window by time.

    Args:
        tmp_path: Directory for the file.
        read: What is read.

    Returns:
        None

    Raises:
        None
    """
    store = open_store(tmp_path)
    backend = SqliteTelemetry(store)
    dev, iface, col = s.device().id, new_id(InterfaceId), new_id(CollectorId)
    write(backend, [s.sample(dev, iface, col, T0 + s.MINUTE * n) for n in range(5)])
    now = T0 + s.MINUTE * 5
    window = TimeWindow(now - timedelta(minutes=15), now)
    work: dict[str, Callable[[], object]] = {
        "graph": lambda: backend.history.downsampled_series(
            iface, col, Metric.IN_BPS, window, max_points=100),
        "last traffic": lambda: backend.changes.last_traffic([col], [iface], window),
        "one state": lambda: backend.current.interface_state(iface, col, now=now),
        "ranking": lambda: backend.history.window_summaries(col, window),
    }  # fmt: skip
    steps = _plans(store, work[read])
    store.close()
    by_port = [step for step in steps if INDEX in step]
    if read == "ranking":
        assert steps
        assert not by_port, steps
        return
    assert by_port
    assert all("series_key=? AND collector_key=?" in step for step in by_port), steps
    assert not [step for step in steps if step.startswith("SCAN")], steps
