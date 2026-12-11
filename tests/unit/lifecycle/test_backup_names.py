"""Backup names in the master time zone, ordered by moment, never by text (TIME-T04, ADR-039).

Self-update names its archives with the time in the master time zone and
its offset from UTC, as hirdir does (``20261112T210000-0500``). In the hour
that comes twice when clocks go back, two archives get two names, and the
text of such names does not sort by time, so pruning and rollback order
archives by when they were written (UPD-002, UPD-005).

Dependencies:
    tests.unit.lifecycle.helpers: The updater harness.
    vakr.lifecycle.update.backup: The archives.

Example:
    $ uv run pytest tests/unit/lifecycle/test_backup_names.py
"""

import os
from datetime import UTC, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from tests.unit.lifecycle.helpers import Harness
from vakr.lifecycle.update import backup
from vakr.lifecycle.update.policy import Request
from vakr.lifecycle.update.versions import Version

NEW_YORK = ZoneInfo("America/New_York")
EDT_0130 = datetime(2026, 11, 1, 5, 30, tzinfo=UTC)
"""01:30 EDT on the day clocks go back."""
EST_0110 = datetime(2026, 11, 1, 6, 10, tzinfo=UTC)
"""01:10 EST: 40 minutes later, but an earlier wall time."""
EST_0130 = datetime(2026, 11, 1, 6, 30, tzinfo=UTC)
"""01:30 EST: the same wall time as ``EDT_0130``, one hour later."""


def _archive(store: Path, config: Path, state: Path, moment: datetime) -> Path:
    """Write an archive named in New York time, with the moment as its modification time.

    Args:
        store: Backup directory.
        config: Configuration directory.
        state: State directory.
        moment: When it was written (UTC).

    Returns:
        Path: The archive.

    Raises:
        OSError: If writing fails.
    """
    made = backup.create_backup(config, state, store, moment.astimezone(NEW_YORK))
    os.utime(made, (moment.timestamp(), moment.timestamp()))
    return made


def test_time_t04_the_repeated_hour_gives_two_names_and_order_follows_time(
    tmp_path: Path,
) -> None:
    """TIME-T04, UPD-002: names differ by offset; the newest by time is kept, not by text.

    Args:
        tmp_path: Temporary directory.

    Returns:
        None

    Raises:
        None
    """
    config, state, store = tmp_path / "etc", tmp_path / "state", tmp_path / "backups"
    config.mkdir()
    state.mkdir()
    first, second, third = (
        _archive(store, config, state, m) for m in (EDT_0130, EST_0110, EST_0130)
    )
    assert first.name == "pre-update-20261101T013000-0400.tar.gz"
    assert second.name == "pre-update-20261101T011000-0500.tar.gz"
    assert third.name == "pre-update-20261101T013000-0500.tar.gz"
    assert sorted(backup.list_backups(store)) == [second, first, third]  # the text misleads
    assert backup.list_backups(store) == [first, second, third]
    assert backup.prune_backups(store, keep=1) == [first, second]
    assert backup.list_backups(store) == [third]


def test_time_t04_self_update_names_its_archive_in_the_master_zone(harness: Harness) -> None:
    """TIME-T04, UPD-002: the pre-update archive carries the master time zone's offset.

    Args:
        harness: Updater with fakes, bound to America/New_York.

    Returns:
        None

    Raises:
        None
    """
    h = harness
    h.publish("7.2.0")
    h.publish("7.3.0")
    assert h.updater.update(Version.parse("7.2.0"), Request(), lambda _q: True).status == "updated"
    (archive,) = backup.list_backups(h.kit.layout.backups_dir)
    made = datetime.strptime(archive.name.removeprefix("pre-update-")[:20], "%Y%m%dT%H%M%S%z")
    assert made.utcoffset() == made.astimezone(NEW_YORK).utcoffset()
