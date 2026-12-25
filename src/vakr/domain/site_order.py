"""A device's place in our order of a site's devices (UI-005, E.60 #20 to #22).

People know which router of a site matters. A number orders the devices of a
site, lower first, and a mark puts the key devices above the rest. There is one
order for everybody. It stands beside the device's record, so it changes nothing
that is collected, and it holds only at the site where it was given.

Dependencies:
    vakr.domain.checks: Shared invariant checks.
    vakr.domain.interest: The range of a display number, as for interfaces.

Safety:
    Pure record; no free text.

Example:
    >>> from uuid import UUID
    >>> p = DevicePlace(DeviceId(UUID(int=1)), SiteId(UUID(int=2)), 10, True)
    >>> p.place, p.key, p.empty
    (10, True, False)
"""

from collections.abc import Iterable, Mapping
from dataclasses import dataclass

from vakr.domain.checks import require_bool, require_int, require_uuid
from vakr.domain.errors import DomainError
from vakr.domain.ids import DeviceId, SiteId
from vakr.domain.interest import MAX_DISPLAY_RANK, MIN_DISPLAY_RANK
from vakr.domain.plurals import counted


@dataclass(frozen=True, slots=True)
class DevicePlace:
    """A device's number and key mark at one site.

    Attributes:
        device_id: The device.
        site_id: The site where they hold.
        place: The number, lower first; ``None`` for none.
        key: A key device of the site.
    """

    device_id: DeviceId
    site_id: SiteId
    place: int | None = None
    key: bool = False

    def __post_init__(self) -> None:
        """Validate the place.

        Args:
            None

        Returns:
            None

        Raises:
            ValidationError: If the number is out of range or an ID is not one.
        """
        require_uuid(self.device_id, "device_id")
        require_uuid(self.site_id, "site_id")
        require_int(self.place, "place", minimum=MIN_DISPLAY_RANK, maximum=MAX_DISPLAY_RANK,
                    optional=True)  # fmt: skip
        require_bool(self.key, "key")

    @property
    def empty(self) -> bool:
        """Whether nobody arranged the device: such a place is not stored.

        Args:
            None

        Returns:
            bool: True without a number and without the mark.

        Raises:
            None
        """
        return self.place is None and not self.key


class PlacesChangedError(DomainError):
    """A stored place is not the one that a change rests on (E.60 #21).

    Attributes:
        devices: Each device whose stored place differs.
    """

    def __init__(self, devices: tuple[DeviceId, ...]) -> None:
        """Create the error.

        Args:
            devices: The devices, at least one.

        Returns:
            None

        Raises:
            None
        """
        super().__init__(
            f"the place of {counted(len(devices), 'device')} changed since it was read"
        )
        self.devices = devices


def place_at(stored: DevicePlace | None, device_id: DeviceId, site_id: SiteId) -> DevicePlace:
    """Return a device's place at a site: the stored one, if it was given there.

    Args:
        stored: The stored place, at any site.
        device_id: The device.
        site_id: The site asked about.

    Returns:
        DevicePlace: An empty one where nobody arranged the device at this site.

    Raises:
        None
    """
    if stored is None or stored.site_id != site_id:
        return DevicePlace(device_id, site_id)
    return stored


def require_seen(stored: Mapping[DeviceId, DevicePlace], seen: Iterable[DevicePlace]) -> None:
    """Refuse a change that rests on places which are no longer stored.

    Args:
        stored: The stored places, by device.
        seen: What the caller read, each at the site of the change.

    Returns:
        None

    Raises:
        PlacesChangedError: Naming every device that differs.
    """
    changed = tuple(p.device_id for p in seen
                    if place_at(stored.get(p.device_id), p.device_id, p.site_id) != p)  # fmt: skip
    if changed:
        raise PlacesChangedError(changed)
