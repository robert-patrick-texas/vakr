"""SEC-018: ``vakr db migrate`` audits each database that it migrates (E.52).

One ``db.migrate`` event for each database that a run changed, in the
metadata database, with the person who ran the command. A run that changes
nothing adds none; an event that can't be written is a note, not a failure.

Dependencies:
    pytest; vakr.cli; the SQLite adapters.

Example:
    $ uv run pytest tests/unit/adapters/sqlite/test_db_migrate_audit.py
"""

from contextlib import closing
from pathlib import Path

import pytest

from tests.unit.adapters.sqlite.sqlite_testkit import CURRENT
from vakr.adapters.sqlite.metadata import METADATA_FILE, SqliteMetadataStore, sqlite_uow_factory
from vakr.adapters.sqlite.telemetry import TELEMETRY_FILE, telemetry_family
from vakr.cli import cmd_db
from vakr.cli.inventory_support import local_actor
from vakr.cli.main import main
from vakr.domain.control import AuditEvent
from vakr.domain.paging import PageRequest


@pytest.fixture
def state(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Relocate the installation and create its state directory.

    Args:
        tmp_path: Install root.
        monkeypatch: Sets ``VAKR_ROOT``.

    Returns:
        Path: The state directory.

    Raises:
        None
    """
    monkeypatch.setenv("VAKR_ROOT", str(tmp_path))
    state_dir = tmp_path / "var/lib/vakr"
    state_dir.mkdir(parents=True)
    return state_dir


def _migrations(state: Path) -> list[AuditEvent]:
    """Read the ``db.migrate`` events, oldest first.

    Args:
        state: The state directory.

    Returns:
        list[AuditEvent]: The events.

    Raises:
        None
    """
    store = SqliteMetadataStore(state / METADATA_FILE)
    with closing(store), sqlite_uow_factory(store)() as uow:
        events = uow.audit.list_page(PageRequest(limit=50)).items
    return [e for e in reversed(events) if e.action == "db.migrate"]


def test_sec018_a_migration_is_audited_with_who_ran_it(
    state: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """SEC-018, E.52: both databases of a fresh install, then a run with nothing to do.

    Args:
        state: State directory.
        capsys: Output capture.

    Returns:
        None

    Raises:
        None
    """
    assert main(["db", "migrate"]) == 0
    assert "not audited" not in capsys.readouterr().err
    newest = len(telemetry_family().migrations)
    metadata, telemetry = _migrations(state)
    assert metadata.summary.startswith(f"{state / METADATA_FILE}: schema 0 to {CURRENT} (0001 ")
    assert telemetry.summary.startswith(f"{state / TELEMETRY_FILE}: schema 0 to {newest} (0001 ")
    assert {e.actor for e in (metadata, telemetry)} == {local_actor()}
    assert {e.object_type for e in (metadata, telemetry)} == {"database"}
    assert main(["db", "migrate"]) == 0
    assert len(_migrations(state)) == 2  # nothing migrated, nothing audited


def test_sec018_the_actor_is_read_before_the_switch_to_the_services_user(
    state: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """SEC-018, E.52: a root run is recorded as root, not as the account it switched to.

    Args:
        state: State directory.
        monkeypatch: Sets the login names and stands in for the switch.

    Returns:
        None

    Raises:
        None
    """
    for name in ("LOGNAME", "USER", "LNAME", "USERNAME"):
        monkeypatch.setenv(name, "root")
    monkeypatch.delenv("SUDO_USER", raising=False)

    def switch() -> None:
        """Become the services' user, as ``drop_to_service_user`` does for a real root run.

        Args:
            None

        Returns:
            None

        Raises:
            None
        """
        for name in ("LOGNAME", "USER", "LNAME", "USERNAME"):
            monkeypatch.setenv(name, "vakr")

    monkeypatch.setattr(cmd_db, "drop_to_service_user", switch)
    assert main(["db", "migrate", "metadata"]) == 0
    assert [e.actor for e in _migrations(state)] == ["cli:root"]


def test_sec018_without_a_metadata_database_the_migration_stands_with_a_note(
    state: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """SEC-018, E.52: the telemetry database alone migrates; the note says why no record.

    Args:
        state: State directory.
        capsys: Output capture.

    Returns:
        None

    Raises:
        None
    """
    assert main(["db", "migrate", "telemetry"]) == 0
    said = capsys.readouterr()
    assert "applied 0001 " in said.out
    assert f"is not audited: there is no {state / METADATA_FILE}" in said.err
    assert not (state / METADATA_FILE).exists()  # the note never creates the database
