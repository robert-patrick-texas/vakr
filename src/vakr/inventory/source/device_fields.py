"""One device of a bundle in vakr's terms: a new record, and what only the source says.

Dependencies:
    vakr.domain: The records, the states and the forms.

Safety:
    Pure.

Example:
    >>> from_source(SourceDevice("d1", None, "r1"), FromSource(hostname="r1"), None).hostname
    'r1'
"""

from datetime import datetime
from uuid import UUID

from vakr.domain.enums import AdminState, DeviceForm
from vakr.domain.ids import DeviceId, new_id
from vakr.domain.inventory import Device
from vakr.domain.source import HIRDIR, FromSource
from vakr.inventory.source.declared import declared
from vakr.inventory.source.records import SourceDevice

_FORMS = {form.value: form for form in DeviceForm}


def new_device(known_as: UUID | None, credential: str | None, now: datetime) -> Device:
    """Start a device that vakr doesn't have.

    It takes the ID that hirdir knows it by, if there is one: hirdir refuses a report that
    gives another (E.43 #7).

    Args:
        known_as: vakr's ID in hirdir's registration, where vakr has no such device.
        credential: The SNMP credential of a new device, if one is set.
        now: When it is made (UTC).

    Returns:
        Device: A record whose name and address ``Draft.want`` sets.

    Raises:
        None
    """
    key = new_id(DeviceId) if known_as is None else DeviceId(known_as)
    return Device(key, str(key), "new.invalid", HIRDIR, now, now, credential_ref=credential)


def from_source(one: SourceDevice, had: FromSource, state: AdminState | None) -> FromSource:
    """Return what hirdir alone says of a device (E.43 #4: a field left out keeps its value).

    That includes the hardware that hirdir declares (ADR-038, E.46 #31).

    Args:
        one: The device in hirdir.
        had: What vakr has of it so far.
        state: hirdir's state; ``None`` ends an old one.

    Returns:
        FromSource: The fields.

    Raises:
        ValidationError: If a text breaks a rule of vakr's.
    """
    # Left out, or a word that vakr doesn't know: the form stays. A new device is single.
    form = _FORMS.get(one.form or "", had.form) or DeviceForm.SINGLE
    operator = (UUID(one.operator_id) if one.operator_id else None, one.operator)
    return FromSource(
        one.hostname if "hostname" in one.given else had.hostname,
        one.fqdn if "fqdn" in one.given else had.fqdn,
        *(operator if "operator_id" in one.given else (had.operator_hid, had.operator)),
        form,
        state,
        declared(one.hardware, had.hardware),
    )
