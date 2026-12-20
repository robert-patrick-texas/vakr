"""What a policy rule can match on for one interface (POLICY-003).

``InterfaceFacts`` gathers, for one interface, the inventory and discovery
facts a rule may select on: the device's name, address, site, tags, and
groups; the IF-MIB identity and state (``ifName``, ``ifDescr``, ``ifAlias``,
``ifType``, ``ifIndex``, admin/oper status); addresses; whether it is
physical; the operator's explicit annotations; circuit metadata; and the
device's hardware facts (ADR-038). ``DEVICE_FIELDS`` are the facts of the
device alone, which an object set matches on. It is defined here, not in
the domain model, so the policy engine stays a pure function of plain values
and can be explained from a fixture file before inventory storage exists.

``None`` means "not known" and is different from an empty string: an
interface with ``if_alias = ""`` has a blank description, while
``if_alias = None`` means the description was never collected. Unknown
values match no pattern (missing data is never coerced, blueprint 4.3).

Dependencies:
    vakr.domain.enums: IF-MIB status values and the device form.
    vakr.policy.facts_parts: Annotations, circuit and hardware facts.

Safety:
    Facts carry no credentials. ``ifIndex`` is a match field only, never
    identity (IFID-001).

Example:
    >>> f = InterfaceFacts("edge-rtr1", if_name="GigabitEthernet0/0/0", if_index=1)
    >>> field_values(f, MatchField.IFNAME), field_values(f, MatchField.IFINDEX)
    (('GigabitEthernet0/0/0',), ('1',))
"""

from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from enum import StrEnum

from vakr.domain.enums import DeviceForm, IfAdminStatus, IfOperStatus
from vakr.policy.facts_parts import Annotations, Circuit, HardwareFacts

__all__ = [
    "Annotations", "Circuit", "HardwareFacts", "InterfaceFacts", "MatchField", "field_values",
]  # fmt: skip


@dataclass(frozen=True, slots=True)
class InterfaceFacts:
    """Everything policy rules may match on for one interface; immutable.

    Attributes:
        device_name: Inventory name of the device.
        device_address: Poll address or DNS name.
        site: Every text that names the device's site: its name, its code, and its
            path (E.41); empty when the device has no site.
        device_tags: Device tags (META-005).
        device_groups: Device groups (META-005).
        if_index: Current ``ifIndex``; a match field, never identity.
        if_name: ``ifName``, for example ``GigabitEthernet0/0/0``.
        if_descr: ``ifDescr``.
        if_alias: ``ifAlias``, the operator-set description.
        if_type: IANAifType number, for example 6 for ``ethernetCsmacd``.
        addresses: Interface addresses in ``address/prefix`` form.
        physical: ``True`` for a physical port, ``False`` for a logical
            interface (VLAN, loopback, tunnel, port-channel).
        admin_status: ``ifAdminStatus``.
        oper_status: ``ifOperStatus``.
        annotations: Explicit vakr annotations.
        circuit: Circuit metadata.
        hardware: Facts of the device's hardware (ADR-038).
    """

    device_name: str
    device_address: str | None = None
    site: tuple[str, ...] = ()
    device_tags: tuple[str, ...] = ()
    device_groups: tuple[str, ...] = ()
    if_index: int | None = None
    if_name: str | None = None
    if_descr: str | None = None
    if_alias: str | None = None
    if_type: int | None = None
    addresses: tuple[str, ...] = ()
    physical: bool | None = None
    admin_status: IfAdminStatus | None = None
    oper_status: IfOperStatus | None = None
    annotations: Annotations = field(default_factory=Annotations)
    circuit: Circuit = field(default_factory=Circuit)
    hardware: HardwareFacts = field(default_factory=HardwareFacts)

    @property
    def label(self) -> str:
        """Short operator-facing name such as ``edge-rtr1 GigabitEthernet0/0/0``.

        Args:
            None

        Returns:
            str: Device name and ``ifName``, or ``ifIndex`` when unnamed.

        Raises:
            None
        """
        name = self.if_name if self.if_name is not None else f"ifIndex {self.if_index}"
        return f"{self.device_name} {name}"


class MatchField(StrEnum):
    """Fact fields a rule's ``match`` table may name; values are the TOML keys."""

    DEVICE = "device"
    DEVICE_ADDRESS = "device_address"
    SITE = "site"
    DEVICE_TAGS = "device_tags"
    DEVICE_GROUPS = "device_groups"
    TAGS = "tags"
    INTERFACE_TAGS = "interface_tags"
    IFNAME = "ifname"
    IFDESCR = "ifdescr"
    IFALIAS = "ifalias"
    IFTYPE = "iftype"
    IFINDEX = "ifindex"
    ADDRESSES = "addresses"
    PHYSICAL = "physical"
    ADMIN_STATUS = "admin_status"
    OPER_STATUS = "oper_status"
    CARRIER = "carrier"
    CARRIER_CIRCUIT_ID = "carrier_circuit_id"
    VENDOR = "vendor"
    ENTERPRISE_NUMBER = "enterprise_number"
    PID = "pid"
    CATALOG_ENTRY_HID = "catalog_entry_hid"
    KIND = "kind"
    TYPE = "type"
    FUNCTION = "function"
    FORM = "form"
    OBSERVED_FORM = "observed_form"
    SYS_OBJECT_ID = "sys_object_id"
    OBSERVED_CATALOG_ENTRY_HID = "observed_catalog_entry_hid"


_HARDWARE = (
    MatchField.VENDOR, MatchField.ENTERPRISE_NUMBER, MatchField.PID, MatchField.CATALOG_ENTRY_HID,
    MatchField.KIND, MatchField.TYPE, MatchField.FUNCTION, MatchField.FORM,
    MatchField.OBSERVED_FORM, MatchField.SYS_OBJECT_ID, MatchField.OBSERVED_CATALOG_ENTRY_HID,
)  # fmt: skip
"""The fields of ``HardwareFacts``; each is named as its attribute (ADR-038)."""
DEVICE_FIELDS = frozenset({
    MatchField.DEVICE, MatchField.DEVICE_ADDRESS, MatchField.SITE, MatchField.DEVICE_TAGS,
    MatchField.DEVICE_GROUPS, *_HARDWARE,
})  # fmt: skip
"""Fields that are facts of the device alone: an object set's ``match`` takes only these."""


TYPED_FIELDS: Mapping[MatchField, tuple[str, ...]] = {
    MatchField.PHYSICAL: ("true", "false"),
    MatchField.ADMIN_STATUS: tuple(s.name.lower() for s in IfAdminStatus),
    MatchField.OPER_STATUS: tuple(s.name.lower() for s in IfOperStatus),
    MatchField.FORM: tuple(f.value for f in DeviceForm),
    MatchField.OBSERVED_FORM: tuple(f.value for f in DeviceForm),
}
"""Fields that take fixed values instead of patterns, with their allowed values."""

MULTI_VALUED = frozenset(
    {
        MatchField.DEVICE_TAGS,
        MatchField.DEVICE_GROUPS,
        MatchField.TAGS,
        MatchField.INTERFACE_TAGS,
        MatchField.ADDRESSES,
    }
)
"""Fields holding a list, where an empty list is known to be empty, not unknown."""


def _one(value: str | int | None) -> tuple[str, ...]:
    """Wrap a single fact as a tuple of strings; unknown becomes empty.

    Args:
        value: Fact value, or ``None`` when unknown.

    Returns:
        tuple[str, ...]: Zero or one string.

    Raises:
        None
    """
    return () if value is None else (str(value),)


def _state(value: IfAdminStatus | IfOperStatus | bool | None) -> tuple[str, ...]:
    """Render a typed fact as the lowercase name a rule compares against.

    Args:
        value: Status enum or physical flag, or ``None`` when unknown.

    Returns:
        tuple[str, ...]: ``("up",)``, ``("lower_layer_down",)``, ``("true",)``, or empty.

    Raises:
        None
    """
    if value is None:
        return ()
    if isinstance(value, bool):
        return ("true" if value else "false",)
    return (value.name.lower(),)


_ACCESSORS: Mapping[MatchField, Callable[[InterfaceFacts], tuple[str, ...]]] = {
    MatchField.DEVICE: lambda f: _one(f.device_name),
    MatchField.DEVICE_ADDRESS: lambda f: _one(f.device_address),
    MatchField.SITE: lambda f: f.site,
    MatchField.DEVICE_TAGS: lambda f: f.device_tags,
    MatchField.DEVICE_GROUPS: lambda f: f.device_groups,
    MatchField.IFNAME: lambda f: _one(f.if_name),
    MatchField.IFDESCR: lambda f: _one(f.if_descr),
    MatchField.IFALIAS: lambda f: _one(f.if_alias),
    MatchField.IFTYPE: lambda f: _one(f.if_type),
    MatchField.IFINDEX: lambda f: _one(f.if_index),
    MatchField.ADDRESSES: lambda f: f.addresses,
    MatchField.PHYSICAL: lambda f: _state(f.physical),
    MatchField.ADMIN_STATUS: lambda f: _state(f.admin_status),
    MatchField.OPER_STATUS: lambda f: _state(f.oper_status),
    MatchField.CARRIER: lambda f: _one(f.circuit.carrier),
    MatchField.CARRIER_CIRCUIT_ID: lambda f: _one(f.circuit.carrier_circuit_id),
    **{m: (lambda n: lambda f: _one(getattr(f.hardware, n)))(m.value) for m in _HARDWARE},
}


def field_values(
    facts: InterfaceFacts, match_field: MatchField, description_tags: tuple[str, ...] = ()
) -> tuple[str, ...]:
    """Return the values of one match field, in a stable order.

    Args:
        facts: The interface.
        match_field: Field to read.
        description_tags: Tags derived from the description (META-012);
            included in ``interface_tags`` and ``tags``.

    Returns:
        tuple[str, ...]: Values to test; empty when the fact is unknown.

    Raises:
        None
    """
    interface_tags = facts.annotations.tags + description_tags
    if match_field is MatchField.INTERFACE_TAGS:
        return interface_tags
    if match_field is MatchField.TAGS:
        return facts.device_tags + interface_tags
    return _ACCESSORS[match_field](facts)
