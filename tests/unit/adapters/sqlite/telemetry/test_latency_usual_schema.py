"""Telemetry schema 7: the stored usual latency (MIG-001, MIG-002, E.14, E.60 #9).

A database at the schema of the release before, with pings and rollups in it,
migrates twice, keeps its rows, and gives its first usual figures from the
rollups that it already had.

Dependencies:
    pytest, sqlite3; vakr.adapters.sqlite.telemetry; telemetry_testkit.

Example:
    $ uv run pytest tests/unit/adapters/sqlite/telemetry/test_latency_usual_schema.py
"""

from datetime import timedelta
from pathlib import Path

import pytest

from tests.contract import contract_samples as s
from tests.contract.contract_usual import pings
from tests.unit.adapters.sqlite.telemetry.telemetry_testkit import T0, raw, rows_unknown, write
from vakr.adapters.sqlite.migrations import SchemaFamily, SqliteMigrationManager
from vakr.adapters.sqlite.migrations.compat import additive_problems
from vakr.adapters.sqlite.telemetry import (
    TELEMETRY_FILE,
    SqliteTelemetry,
    SqliteTelemetryStore,
    telemetry_family,
    telemetry_migrations,
)
from vakr.domain.ids import CollectorId, new_id
from vakr.domain.series import TimeWindow

BEFORE = 5
"""The telemetry schema of the release before."""


def test_mig002_a_database_of_the_release_before_gets_its_figures(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """MIG-002, E.60 #9: rows written at schema 5 stay; the first pass finds 4 days of rollups.

    Args:
        tmp_path: Directory for the file.
        monkeypatch: Writes as the release before did, which marked no late results.

    Returns:
        None

    Raises:
        None
    """
    path = tmp_path / TELEMETRY_FILE
    new = telemetry_family()
    old = SchemaFamily(new.name, new.application_id, new.migrations[:BEFORE], new.compat_from)
    SqliteMigrationManager(path, old).migrate()
    dev, col = s.device().id, new_id(CollectorId)
    store = SqliteTelemetryStore(path, family=old)
    backend = SqliteTelemetry(store)
    with monkeypatch.context() as older, rows_unknown():
        older.setattr("vakr.adapters.sqlite.telemetry.writer.mark_late", lambda *_: None)
        write(backend, [s.icmp(dev, col, T0 + timedelta(days=4, minutes=n)) for n in range(3)])
    backend.rollups.write(list(pings(dev, col, 33_000.0, 900.0, T0, 4 * 96)))
    store.close()
    tables = "SELECT name FROM sqlite_schema WHERE type = 'table' AND name LIKE 'obs_icmp%'"
    before = {t: raw(path, f"SELECT * FROM {t}") for (t,) in raw(path, tables)}  # noqa: S608
    names = [m.name for m in telemetry_migrations(path).migrate()]
    assert names == ["interface_discards", "latency_usual", "port_newest"]
    assert list(telemetry_migrations(path).migrate()) == []
    assert {t: raw(path, f"SELECT * FROM {t}") for (t,) in raw(path, tables)} == before  # noqa: S608
    store = SqliteTelemetryStore(path)
    backend, now = SqliteTelemetry(store), T0 + timedelta(days=4, hours=1)
    assert backend.usual.figures(col, [dev]) == {}
    assert backend.usual.refresh(now, older_than=now, limit=10) == 1
    figure = backend.usual.figures(col, [dev])[dev]
    assert (figure.delay_us, figure.jitter_us, figure.steps) == (33_000.0, 900.0, 384)
    assert backend.rollups.late(TimeWindow(T0, now), limit=9) == ()  # nothing is marked yet
    write(backend, [s.icmp(dev, col, T0 + timedelta(minutes=1))])
    assert len(backend.rollups.late(TimeWindow(T0, now), limit=9)) == 1
    day = TimeWindow(now - timedelta(days=1), now)
    assert backend.usual.extremes(col, [dev], day) == {dev: (1_000.0, 1_000.0)}
    store.close()


def test_e14_migration_0007_is_additive() -> None:
    """E.14 #2: two new tables; the release before goes on reading and writing the file.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    step = next(m for m in telemetry_family().migrations if m.name == "latency_usual")
    assert step.version == 7
    assert additive_problems(step.sql) == []
    assert telemetry_family().additive(7)
