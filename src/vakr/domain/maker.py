"""The maker of a device: one name, where it comes from, and whether it is confirmed (E.76).

A Catalyst 9300 leaves ``entPhysicalMfgName`` blank, and Cisco's routers and
switches spell their maker in several ways. The enterprise number says who made
a device without a word: the arc after ``1.3.6.1.4.1.`` in its ``sysObjectID``.
hirdir's catalog names that number, else the built-in list. The chassis'
``entPhysicalVendorType`` holds the same number, so it confirms the maker.

1. Two numbers that disagree give no name: vakr never guesses.
2. Else the number gives the name: from hirdir's catalog, then the built-in list.
3. Else the device's own words stand in, then the vendor of the model that vakr
   recognizes from the catalog (E.47 #4).

``maker`` is the one rule for the device page, the command line, the API, the
device list and the CSV export. The report to hirdir never uses it: that gives
what the device itself says (E.46 #38).

Dependencies:
    vakr.domain.model_catalog: The catalog, indexed.
    vakr.domain.observed_identity: The two numbers and the device's own words.

Safety:
    Pure. A name may come from a device or from hirdir and is untrusted: every
    front end escapes it where it shows it.

Example:
    >>> from vakr.domain.observed_identity import device_hardware
    >>> maker(device_hardware({}), None).reason
    <MissingReason.NOT_READ: 'not_read'>
"""

from collections.abc import Mapping
from dataclasses import dataclass
from enum import StrEnum
from types import MappingProxyType

from vakr.domain.model_catalog import ModelIndex, recognized
from vakr.domain.observed_identity import DeviceHardware
from vakr.domain.set_values import MissingReason

BUILT_IN: Mapping[int, str] = MappingProxyType({9: "Cisco"})
"""The makers that vakr names without a catalog, by IANA enterprise number (E.76)."""


class MakerSource(StrEnum):
    """Where the name of a maker comes from."""

    CATALOG = "catalog"
    BUILT_IN = "built_in"
    DEVICE = "device"
    MODEL = "model"


@dataclass(frozen=True, slots=True)
class Maker:
    """The maker of a device, by the one rule.

    Attributes:
        name: Its name; ``None`` when nothing names it, or two numbers disagree.
        source: The enterprise number by ``catalog`` or ``built_in``, the ``device``'s own
            words, or the recognized ``model``'s vendor; ``None`` without a name.
        confirmed: Whether the chassis gives the same enterprise number as ``sysObjectID``.
        reason: Why there is no name; ``None`` with one.
    """

    name: str | None
    source: MakerSource | None
    confirmed: bool
    reason: MissingReason | None


def maker(seen: DeviceHardware, index: ModelIndex | None) -> Maker:
    """Name the maker of a device (E.76).

    Args:
        seen: What the device's stored sets show.
        index: hirdir's catalog, indexed; ``None`` while no copy was read.

    Returns:
        Maker: The name with its source, or why there is none.

    Raises:
        None
    """
    i = seen.identity
    if i.two_makers:
        return Maker(None, None, False, MissingReason.CONFLICT)
    confirmed = i.number is not None and i.enterprise_number == i.chassis_number
    if i.number is not None:
        listed = None if index is None else index.vendor_of(i.number)
        if listed is not None:
            return Maker(listed.name, MakerSource.CATALOG, confirmed, None)
        if i.number in BUILT_IN:
            return Maker(BUILT_IN[i.number], MakerSource.BUILT_IN, confirmed, None)
    if i.vendor is not None:
        return Maker(i.vendor, MakerSource.DEVICE, confirmed, None)
    model = None if index is None else recognized(index, seen).vendor
    # A vendor with another number than the device's: the PID alone would be a guess.
    if model is not None and (i.number is None or model.enterprise_number in (None, i.number)):
        return Maker(model.name, MakerSource.MODEL, confirmed, None)
    return Maker(None, None, confirmed, i.reasons.get("vendor", MissingReason.NOT_FOUND))
