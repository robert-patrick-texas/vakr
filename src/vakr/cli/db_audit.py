"""Write each run of ``vakr db migrate`` that changed a schema in the audit log (SEC-018, E.52).

A migration is recorded in its own database's journal (``schema_migrations``)
with the release that applied it. The audit log adds who ran it: one
``db.migrate`` event for each database that a run migrated, in the metadata
database. That is the migrated file itself, or, for the telemetry database,
the ``metadata.db`` in the same folder. The package's ``postinst`` runs the
command as root: an unattended update is ``cli:root``, one with sudo names the person.

Dependencies:
    vakr.adapters.sqlite.metadata: The metadata database.
    vakr.auth.audit: The list of actions and ``record``; imported when a run migrated something.

Safety:
    The record holds a path, versions and names of migrations, never data.
    A record that can't be written is a note on stderr: the migration
    stands, and the exit status stays 0, so an upgrade is not stopped.

Example:
    $ sudo vakr db migrate
    applied 0023 example in 0.004 s
    /var/lib/vakr/metadata.db: schema 23 is current
"""

import sys
from pathlib import Path

from vakr.adapters.sqlite.metadata import METADATA_FILE, SqliteMetadataStore, sqlite_uow_factory
from vakr.domain.errors import DomainError
from vakr.ports.clock import SystemClock
from vakr.ports.migrations import AppliedMigration

ACTION = "db.migrate"


def report_migrated(path: Path, kind: str, applied: tuple[AppliedMigration, ...],
                    actor: str) -> None:  # fmt: skip
    """Print each applied migration, then audit them (SEC-018).

    Args:
        path: The migrated database.
        kind: ``metadata`` or ``telemetry``.
        applied: What the run applied, oldest first; empty when nothing was.
        actor: Who ran the command, read before it became the services' user.

    Returns:
        None

    Raises:
        None
    """
    for a in applied:
        print(f"applied {a.version:04d} {a.name} in {a.duration.total_seconds():.3f} s")
    if applied and (problem := _audit(path, kind, applied, actor)) is not None:
        print(f"vakr db: the migration of {path} is not audited: {problem}", file=sys.stderr)


def _audit(path: Path, kind: str, applied: tuple[AppliedMigration, ...], actor: str) -> str | None:
    """Append one ``db.migrate`` event to the metadata database.

    Args:
        path: The migrated database.
        kind: ``metadata`` or ``telemetry``.
        applied: What the run applied, oldest first.
        actor: Who ran the command.

    Returns:
        str | None: Why the event could not be written, or ``None``.

    Raises:
        None
    """
    # Imported here: it loads the whole auth package, which only a run that
    # migrated something needs, not every `vakr db` command.
    from vakr.auth.audit import record

    metadata = path if kind == "metadata" else path.parent / METADATA_FILE
    try:
        metadata.stat()  # the store would create a missing file
        store = SqliteMetadataStore(metadata)
    except FileNotFoundError:
        return f"there is no {metadata}"
    except OSError as exc:
        return f"{metadata}: {exc.strerror}"
    except DomainError as exc:  # a schema that isn't current, or a file it can't read
        return f"{metadata}: {exc}"
    names = ", ".join(f"{a.version:04d} {a.name}" for a in applied)
    summary = f"{path}: schema {applied[0].version - 1} to {applied[-1].version} ({names})"
    try:
        with sqlite_uow_factory(store)() as uow:
            record(uow, ACTION, None, summary, at=SystemClock().now_utc(), actor=actor)
            uow.commit()
    except DomainError as exc:
        return f"{metadata}: {exc}"
    finally:
        store.close()
    return None
