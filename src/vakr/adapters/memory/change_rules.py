"""What one stored result says of a device or a port, for the memory adapter (E.56).

Dependencies:
    vakr.domain: The observations.
    vakr.ports.telemetry.change_marks: Which flags make a result say nothing.

Safety:
    Pure.

Example:
    >>> SnmpState.RESPONDING in ANSWERED, SnmpState.TIMEOUT in ANSWERED
    (True, False)
"""

from vakr.domain.enums import IcmpState, SnmpState
from vakr.domain.observations import IcmpObservation, Observation, SnmpDeviceObservation
from vakr.domain.quality import Quality
from vakr.domain.status_observations import InterfaceStatusObservation
from vakr.domain.timestamps import to_epoch_us
from vakr.ports.telemetry.acceptance import StatusMark
from vakr.ports.telemetry.change_marks import SAYS_NOTHING

ANSWERED = frozenset({SnmpState.RESPONDING, SnmpState.PARTIAL})
"""SNMP results that carried data."""


def status_mark(o: InterfaceStatusObservation) -> StatusMark:
    """Reduce a status record to its mark.

    Args:
        o: The record.

    Returns:
        StatusMark: The mark.

    Raises:
        None
    """
    admin, oper = o.admin_status, o.oper_status
    return StatusMark(to_epoch_us(o.timestamp), None if admin is None else int(admin),
                      None if oper is None else int(oper), o.baseline,
                      Quality.MAINTENANCE in o.quality)  # fmt: skip


def answered(o: Observation) -> bool | None:
    """Tell whether a result shows that its device answers.

    Args:
        o: A ping or an SNMP result.

    Returns:
        bool | None: ``None`` when it says nothing of the device.

    Raises:
        None
    """
    if o.quality & SAYS_NOTHING:
        return None
    if isinstance(o, IcmpObservation):
        return None if o.state is IcmpState.UNKNOWN else o.state is not IcmpState.UNREACHABLE
    if isinstance(o, SnmpDeviceObservation):
        said = o.state in ANSWERED or o.state is SnmpState.ERROR
        return said if said or o.state is SnmpState.TIMEOUT else None
    return None
