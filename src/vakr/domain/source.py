"""What a source says of a device, and the state that counts (META-016, META-021, ADR-040).

A source is an inventory that vakr follows, such as hirdir. It decides some
fields of a record and leaves the others to an admin (META-020). The fields
that vakr has only from a source are in ``FromSource``, apart from those that
a person can type, as ``FromDescription`` is apart from a mark (E.42).

A device's state has two layers (ADR-040, E.45). vakr's own state is a
running status that a person sets on any device. The source's state is what
the device's source says: ``inventory.toml`` or hirdir. Neither undoes the
other. The state that counts has two parts: what is polled, and a
Maintenance mark. The most restrictive polling of the two layers counts (all,
ICMP only, nothing); the mark holds while either layer says Maintenance;
Retired ends the device. The sets of states that a collector polls, and polls
with SNMP, are here too, so that every layer reads one list (7.5, E.44).

Dependencies:
    vakr.domain.checks, enums, ownership: Invariant checks, the states, the owner.

Safety:
    Pure. A HID is a reference to a record, never a secret.

Example:
    >>> stricter(AdminState.ENABLED, AdminState.DISABLED).value
    'disabled'
    >>> stricter(AdminState.MAINTENANCE, None).value
    'maintenance'
    >>> stricter(AdminState.PING, AdminState.MAINTENANCE).value
    'ping'
    >>> marked(AdminState.PING, AdminState.MAINTENANCE)
    True
"""

from dataclasses import dataclass, field
from uuid import UUID

from vakr.domain.checks import require_enum, require_instance, require_name, require_uuid
from vakr.domain.enums import AdminState, DeviceForm, ManagedByKind
from vakr.domain.hardware import DeclaredHardware
from vakr.domain.ownership import ManagedBy

HIRDIR = ManagedBy(ManagedByKind.FILE, "source:hirdir")
"""The owner of records that come from hirdir (E.43, decision 20)."""

_STRICTEST_LAST = (
    AdminState.ENABLED,
    AdminState.MAINTENANCE,
    AdminState.PING,
    AdminState.DISABLED,
    AdminState.RETIRED,
)

POLLED = frozenset({AdminState.ENABLED, AdminState.MAINTENANCE, AdminState.PING})
"""States a collector polls (7.5): a Ping device with ICMP alone (E.44 #2)."""

SNMP_POLLED = frozenset({AdminState.ENABLED, AdminState.MAINTENANCE})
"""States a collector polls with SNMP, and so discovers (7.5, DISC-003, E.44 #2)."""

SETTABLE = tuple(s for s in AdminState if s is not AdminState.RETIRED)
"""States a person sets, mildest first; retiring is its own action (E.44 #6)."""


def stricter(own: AdminState, said: AdminState | None) -> AdminState:
    """Return the state that counts: the most restrictive polling of the two layers (ADR-040).

    The order polls all (Active, Maintenance), then ICMP only (Ping), then
    nothing (Disabled), then Retired. Where both layers poll all, Maintenance
    outranks Active, so the result is Maintenance exactly when all is polled
    and the mark holds. A Ping or Disabled result can carry the mark too:
    ``marked`` says (E.45 #1, which replaces E.44 #1).

    Args:
        own: vakr's own state, which a person sets.
        said: The source's state, or ``None`` when it gives none.

    Returns:
        AdminState: The state that counts; vakr's own when the source gives none.

    Raises:
        None
    """
    return own if said is None else max(own, said, key=_STRICTEST_LAST.index)


def marked(own: AdminState, said: AdminState | None) -> bool:
    """Tell whether the Maintenance mark holds: either layer says Maintenance (E.45 #1).

    Args:
        own: vakr's own state.
        said: The source's state, or ``None`` when it gives none.

    Returns:
        bool: True while either layer is Maintenance and neither is Retired.

    Raises:
        None
    """
    return AdminState.MAINTENANCE in (own, said) and AdminState.RETIRED not in (own, said)


@dataclass(frozen=True, slots=True)
class FromSource:
    """The fields of a device that only an inventory source fills (META-016, E.43).

    Attributes:
        hostname: The host name on record there, without a domain.
        fqdn: The full DNS name on record there.
        operator_hid: The key of the operator that runs the device.
        operator: That operator's label.
        form: What the device is made of. The report to hirdir needs it.
        admin_state: The source's state, or ``None`` when it gives none. For a device that
            ``inventory.toml`` manages, the file's ``admin_state`` (E.45 #2).
        hardware: What hirdir declares of the hardware: model, serial number, and a
            stack's members (ADR-038). Read-only in vakr.
    """

    hostname: str | None = None
    fqdn: str | None = None
    operator_hid: UUID | None = None
    operator: str | None = None
    form: DeviceForm | None = None
    admin_state: AdminState | None = None
    hardware: DeclaredHardware = field(default_factory=DeclaredHardware)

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
        require_instance(self.hardware, DeclaredHardware, "hardware")
