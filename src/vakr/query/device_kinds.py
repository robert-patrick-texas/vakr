"""The kind of a device: the type of its model, by one rule (E.60 #17, E.61 #10).

The counts of a site and the selection of a custom page both speak of kinds, so both ask
here. A name proves nothing, so vakr never guesses a kind from it.

Dependencies:
    vakr.domain: The device, and the word for a kind that nobody knows.

Safety:
    Pure.

Example:
    >>> UNKNOWN_KIND
    'Kind not known'
"""

from collections.abc import Mapping

from vakr.domain.device_terms import UNKNOWN_KIND
from vakr.domain.ids import DeviceId
from vakr.domain.inventory import Device


def kind_of(device: Device, seen: Mapping[DeviceId, str]) -> str:
    """Name the kind of a device.

    Args:
        device: The device.
        seen: The type of each model that vakr recognizes (``types_seen``).

    Returns:
        str: The type that vakr recognizes, such as ``switch``; else the one that hirdir
        gives, which comes from the same catalog; else ``Kind not known``.

    Raises:
        None
    """
    return seen.get(device.id) or device.from_source.hardware.type or UNKNOWN_KIND
