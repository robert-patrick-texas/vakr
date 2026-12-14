"""What an inventory source says of a device, and the state that counts (META-016, META-021, E.43).

A source is an inventory that vakr follows, such as hirdir. It decides some
fields of a record and leaves the others to an admin (META-020). The fields
that vakr has only from a source are in ``FromSource``, apart from those that
a person can type, as ``FromDescription`` is apart from a mark (E.42).

Both vakr and a source can stop a device, and neither undoes the other's
stop. Each side's state is stored, and the stricter one counts.

Dependencies:
    vakr.domain.checks, enums, ownership: Invariant checks, the states, the owner.

Safety:
    Pure. A HID is a reference to a record, never a secret.

Example:
    >>> stricter(AdminState.ENABLED, AdminState.DISABLED).value
    'disabled'
    >>> stricter(AdminState.MAINTENANCE, None).value
    'maintenance'
"""

from dataclasses import dataclass
from uuid import UUID

from vakr.domain.checks import require_enum, require_name, require_uuid
from vakr.domain.enums import AdminState, DeviceForm, ManagedByKind
from vakr.domain.ownership import ManagedBy

HIRDIR = ManagedBy(ManagedByKind.FILE, "source:hirdir")
"""The owner of records that come from hirdir (E.43, decision 20)."""

_STRICTEST_LAST = (
    AdminState.ENABLED,
    AdminState.MAINTENANCE,
    AdminState.DISABLED,
    AdminState.RETIRED,
)


def stricter(own: AdminState, said: AdminState | None) -> AdminState:
    """Return the state that counts: the stricter of vakr's and the source's (META-021).

    Args:
        own: The state an admin or a file set in vakr.
        said: The source's state, or ``None`` when it gives none.

    Returns:
        AdminState: The stricter one; vakr's own when the source gives none.

    Raises:
        None
    """
    return own if said is None else max(own, said, key=_STRICTEST_LAST.index)


@dataclass(frozen=True, slots=True)
class FromSource:
    """The fields of a device that only an inventory source fills (META-016, E.43).

    Attributes:
        hostname: The host name on record there, without a domain.
        fqdn: The full DNS name on record there.
        operator_hid: The key of the operator that runs the device.
        operator: That operator's label.
        form: What the device is made of. The report to hirdir needs it.
        admin_state: The source's state, or ``None`` when it gives none.
    """

    hostname: str | None = None
    fqdn: str | None = None
    operator_hid: UUID | None = None
    operator: str | None = None
    form: DeviceForm | None = None
    admin_state: AdminState | None = None

    def __post_init__(self) -> None:
        """Validate what the source said.

        Args:
            None

        Returns:
            None

        Raises:
            ValidationError: If a field breaks its rule.
        """
        require_name(self.hostname, "hostname", optional=True)
        require_name(self.fqdn, "fqdn", optional=True)
        require_uuid(self.operator_hid, "operator_hid", optional=True)
        require_name(self.operator, "operator", optional=True)
        require_enum(self.form, DeviceForm, "form", optional=True)
        require_enum(self.admin_state, AdminState, "source_admin_state", optional=True)
