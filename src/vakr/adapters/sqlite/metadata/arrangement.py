"""SQLite repositories of a site's order of devices and of the display settings (E.60, DB-003).

Both tables come with migration 0024. A place is one row beside its device,
removed when it says nothing. The settings are one row, absent until an admin
changes them; the version is checked under SQLite's write lock. The peer copies
both tables whole (MPOS-003).

Dependencies:
    sqlite3 rows via ``SqliteTransaction``.

Safety:
    Every value is a bound parameter; reads are bounded by ``limit``.

Example:
    >>> SqlitePlaceRepository.__name__
    'SqlitePlaceRepository'
"""

import sqlite3
from collections.abc import Iterable
from dataclasses import replace

from vakr.adapters.sqlite.encoding import blob_to_uuid, decode_time, encode_time
from vakr.adapters.sqlite.errors import ErrorContext
from vakr.adapters.sqlite.metadata.transaction import SqliteTransaction
from vakr.domain.display import DisplaySettings, Moves, Shadows
from vakr.domain.errors import ConflictError, ValidationError
from vakr.domain.ids import DeviceId, SiteId
from vakr.domain.site_order import DevicePlace, require_seen

_PLACES = "SELECT device_id, site_id, place, key_device FROM site_device_order"
_PUT = (
    "INSERT INTO site_device_order (device_id, site_id, place, key_device) VALUES (?, ?, ?, ?) "
    "ON CONFLICT (device_id) DO UPDATE SET site_id = excluded.site_id, place = excluded.place, "
    "key_device = excluded.key_device"
)
_SAVE = (
    "INSERT INTO display_setting (id, moves, shadows, updated_at, version) VALUES (1, ?, ?, ?, ?) "
    "ON CONFLICT (id) DO UPDATE SET moves = excluded.moves, shadows = excluded.shadows, "
    "updated_at = excluded.updated_at, version = excluded.version"
)


def _place(r: sqlite3.Row) -> DevicePlace:
    """Decode a place.

    Args:
        r: The row.

    Returns:
        DevicePlace: The place.

    Raises:
        StorageError: If an ID is damaged.
    """
    return DevicePlace(DeviceId(blob_to_uuid(r["device_id"])), SiteId(blob_to_uuid(r["site_id"])),
                       r["place"], bool(r["key_device"]))  # fmt: skip


class SqlitePlaceRepository:
    """The places of devices at their sites, by device ID."""

    def __init__(self, tx: SqliteTransaction) -> None:
        """Bind to a unit of work's transaction.

        Args:
            tx: The open transaction.

        Returns:
            None

        Raises:
            None
        """
        self._tx = tx

    def list_all(self, *, limit: int) -> tuple[DevicePlace, ...]:
        """List the stored places by device ID.

        Args:
            limit: Most rows.

        Returns:
            tuple[DevicePlace, ...]: The places.

        Raises:
            StorageError: If the database cannot be read.
        """
        rows = self._tx.query(f"{_PLACES} ORDER BY device_id LIMIT ?", (max(limit, 0),))
        return tuple(_place(r) for r in rows)

    def put(
        self, places: Iterable[DevicePlace], *, seen: Iterable[DevicePlace] = ()
    ) -> dict[DeviceId, DevicePlace]:
        """Store places, each in place of the device's last one, checked under the write lock.

        Args:
            places: The places.
            seen: What the change rests on, each at the site of the change.

        Returns:
            dict[DeviceId, DevicePlace]: What was stored just before, at any site.

        Raises:
            PlacesChangedError: If a stored place is not the one seen.
            StorageError: If the database cannot be written.
        """
        self._tx.begin_write()  # what follows reads the newest data, and nobody else writes
        stored = {p.device_id: p for p in map(_place, self._tx.query(_PLACES))}
        require_seen(stored, seen)
        for p in places:
            if p.empty:
                self._tx.execute("DELETE FROM site_device_order WHERE device_id = ?",
                                 (p.device_id.bytes,))  # fmt: skip
                continue
            self._tx.execute(_PUT, (p.device_id.bytes, p.site_id.bytes, p.place, int(p.key)),
                             ErrorContext("device", p.device_id))  # fmt: skip
        return stored


class SqliteDisplayRepository:
    """The one record of display settings."""

    def __init__(self, tx: SqliteTransaction) -> None:
        """Bind to a unit of work's transaction.

        Args:
            tx: The open transaction.

        Returns:
            None

        Raises:
            None
        """
        self._tx = tx

    def get(self) -> DisplaySettings:
        """Return the settings in force.

        Args:
            None

        Returns:
            DisplaySettings: The stored ones, else those that vakr came with.

        Raises:
            StorageError: If the database cannot be read.
        """
        rows = self._tx.query("SELECT moves, shadows, updated_at, version FROM display_setting")
        if not rows:
            return DisplaySettings()
        r = rows[0]
        return DisplaySettings(Moves(r["moves"]), Shadows(r["shadows"]), r["version"],
                               decode_time(r["updated_at"]))  # fmt: skip

    def save(self, settings: DisplaySettings) -> DisplaySettings:
        """Replace the settings, checking the version under the write lock.

        Args:
            settings: New values, the version they were based on, and the time.

        Returns:
            DisplaySettings: The stored record with its new version.

        Raises:
            ConflictError: If the stored version is another one.
            ValidationError: If ``updated_at`` is missing.
        """
        if settings.updated_at is None:
            raise ValidationError("a change has a time", field="updated_at")
        self._tx.begin_write()
        stored = self.get()
        if stored.version != settings.version:
            raise ConflictError("display settings", "the installation",
                                expected_version=settings.version,
                                actual_version=stored.version)  # fmt: skip
        new = replace(settings, version=stored.version + 1)
        self._tx.execute(_SAVE, (new.moves.value, new.shadows.value,
                                 encode_time(settings.updated_at), new.version))  # fmt: skip
        return new
