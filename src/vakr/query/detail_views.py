"""View models of the device screen: the interface table and the device detail (TUI-004..006).

Split from ``vakr.query.views`` to keep each file short; the same rules
apply: every value is a ``Reading``, and a missing value is "—" with a
reason, never zero (invariant 1).

Dependencies:
    vakr.query.views: ``Reading``, ``DeviceRow``, and ``HealthView``.
    vakr.domain: IDs and lifecycle vocabulary.

Safety:
    Views never carry credential references or secrets (TUI-010).

Example:
    >>> InterfaceRow.__name__, DeviceDetailView.__name__
    ('InterfaceRow', 'DeviceDetailView')
"""

from dataclasses import dataclass
from datetime import datetime

from vakr.domain.enums import InterfaceLifecycle
from vakr.domain.ids import InterfaceId
from vakr.logic.link_state import LinkLevel, LinkWord
from vakr.query.views import DeviceRow, HealthView, Reading


@dataclass(frozen=True, slots=True)
class LinkView:
    """The state of a port in one word, with how much it matters (E.56).

    Attributes:
        word: ``Up``, ``Down``, ``Admin down``, or ``Unknown``.
        level: ``good``, ``error``, ``warning``, ``attention``, ``neutral``, or
            ``none``: no colour, for a port that is down and that nobody watches.
        since: When the port stopped being up (UTC); ``None`` while it is up, and
            when it is not known.
        last_traffic_at: When the newest stored sample with traffic was taken (UTC);
            ``None`` when it is not known. For a port that is up: its newest sample,
            when that one shows traffic.
        reason: Why the state is unknown, or what is not known about it, in
            operator words.
    """

    word: LinkWord
    level: LinkLevel
    since: datetime | None
    last_traffic_at: datetime | None
    reason: str | None


@dataclass(frozen=True, slots=True)
class InterfaceRow:
    """One line of a device's interface table (TUI-005, 12.5).

    Attributes:
        interface_id: Persistent interface UUID (never ``ifIndex``).
        name: ``ifName``, or ``ifDescr`` when the agent reports no name.
        alias: ``ifAlias``, the description configured on the device.
        markers: ``sticky``, ``WAN``, and ``high`` or ``primary`` as they apply.
        lifecycle: Inventory lifecycle state.
        state: ``admin/oper`` text, such as ``up/down``.
        link: The same state in one word, with its level and since when (E.56).
        in_rate: Inbound bits per second.
        out_rate: Outbound bits per second.
        in_util: Inbound rate as a percentage of ``in_capacity``.
        out_util: Outbound rate as a percentage of ``out_capacity``.
        in_pps: Inbound packets per second.
        out_pps: Outbound packets per second.
        errors: Input and output error count since the previous sample.
        discards: Packets dropped inbound and outbound since the previous sample (E.57).
        in_capacity: What inbound traffic is measured against, with its source (RATE-008).
        out_capacity: What outbound traffic is measured against, with its source.
        age: Age of the sample.
    """

    interface_id: InterfaceId
    name: str
    alias: str
    markers: tuple[str, ...]
    lifecycle: InterfaceLifecycle
    state: Reading
    link: LinkView
    in_rate: Reading
    out_rate: Reading
    in_util: Reading
    out_util: Reading
    in_pps: Reading
    out_pps: Reading
    errors: Reading
    discards: Reading
    in_capacity: Reading
    out_capacity: Reading
    age: Reading

    @property
    def capacity(self) -> Reading:
        """Word both capacities as one value, for a text table (RATE-008).

        Args:
            None

        Returns:
            Reading: The one capacity, or ``"in 100 Mb/s, out 20.0 Mb/s (circuit rate)"``.

        Raises:
            None
        """
        if self.in_capacity == self.out_capacity:
            return self.in_capacity
        # Only a circuit's rates can differ, so both name one source: say it once.
        source = " (" + self.out_capacity.text.partition(" (")[2]
        text = f"in {self.in_capacity.text.removesuffix(source)}, out {self.out_capacity.text}"
        return Reading(text, text)


@dataclass(frozen=True, slots=True)
class DeviceDetailView:
    """Everything the device screen and ``vakr status DEVICE`` show (TUI-004..006, 12.4).

    Attributes:
        row: The device's list row (status, reachability, SNMP, uptime, ...).
        facts: Labelled summary values in display order.
        warnings: Quality conditions on the newest evidence, in operator words.
        interfaces: Interfaces in TUI-006 order (High priority first, E.42).
        interfaces_total: Interfaces of the device in inventory.
        interfaces_truncated: True when more interfaces exist than one view reads.
        generated_at: When the view was computed (UTC).
        health: Storage and collector health.
        notes: Standing explanations, such as what ``sysUpTime`` measures.
    """

    row: DeviceRow
    facts: tuple[tuple[str, Reading], ...]
    warnings: tuple[str, ...]
    interfaces: tuple[InterfaceRow, ...]
    interfaces_total: int
    interfaces_truncated: bool
    generated_at: datetime
    health: HealthView
    notes: tuple[str, ...] = ()
