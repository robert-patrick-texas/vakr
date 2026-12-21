"""Read a bundle's devices and tombstones (META-016, META-017, blueprint E.43).

vakr takes of a device what it polls, shows and reports, and what hirdir
declares of its hardware (ADR-038). The format's other fields, such as its
asset tag and its platform (contract 1.4.0, D-10), are known and passed over (E.50).

Dependencies:
    ipaddress: The one way to write an address.
    vakr.inventory.source.places, records, rows, values: Bounds, records and reads.

Safety:
    Pure. An address is checked for its form alone. The guardrails (15.5) are for
    the plan, which refuses one device and not the bundle.

Example:
    >>> from vakr.inventory.source.rows import Seen
    >>> row = Row({"management_addresses": [{"address": "192.0.2.1", "primary": True}]}, "", Seen())
    >>> primary_address(row)
    '192.0.2.1'
"""

from collections.abc import Mapping
from ipaddress import ip_address

from vakr.inventory.source.declared import read_hardware, read_stacks
from vakr.inventory.source.places import COMMON, MAX_NAME
from vakr.inventory.source.records import Registration, SourceDevice, Tombstone
from vakr.inventory.source.rows import Row, harmless
from vakr.inventory.source.values import MAX_ID, hid, hids, moment, reference, system, word

MAX_HOSTNAME = 255
MAX_FQDN = 253
MAX_ADDRESS = 45  # the longest text of an IPv6 address

DEVICE_FIELDS = COMMON | {
    "registrations", "name", "hostname", "fqdn", "site_id", "location_id", "operator_id",
    "group_id", "form", "management_addresses", "serial_number", "asset_tag", "vendor", "pid",
    "model_name", "catalog_entry_hid", "kind", "type", "function", "platform", "admin_state",
    "replaces",
}  # fmt: skip
REGISTRATION_FIELDS = frozenset({"system", "status", "id", "confirmed_at"})
ADDRESS_FIELDS = frozenset({"address", "primary", "network"})
TOMBSTONE_FIELDS = frozenset({"entity", "id", "hid", "retired_at", "reason", "replaced_by"})

_MAY_BE_LEFT_OUT = frozenset(
    {"hostname", "fqdn", "site_id", "operator_id", "form", "admin_state", "management_addresses"}
)


def read_devices(top: Row, labels: Mapping[str, str]) -> tuple[SourceDevice, ...]:
    """Read the devices.

    Args:
        top: The bundle.
        labels: The label of each operator, by its key.

    Returns:
        tuple[SourceDevice, ...]: The devices.

    Raises:
        BundleError: At the first field that breaks the format.
    """
    stacks = read_stacks(top)
    return tuple(_device(row, labels, stacks) for row in top.rows("devices"))


def _device(row: Row, labels: Mapping[str, str], stacks: Mapping[str, tuple[Row, frozenset[str]]]
            ) -> SourceDevice:  # fmt: skip
    """Read one device.

    Args:
        row: The device.
        labels: The label of each operator, by its key.
        stacks: The device group of each stack, by its key, which is its device's.

    Returns:
        SourceDevice: The record.

    Raises:
        BundleError: At the first field that breaks the format.
    """
    row.note_unknown(DEVICE_FIELDS)
    for name, held_in in (("location_id", "locations"), ("group_id", "device_groups")):
        reference(row, name, held_in)  # not kept, but a full bundle holds what it names
    operator_id = reference(row, "operator_id", "operators")
    given = row.given(_MAY_BE_LEFT_OUT)
    if "management_addresses" in given:
        given = given - {"management_addresses"} | {"address"}
    key = row.required("id", MAX_ID)
    return SourceDevice(
        id=key,
        hid=hid(row),
        name=row.required("name", MAX_NAME),
        hostname=row.text("hostname", MAX_HOSTNAME),
        fqdn=row.text("fqdn", MAX_FQDN),
        site_id=reference(row, "site_id", "sites"),
        operator_id=operator_id,
        operator=labels.get(operator_id or ""),
        form=word(row, "form"),
        address=primary_address(row),
        admin_state=word(row, "admin_state"),
        registrations=_registrations(row),
        replaces=hids(row, "replaces"),
        record_status=word(row, "record_status"),
        given=given,
        hardware=read_hardware(row, stacks.get(key)),
    )


def _registrations(row: Row) -> tuple[Registration, ...]:
    """Read the registrations of a device.

    Args:
        row: The device.

    Returns:
        tuple[Registration, ...]: At most one for each system.

    Raises:
        BundleError: If one breaks the format, or a system has two.
    """
    found: dict[str, Registration] = {}
    for item in row.rows("registrations"):
        item.note_unknown(REGISTRATION_FIELDS)
        name, status = system(item, "system"), harmless(item.required("status", MAX_ID))
        if name in found:
            raise item.error("system", "has an earlier registration of this device too")
        found[name] = Registration(name, status, item.text("id", MAX_ID, empty=False))
    return tuple(found.values())


def primary_address(row: Row) -> str | None:
    """Read the management address that tools use first.

    Args:
        row: The device.

    Returns:
        str | None: The address that is marked primary. ``None`` when none is:
        vakr doesn't choose one.

    Raises:
        BundleError: If an address breaks the format, or two are marked.
    """
    primary = None
    for item in row.rows("management_addresses"):
        item.note_unknown(ADDRESS_FIELDS)
        address = item.required("address", MAX_ADDRESS)
        if not _is_canonical(address):
            raise item.error("address", "is not an IP address in its canonical form")
        marked = item.value("primary")
        if marked is not None and not isinstance(marked, bool):
            raise item.error("primary", "must be true or false")
        if marked and primary is not None:
            raise item.error("primary", "marks a second address of this device")
        primary = address if marked else primary
    return primary


def _is_canonical(text: str) -> bool:
    """Tell whether an address is written in the one way that the format takes.

    Args:
        text: The address.

    Returns:
        bool: ``False`` for a name, for capitals or extra zeros, and for a zone.

    Raises:
        None
    """
    try:
        return ip_address(text).compressed == text and "%" not in text
    except ValueError:
        return False


def read_tombstones(top: Row) -> tuple[Tombstone, ...]:
    """Read what has ended, of every kind of record.

    Args:
        top: The bundle.

    Returns:
        tuple[Tombstone, ...]: The tombstones.

    Raises:
        BundleError: At the first field that breaks the format.
    """
    found = []
    for row in top.rows("tombstones"):
        row.note_unknown(TOMBSTONE_FIELDS)
        found.append(
            Tombstone(
                entity=harmless(row.required("entity", MAX_ID)),
                id=row.required("id", MAX_ID),
                hid=hid(row),
                retired_at=moment(row, "retired_at"),
                reason=word(row, "reason"),
                replaced_by=row.text("replaced_by", MAX_ID),
            )
        )
    return tuple(found)
