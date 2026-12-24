"""In-memory repositories of a site's order of devices and of the display settings (E.60, DB-003).

The reference implementation of ``PlaceRepository`` and ``DisplayRepository``:
rows staged in the unit of work's transaction. The display settings are one row
with a version, checked again at commit.

Dependencies:
    vakr.adapters.memory.metadata_store: The transaction overlay.

Safety:
    In-process only; suitable for tests and simulations.

Example:
    >>> from vakr.adapters.memory.metadata_store import MemoryMetadataStore
    >>> MemoryDisplayRepository(Transaction(MemoryMetadataStore())).get().version
    1
"""

from collections.abc import Iterable
from dataclasses import dataclass, replace
from uuid import UUID

from vakr.adapters.memory.metadata_store import Transaction
from vakr.domain.display import DisplaySettings
from vakr.domain.errors import ConflictError, ValidationError
from vakr.domain.ids import DeviceId
from vakr.domain.site_order import DevicePlace, require_seen

_ONE = UUID(int=1)
"""The key of the one row of display settings."""


@dataclass(frozen=True, slots=True)
class _Row[T]:
    """A row of the store, which keys its rows by ``id``.

    Attributes:
        id: The key.
        value: The record.
        version: Its version; for a place, how often it was stored, so that a commit sees that
            another one came first.
    """

    id: UUID
    value: T
    version: int = 1


class MemoryPlaceRepository:
    """The places of devices at their sites, by device ID."""

    def __init__(self, tx: Transaction) -> None:
        """Bind the repository to a transaction.

        Args:
            tx: The unit of work's transaction.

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
            None
        """
        rows = sorted(self._tx.records("device_place"), key=lambda r: r.id.bytes)
        return tuple(r.value for r in rows[: max(limit, 0)])

    def put(
        self, places: Iterable[DevicePlace], *, seen: Iterable[DevicePlace] = ()
    ) -> dict[DeviceId, DevicePlace]:
        """Stage places, each in place of the device's last one; an empty one removes it.

        Args:
            places: The places.
            seen: What the change rests on, each at the site of the change.

        Returns:
            dict[DeviceId, DevicePlace]: What was stored just before, at any site.

        Raises:
            PlacesChangedError: If a stored place is not the one seen.
        """
        rows = {DeviceId(r.id): r for r in self._tx.records("device_place")}
        stored = {i: r.value for i, r in rows.items()}
        require_seen(stored, seen)
        for p in places:
            had = rows.get(p.device_id)
            if p.empty:
                self._tx.delete("device_place", p.device_id)
            else:
                version = 1 if had is None else had.version + 1
                self._tx.put("device_place", _Row(p.device_id, p, version),
                             None if had is None else had.version)  # fmt: skip
        return stored


class MemoryDisplayRepository:
    """The one record of display settings."""

    def __init__(self, tx: Transaction) -> None:
        """Bind the repository to a transaction.

        Args:
            tx: The unit of work's transaction.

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
            None
        """
        row: _Row[DisplaySettings] | None = self._tx.get("display_setting", _ONE)
        return row.value if row is not None else DisplaySettings()

    def save(self, settings: DisplaySettings) -> DisplaySettings:
        """Stage new settings, checking the version.

        Args:
            settings: New values, the version they were based on, and the time.

        Returns:
            DisplaySettings: The staged record with its new version.

        Raises:
            ConflictError: If the stored version is another one.
            ValidationError: If ``updated_at`` is missing.
        """
        if settings.updated_at is None:
            raise ValidationError("a change has a time", field="updated_at")
        stored = self.get()
        if stored.version != settings.version:
            raise ConflictError("display settings", "the installation",
                                expected_version=settings.version,
                                actual_version=stored.version)  # fmt: skip
        new = replace(settings, version=stored.version + 1)
        first = self._tx.get("display_setting", _ONE) is None
        self._tx.put("display_setting", _Row(_ONE, new, new.version),
                     None if first else stored.version)  # fmt: skip
        return new
