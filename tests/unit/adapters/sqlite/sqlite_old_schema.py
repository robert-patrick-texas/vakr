"""Databases of an older release, filled with rows the current adapter wrote (MIG-002).

A migration test needs a database at the schema before its migration. The
current adapter cannot write one, so the test stores its records in a
current database first, and ``copy_rows`` carries them over: only the
columns the older schema has, under the names they had then.

Dependencies:
    sqlite3; the SQLite metadata adapter.

Example:
    >>> OLD_NAMES["time_zone"]
    'timezone'
"""

import sqlite3
from collections.abc import Callable
from contextlib import closing
from pathlib import Path

from tests.unit.adapters.sqlite.sqlite_testkit import migrated_store
from vakr.adapters.sqlite.metadata import metadata_family, sqlite_uow_factory
from vakr.adapters.sqlite.migrations import SchemaFamily, SqliteMigrationManager
from vakr.ports.metadata import MetadataUnitOfWork

OLD_NAMES = {"time_zone": "timezone", "carrier": "provider", "carrier_circuit_id": "circuit_id"}
"""Columns that migration 0009 renamed: the name now, and the name before it (E.41)."""


def database_before(db: Path, migration: str) -> int:
    """Create a metadata database at the last schema without a migration.

    Args:
        db: The file to create.
        migration: The migration's name, such as ``site_retired``.

    Returns:
        int: The schema version of the new database.

    Raises:
        StopIteration: If no migration has that name.
    """
    full = metadata_family()
    cut = next(i for i, m in enumerate(full.migrations) if m.name == migration)
    old = SchemaFamily(full.name, full.application_id, full.migrations[:cut])
    SqliteMigrationManager(db, old).migrate()
    return cut


def migrate_through(db: Path, migration: str) -> tuple[str, ...]:
    """Migrate a database up to and including one migration, and no further.

    Args:
        db: The database.
        migration: The last migration to apply, such as ``ping_state``.

    Returns:
        tuple[str, ...]: The names of the migrations applied.

    Raises:
        StopIteration: If no migration has that name.
    """
    full = metadata_family()
    end = next(i for i, m in enumerate(full.migrations) if m.name == migration) + 1
    upto = SchemaFamily(full.name, full.application_id, full.migrations[:end])
    return tuple(m.name for m in SqliteMigrationManager(db, upto).migrate())


def copy_rows(source: Path, target: Path, *tables: str) -> None:
    """Copy tables into an older database, parents before children.

    Args:
        source: A current database with the rows.
        target: The older database.
        *tables: The tables to copy.

    Returns:
        None

    Raises:
        sqlite3.Error: If a column that is gone now may not be NULL in the older schema.
    """
    with closing(sqlite3.connect(target)) as conn:
        conn.execute("ATTACH DATABASE ? AS src", (str(source),))
        for table in tables:
            then = [r[1] for r in conn.execute(f"PRAGMA main.table_info({table})")]
            now = {r[1] for r in conn.execute(f"PRAGMA src.table_info({table})")}
            names = {old: new for new, old in OLD_NAMES.items() if new in now}
            read = ", ".join(c if c in now else names.get(c, "NULL") for c in then)
            conn.execute(f"INSERT INTO main.{table} ({', '.join(then)}) "  # noqa: S608
                         f"SELECT {read} FROM src.{table}")  # fmt: skip
        conn.commit()


def filled_before(
    db: Path, migration: str, fill: Callable[[MetadataUnitOfWork], object], *tables: str
) -> None:
    """Create a database at the schema before a migration, with records in it.

    Args:
        db: The file to create; a current database goes beside it.
        migration: The migration's name.
        fill: Adds the records through the current adapter.
        *tables: The tables to carry over, parents first.

    Returns:
        None

    Raises:
        DomainError: If the records cannot be stored.
    """
    current = db.with_name("current.db")
    store = migrated_store(current)
    with sqlite_uow_factory(store)() as uow:
        fill(uow)
        uow.commit()
    store.close()
    database_before(db, migration)
    copy_rows(current, db, *tables)
