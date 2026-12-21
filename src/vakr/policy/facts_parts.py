"""The parts of the policy facts: annotations, circuit and hardware (POLICY-003, ADR-038).

``vakr.policy.facts.InterfaceFacts`` holds one of each. ``HardwareFacts`` are
facts of the device: what hirdir declares of it (vendor, PID, catalog entry,
kind, type, function, form) and what the device reports (``sysObjectID``, its
enterprise number, the observed form, and the model that vakr recognizes from
it). Object sets match on them (ADR-038 decision 4), and so may any policy
rule. ``None`` means not known; it matches no pattern (blueprint 4.3).

Dependencies:
    vakr.domain.enums: Interest class and device form.

Safety:
    Facts carry no credentials.

Example:
    >>> HardwareFacts(vendor="Cisco").pid is None
    True
"""

from dataclasses import dataclass

from vakr.domain.enums import DeviceForm, InterestClass


@dataclass(frozen=True, slots=True)
class Annotations:
    """Explicit vakr annotations on an interface (META-007, META-011, META-013).

    These outrank description keywords and policy rules (META-012). ``None``
    means the operator has not set the value.

    Attributes:
        interest: Explicit interest class; ``high_priority`` is an alias.
        sticky: Pin the interface to the top of device pages (LIFE-007).
        wan_circuit: Mark the interface as a WAN circuit.
        tags: Tags added in vakr, stored apart from description tags.
    """

    interest: InterestClass | None = None
    sticky: bool | None = None
    wan_circuit: bool | None = None
    tags: tuple[str, ...] = ()

    @property
    def classifies(self) -> bool:
        """Whether the operator has classified the interface in vakr (META-013).

        Args:
            None

        Returns:
            bool: ``True`` when interest, sticky, WAN circuit, or any tag is set.

        Raises:
            None
        """
        flags = (self.interest, self.sticky, self.wan_circuit)
        return any(value is not None for value in flags) or bool(self.tags)


@dataclass(frozen=True, slots=True)
class Circuit:
    """Carrier circuit metadata on an interface (META-007).

    Attributes:
        carrier: Carrier or ISP name.
        carrier_circuit_id: Carrier circuit identifier.
        enterprise_circuit_id: The enterprise's own circuit identifier.
        circuit_type: What kind of circuit it is.
        port_bps: The circuit's port speed in bits per second.
        down_bps: Download rate in bits per second.
        up_bps: Upload rate in bits per second.
        circuit_hid: The circuit's key in hirdir (META-016), as text; it marks a
            circuit too, so no keyword ignores the interface (E.52).
    """

    carrier: str | None = None
    carrier_circuit_id: str | None = None
    enterprise_circuit_id: str | None = None
    circuit_type: str | None = None
    port_bps: int | None = None
    down_bps: int | None = None
    up_bps: int | None = None
    circuit_hid: str | None = None


@dataclass(frozen=True, slots=True)
class HardwareFacts:
    """What is known of a device's hardware, for matching (ADR-038 decision 4).

    Attributes:
        vendor: The maker's name, as hirdir declares it.
        enterprise_number: The arc after ``1.3.6.1.4.1.`` in ``sysObjectID``.
        pid: The product ID, as hirdir declares it; never the one the device reports (E.46 #14).
        catalog_entry_hid: The model's catalog entry in hirdir, as text.
        kind: The model's kind in hirdir's catalog.
        type: The model's type in hirdir's catalog, such as ``switch``.
        function: What the device does, in hirdir's list, such as ``access``.
        form: The form hirdir declares.
        observed_form: The form the device reports.
        sys_object_id: ``sysObjectID.0``, dotted decimal.
        observed_catalog_entry_hid: The catalog entry of the model that vakr recognizes
            from what the device reports, as text; never hirdir's (E.46 #14, E.49 #3).
    """

    vendor: str | None = None
    enterprise_number: int | None = None
    pid: str | None = None
    catalog_entry_hid: str | None = None
    kind: str | None = None
    type: str | None = None
    function: str | None = None
    form: DeviceForm | None = None
    observed_form: DeviceForm | None = None
    sys_object_id: str | None = None
    observed_catalog_entry_hid: str | None = None
