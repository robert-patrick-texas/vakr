"""What people decide about the views: a site's order of devices, and the display settings (E.60).

Rules every backend follows (the contract suite in
``tests/contract/contract_arrangement.py`` checks them):

- ``places.put`` stores one place for each device, in place of the one it had. A
  place without a number and without the mark removes the row;
- ``places.put`` compares ``seen`` with what is stored at the moment of the write,
  under the write lock where the store has one, and never with an earlier read of
  the same unit of work. Where one differs, it stores nothing and raises
  ``PlacesChangedError``. So of two people who save at once, one is refused;
- ``places.list_all`` is ordered by device ID and bounded by ``limit``;
- neither changes the device's record, its version, or the change counter;
- ``display.get`` returns the values that vakr came with while nobody changed
  them, as version 1;
- ``display.save`` raises ``ConflictError`` when the stored version is not the one
  that the change was based on (DB-003), and stores ``version + 1``.

Dependencies:
    vakr.domain: The records.

Safety:
    No driver types; no write happens outside a unit of work.

Example:
    >>> PlaceRepository.__name__, DisplayRepository.__name__
    ('PlaceRepository', 'DisplayRepository')
"""

from collections.abc import Iterable
from typing import Protocol

from vakr.domain.display import DisplaySettings
from vakr.domain.ids import DeviceId
from vakr.domain.site_order import DevicePlace


class PlaceRepository(Protocol):
    """The places of devices at their sites, by device ID."""

    def list_all(self, *, limit: int) -> tuple[DevicePlace, ...]:
        """List the stored places by device ID.

        Args:
            limit: Most rows.

        Returns:
            tuple[DevicePlace, ...]: The places.

        Raises:
            StorageError: If the store cannot be read.
        """
        ...

    def put(
        self, places: Iterable[DevicePlace], *, seen: Iterable[DevicePlace] = ()
    ) -> dict[DeviceId, DevicePlace]:
        """Store places, each in place of the device's last one; an empty one removes it.

        Args:
            places: The places.
            seen: What the change rests on, each at the site of the change.

        Returns:
            dict[DeviceId, DevicePlace]: What was stored just before, at any site.

        Raises:
            PlacesChangedError: If a stored place is not the one seen.
            StorageError: If the store cannot be written.
        """
        ...


class DisplayRepository(Protocol):
    """The one record of display settings."""

    def get(self) -> DisplaySettings:
        """Return the settings in force.

        Args:
            None

        Returns:
            DisplaySettings: The stored ones, else those that vakr came with.

        Raises:
            StorageError: If the store cannot be read.
        """
        ...

    def save(self, settings: DisplaySettings) -> DisplaySettings:
        """Replace the settings, checking the optimistic version.

        Args:
            settings: New values; ``version`` is the version they were based on, and
                ``updated_at`` the time of the change.

        Returns:
            DisplaySettings: The stored record with its new version.

        Raises:
            ConflictError: If the stored version is another one.
            ValidationError: If ``updated_at`` is missing.
        """
        ...


class ArrangementRepositories(Protocol):
    """The part of a metadata unit of work that holds what people arranged."""

    @property
    def places(self) -> PlaceRepository:
        """The places of devices at their sites.

        Args:
            None

        Returns:
            PlaceRepository: The repository.

        Raises:
            None
        """
        ...

    @property
    def display(self) -> DisplayRepository:
        """The display settings.

        Args:
            None

        Returns:
            DisplayRepository: The repository.

        Raises:
            None
        """
        ...
