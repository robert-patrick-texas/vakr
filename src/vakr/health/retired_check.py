"""Part of the ``collector`` health check: a retired collector that still runs (MPOS-012, E.89).

- WARNING on the node whose own collector is retired: it polls nothing.
- WARNING on the other node while a retired collector still sends health reports: a person must
  stop it. What it sends is stored.

Dependencies:
    vakr.adapters.sqlite: Both databases.
    vakr.inventory.collector_list: How long a report says that a collector runs.
    vakr.query.health_perf: When a collector last reported.

Safety:
    Reads only. Without a retired collector it reads the list of collectors and nothing else. A
    database that can't be read says nothing here: the checks of the databases name that.

Example:
    >>> retired_trouble.__name__
    'retired_trouble'
"""

from contextlib import closing

from vakr.adapters.sqlite.metadata import METADATA_FILE, SqliteMetadataStore, sqlite_uow_factory
from vakr.adapters.sqlite.telemetry import (
    TELEMETRY_FILE,
    SqliteTelemetryStore,
    sqlite_telemetry_factory,
)
from vakr.app.collector.identity import identity_path, load_identity
from vakr.domain.catalog import Collector
from vakr.domain.errors import StorageError
from vakr.health.model import CheckResult, Status
from vakr.inventory.collector_list import still_reports
from vakr.inventory.reads import all_collectors
from vakr.paths import InstallPaths
from vakr.ports.clock import SystemClock
from vakr.ports.migrations import MigrationError
from vakr.query.health_perf import last_reports


def retired_trouble(name: str, paths: InstallPaths) -> CheckResult | None:
    """Warn of a retired collector that still runs.

    Args:
        name: The check's name.
        paths: The install layout.

    Returns:
        CheckResult | None: The warning; ``None`` when there is none to give.

    Raises:
        None
    """
    try:
        gone = _retired(paths)
        own = load_identity(identity_path(paths.state_dir)) if gone else None
        mine = [c.name for c in gone if c.id == own]
        running = mine or _running(gone, paths)
    except MigrationError, StorageError, OSError, ValueError:
        return None
    if mine:
        why = (f"this node's collector is retired ({mine[0]}), so it polls nothing; stop "
               "vakr-collector here, or run `vakr collector restore` on the primary")  # fmt: skip
        return CheckResult(name, Status.WARNING, why)
    if running:
        why = (f"{', '.join(running)} still reports; stop vakr-collector on its node, or run "
               "`vakr collector restore`")  # fmt: skip
        return CheckResult(name, Status.WARNING, why)
    return None


def _retired(paths: InstallPaths) -> list[Collector]:
    """Read the retired collectors.

    Args:
        paths: The install layout.

    Returns:
        list[Collector]: Them; empty without a metadata database.

    Raises:
        MigrationError, StorageError: If the database can't be read.
    """
    path = paths.state_dir / METADATA_FILE
    if not path.exists():
        return []
    with closing(SqliteMetadataStore(path)) as store, sqlite_uow_factory(store)() as uow:
        return [c for c in all_collectors(uow) if c.retired_at is not None]


def _running(gone: list[Collector], paths: InstallPaths) -> list[str]:
    """Name the retired collectors that still send health reports.

    Args:
        gone: The retired collectors.
        paths: The install layout.

    Returns:
        list[str]: Their names.

    Raises:
        MigrationError, StorageError: If the telemetry database can't be read.
    """
    path = paths.state_dir / TELEMETRY_FILE
    if not gone or not path.exists():
        return []
    with closing(SqliteTelemetryStore(path)) as store:
        last = last_reports(sqlite_telemetry_factory(store), [c.id for c in gone])
    now = SystemClock().now_utc()
    return [c.name for c in gone if still_reports(last.get(c.id), now)]
