"""Interface-table rows and their order for the device screen (TUI-005, TUI-006, RATE-008..010).

Order (E.42 decision 4), by rank: High priority; Primary that is sticky or
a WAN circuit, by a mark or by its description; other Primary; Other.
Inside a rank, sticky interfaces come first, then WAN circuits; then the
operator's ``display_rank``; then the name in natural order (``Gi1/0/2``
before ``Gi1/0/10``); then the interface UUID, so the order is total.
``ifIndex`` never decides anything (invariant 6).

Utilization is shown only against a known capacity, one for each direction,
and the row names each (RATE-008); without one it is "—" with the reason,
never a guess (RATE-010, ``vakr.query.interface_capacity``). A rate that
could not be derived says why: an agent restart, a counter discontinuity,
a first sample (RATE-004, 18.3). An interface of a Ping device says
"Ping: SNMP not polled" in its state: its samples stop by intent (E.44).

Dependencies:
    vakr.query.interface_capacity, vakr.logic.natural: Denominator and name order.
    vakr.query.labels, text, views: Words, formats, and models.

Safety:
    Pure.

Example:
    >>> _rate(950.0, "bps", "").text, _rate(None, "bps", "first sample").reason
    ('950 b/s', 'first sample')
"""

from dataclasses import replace
from typing import NamedTuple

from vakr.domain.enums import AdminState, Freshness, IfAdminStatus, IfOperStatus, InterestClass
from vakr.domain.interest import interest_rank
from vakr.domain.interfaces import Interface
from vakr.domain.inventory import Device
from vakr.domain.quality import Quality
from vakr.domain.state import CurrentInterfaceState
from vakr.logic.capacity import Capacity
from vakr.logic.natural import natural_key
from vakr.ports.telemetry.acceptance import StatusMark
from vakr.query.detail_views import InterfaceRow
from vakr.query.interface_capacity import (
    capacity_of,
    capacity_reading,
    no_capacity_reason,
    utilization,
)
from vakr.query.interface_status import int_status
from vakr.query.labels import if_state_text, mark_stale, rate_gap_reason
from vakr.query.text import age_text, bits_per_second, packets_per_second
from vakr.query.views import DASH, Reading, missing

type OrderKey = tuple[int, bool, bool, tuple[int, int], tuple[tuple[str | int, ...], str], str]
PING_STATE = "Ping: SNMP not polled"
"""An interface's state while its device is in the Ping state (E.44 #5)."""


def pinged(device: Device | None) -> bool:
    """Tell whether a device is in the Ping state, so its interfaces get no samples (E.44).

    Args:
        device: The device, if known.

    Returns:
        bool: True for a Ping device.

    Raises:
        None
    """
    return device is not None and device.admin_state is AdminState.PING


def display_name(interface: Interface) -> str:
    """Return the name an operator knows the interface by.

    Args:
        interface: The interface.

    Returns:
        str: ``ifName``, else ``ifDescr``, else ``"(no name)"``.

    Raises:
        None
    """
    return interface.if_name or interface.if_descr or "(no name)"


def order_key(interface: Interface) -> OrderKey:
    """Return the TUI-006 sort key: rank of the tier, sticky, WAN, display rank, name, UUID.

    Args:
        interface: The interface.

    Returns:
        OrderKey: Smaller sorts first.

    Raises:
        None
    """
    a, said = interface.annotation, interface.from_description
    sticky, wan = a.sticky or said.sticky, a.is_wan_circuit or said.is_wan_circuit
    rank = (0, a.display_rank) if a.display_rank is not None else (1, 0)
    return (
        interest_rank(interface.interest, pinned=sticky or wan),
        not sticky,
        not wan,
        rank,
        natural_key(display_name(interface)),
        str(interface.id),
    )


def markers_of(interface: Interface) -> tuple[str, ...]:
    """Return the labels of an interface in a list: its marks and its tier (E.42 #4).

    Args:
        interface: The interface.

    Returns:
        tuple[str, ...]: ``sticky`` and ``WAN`` as marked, then ``high`` or ``primary``;
        Other has no label.

    Raises:
        None
    """
    a, tier = interface.annotation, interface.interest
    flags = (("sticky", a.sticky), ("WAN", a.is_wan_circuit),
             (tier.value, tier is not InterestClass.SECONDARY))  # fmt: skip
    return tuple(name for name, on in flags if on)


def _rate(value: float | None, unit: str, reason: str) -> Reading:
    """Return a bit or packet rate reading.

    Args:
        value: The rate, if derivable.
        unit: ``"bps"`` or ``"pps"``.
        reason: Why it is missing, when it is.

    Returns:
        Reading: The formatted rate, or "—" with the reason.

    Raises:
        None
    """
    if value is None:
        return missing(reason)
    return Reading(bits_per_second(value) if unit == "bps" else packets_per_second(value), value)


def _errors(state: CurrentInterfaceState, reason: str) -> Reading:
    """Return input/output errors since the previous sample.

    Args:
        state: The sample.
        reason: Why a delta is missing, when it is.

    Returns:
        Reading: ``"in/out"`` counts; the value is their sum when both are known.

    Raises:
        None
    """
    o = state.observation
    deltas = (o.in_error_delta, o.out_error_delta)
    if all(d is None for d in deltas):
        return missing(reason)
    text = "/".join(DASH if d is None else str(d) for d in deltas)
    total = None if None in deltas else sum(d for d in deltas if d is not None)
    return Reading(text, total, None if total is not None else reason)


class _Measured(NamedTuple):
    """The sampled columns of one row, in ``InterfaceRow`` field order."""

    state: Reading
    in_rate: Reading
    out_rate: Reading
    in_util: Reading
    out_util: Reading
    in_pps: Reading
    out_pps: Reading
    errors: Reading
    age: Reading


def _measured(
    state: CurrentInterfaceState, caps: tuple[Capacity | None, Capacity | None], no_cap: str
) -> _Measured:
    """Return the sampled columns of a row with a current sample.

    Args:
        state: The sample.
        caps: What inbound and outbound are measured against, if known.
        no_cap: Why there is no capacity, when there is none.

    Returns:
        _Measured: Readings, each marked stale when the sample is stale.

    Raises:
        None
    """
    o = state.observation
    why = rate_gap_reason(o.quality)
    over = Quality.RATE_EXCEEDS_CAPACITY in o.quality
    in_util, out_util = (
        _over(utilization(bps, cap, why, no_cap), over)
        for bps, cap in zip((o.in_bps, o.out_bps), caps, strict=True)
    )
    if_state = if_state_text(o.admin_status, o.oper_status)
    age = state.age.total_seconds()
    readings = _Measured(
        state=Reading(if_state, if_state),
        in_rate=_rate(o.in_bps, "bps", why),
        out_rate=_rate(o.out_bps, "bps", why),
        in_util=in_util,
        out_util=out_util,
        in_pps=_rate(o.in_pps, "pps", why),
        out_pps=_rate(o.out_pps, "pps", why),
        errors=_errors(state, why),
        age=Reading(age_text(age), age),
    )
    stale = state.freshness is Freshness.STALE
    return _Measured(*(mark_stale(r, stale) for r in readings))


def _over(reading: Reading, over: bool) -> Reading:
    """Mark a rate above what the port can carry (RATE-009); it is kept, not clipped.

    Args:
        reading: The utilization.
        over: Whether the sample carries ``RATE_EXCEEDS_CAPACITY``.

    Returns:
        Reading: ``"... (over port speed)"`` when flagged and present.

    Raises:
        None
    """
    if not over or reading.value is None:
        return reading
    return replace(reading, text=f"{reading.text} (over port speed)")


def interface_row(
    interface: Interface, state: CurrentInterfaceState | None, position: str,
    status: StatusMark | None = None, *, ping: bool = False,
) -> InterfaceRow:  # fmt: skip
    """Assemble one interface-table row.

    Args:
        interface: Inventory record.
        state: Its current sample from the shown position, if any.
        position: That position's label, for the "no sample" reason.
        status: Its newest Stage 1 status record, when that is newer than the sample
            and not up/up (``interface_status.down_statuses``).
        ping: Its device is in the Ping state; the state says so, and older values stay stale.

    Returns:
        InterfaceRow: The row.

    Raises:
        None
    """
    cap, no_cap = capacity_of(interface), no_capacity_reason(interface)
    caps = (cap.inbound, cap.outbound) if cap else (None, None)
    if state is None:
        m = _Measured(*([missing(f"no sample from {position}")] * len(_Measured._fields)))
    else:
        m = _measured(state, caps, no_cap)
    if status is not None:
        # Stage 1 read it not up/up after its last sample (E.6, E.35): that is the state now.
        text = if_state_text(int_status(IfAdminStatus, status.admin_status),
                             int_status(IfOperStatus, status.oper_status))  # fmt: skip
        m = m._replace(state=Reading(f"not up/up ({text})", text, "from a Stage 1 status record"))
    if ping:
        m = m._replace(state=missing(PING_STATE))
    return InterfaceRow(
        interface_id=interface.id,
        name=display_name(interface),
        alias=interface.if_alias,
        markers=markers_of(interface),
        lifecycle=interface.lifecycle,
        in_capacity=capacity_reading(caps[0], no_cap),
        out_capacity=capacity_reading(caps[1], no_cap),
        state=m.state,
        in_rate=m.in_rate,
        out_rate=m.out_rate,
        in_util=m.in_util,
        out_util=m.out_util,
        in_pps=m.in_pps,
        out_pps=m.out_pps,
        errors=m.errors,
        age=m.age,
    )
