"""Interface-table rows for the device screen and the lists (TUI-005, RATE-008..010).

The rows' order is ``vakr.query.interface_order``'s, the one order of every
list (E.42 #4, E.49 #9).

Utilization is shown only against a known capacity, one for each direction,
and the row names each (RATE-008); without one it is "—" with the reason,
never a guess (RATE-010, ``vakr.query.interface_capacity``). A rate that
could not be derived says why: an agent restart, a counter discontinuity,
a first sample (RATE-004, 18.3). An interface of a Ping device says
"Ping: SNMP not polled" in its state: its samples stop by intent (E.44).

Dependencies:
    vakr.query.interface_capacity, interface_order: Denominator and the name shown.
    vakr.query.interface_drops: Dropped packets (E.57).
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
from vakr.domain.interfaces import Interface
from vakr.domain.inventory import Device
from vakr.domain.quality import Quality
from vakr.domain.state import DEFAULT_FRESHNESS, CurrentInterfaceState, FreshnessRule
from vakr.logic.capacity import Capacity
from vakr.ports.telemetry.acceptance import StatusMark
from vakr.query.detail_views import InterfaceRow, LinkView
from vakr.query.interface_capacity import (
    capacity_of,
    capacity_reading,
    no_capacity_reason,
    utilization,
)
from vakr.query.interface_drops import drops_reading
from vakr.query.interface_links import NOT_READ
from vakr.query.interface_order import display_name
from vakr.query.interface_status import int_status
from vakr.query.labels import if_state_text, mark_stale, rate_gap_reason
from vakr.query.text import age_text, bits_per_second, packets_per_second
from vakr.query.views import DASH, Reading, missing

PING_STATE = "Ping: SNMP not polled"
"""An interface's state while its device is in the Ping state (E.44 #5), and where no collector
reads the device by SNMP (E.86 #5)."""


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
    flags = (("sticky", a.sticky), ("WAN", interface.on_wan_page),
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
    discards: Reading
    age: Reading


def _measured(
    state: CurrentInterfaceState, caps: tuple[Capacity | None, Capacity | None], no_cap: str,
    freshness: FreshnessRule,
) -> _Measured:  # fmt: skip
    """Return the sampled columns of a row with a current sample.

    Args:
        state: The sample.
        caps: What inbound and outbound are measured against, if known.
        no_cap: Why there is no capacity, when there is none.
        freshness: The freshness rule (E.3).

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
        discards=drops_reading(o, why),
        age=Reading(age_text(age), age),
    )
    stale = freshness.judge(state.age, state.effective_interval_s) is Freshness.STALE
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
    freshness: FreshnessRule = DEFAULT_FRESHNESS, link: LinkView = NOT_READ,
    why: str | None = None,
) -> InterfaceRow:  # fmt: skip
    """Assemble one interface-table row.

    Args:
        interface: Inventory record.
        state: Its current sample from the shown position, if any.
        position: That position's label, for the "no sample" reason.
        status: Its newest Stage 1 status record, when that is newer than the sample
            and not up/up (``interface_status.shown_down``).
        ping: Its device is in the Ping state; the state says so, and older values stay stale.
        freshness: The freshness rule (E.3, TIME-006); E.3's defaults when omitted.
        link: Its state in one word (``interface_links``, E.56).
        why: Why it has no sample, where the position is not the reason.

    Returns:
        InterfaceRow: The row.

    Raises:
        None
    """
    cap, no_cap = capacity_of(interface), no_capacity_reason(interface)
    caps = (cap.inbound, cap.outbound) if cap else (None, None)
    if state is None:
        lacking = missing(why or f"no sample from {position}")
        m = _Measured(*([lacking] * len(_Measured._fields)))
    else:
        m = _measured(state, caps, no_cap, freshness)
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
        link=link,
        in_rate=m.in_rate,
        out_rate=m.out_rate,
        in_util=m.in_util,
        out_util=m.out_util,
        in_pps=m.in_pps,
        out_pps=m.out_pps,
        errors=m.errors,
        discards=m.discards,
        age=m.age,
    )
