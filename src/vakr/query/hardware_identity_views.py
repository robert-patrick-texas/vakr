"""Who made a device and what it is, in the API's shapes: a part of ``HardwareView`` (E.46, E.76).

``IdentityOut`` is what the device says of itself, in its own words. ``MakerOut``
is the maker that vakr names from it (E.76), and ``ModelOut`` the model that vakr
recognizes from the catalog (E.47). A missing value is ``null``, and its field's
name is a key of ``reasons`` (DISC-008).

Dependencies:
    dataclasses, uuid: Frozen records; vakr.domain: enums and reasons.

Safety:
    Text that a device or hirdir gives is untrusted: every front end escapes it
    where it shows it.

Example:
    >>> MakerOut("Cisco", MakerSource.BUILT_IN, True, "from the SNMP ID", {}).name
    'Cisco'
"""

from dataclasses import dataclass
from uuid import UUID

from vakr.domain.maker import MakerSource
from vakr.domain.model_catalog import MatchedBy
from vakr.domain.set_values import MissingReason

type Reasons = dict[str, MissingReason]


@dataclass(frozen=True, slots=True)
class IdentityOut:
    """What the device says it is: from its chassis, or a stack's active member.

    Attributes:
        vendor: The maker's name in the device's own words (``entPhysicalMfgName``).
        pid: The model name (``entPhysicalModelName``).
        serial_number: The serial number (``entPhysicalSerialNum``).
        enterprise_number: The arc after ``1.3.6.1.4.1.`` in ``sysObjectID``.
        chassis_number: The same arc in the chassis' ``entPhysicalVendorType``.
        software: The software version in ``sysDescr``, else ``entPhysicalSoftwareRev``.
        reasons: Why each ``null`` field is missing.
    """

    vendor: str | None
    pid: str | None
    serial_number: str | None
    enterprise_number: int | None
    chassis_number: int | None
    software: str | None
    reasons: Reasons


@dataclass(frozen=True, slots=True)
class MakerOut:
    """The maker that vakr names: one name for one maker (E.76).

    Attributes:
        name: The name, from the enterprise number where it is known.
        source: ``catalog`` or ``built_in`` for a name from the enterprise number,
            ``device`` for the device's own words, ``model`` for the recognized model's vendor.
        confirmed: Whether the chassis gives the same enterprise number as ``sysObjectID``.
        note: Where the name comes from, for people, with the device's own words where
            they differ; both numbers where they disagree.
        reasons: Why ``name`` is ``null``: ``conflict`` where the two numbers disagree.
    """

    name: str | None
    source: MakerSource | None
    confirmed: bool
    note: str | None
    reasons: Reasons


@dataclass(frozen=True, slots=True)
class ModelOut:
    """The model that vakr recognizes from the catalog (ADR-038 phase 1b, E.47 #3).

    Attributes:
        catalog_entry_hid: The model's entry: the device's ``observed_catalog_entry_hid``.
        vendor: The vendor's name in the catalog, from the enterprise number.
        pid: The model's PID in the catalog.
        model_name: The model's name for people.
        matched_by: ``pid``, ``alias`` or ``sys_object_id``.
        reasons: Why each ``null`` field is missing.
    """

    catalog_entry_hid: UUID | None
    vendor: str | None
    pid: str | None
    model_name: str | None
    matched_by: MatchedBy | None
    reasons: Reasons
