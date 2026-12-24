"""The dropped packets of an interface row, in words that keep the cases apart (E.57 #2, #3, #6).

A port that dropped nothing reads ``0/0``. A direction with no number says
why: the device has no such counter ("not supported"), an older release took
the sample ("not measured"), the counter went back, or no difference could
be made, for the reasons that errors have (RATE-004). The two directions
stand for themselves, because a device may have one counter of the two.

Dependencies:
    vakr.domain: The sample and its quality flags.
    vakr.logic.counters: The flag of each counter that an agent may lack.
    vakr.query.views: ``Reading``.

Safety:
    Pure. Drops are never added to errors, and a missing count is never 0.

Example:
    >>> NOT_SUPPORTED, NOT_MEASURED
    ('not supported', 'not measured')
"""

from vakr.domain.enums import BaselineState
from vakr.domain.observations import InterfaceObservation
from vakr.domain.quality import Quality
from vakr.logic.counters import UNSUPPORTED
from vakr.query.views import DASH, Reading, missing

NOT_SUPPORTED = "not supported"
NOT_MEASURED = "not measured"
"""A sample from before vakr read dropped packets."""
NO_PRIOR = "no previous sample"
WENT_BACK = "counter went backwards"


def _why(o: InterfaceObservation, counter: str, reason: str) -> str:
    """Say why a sample has no difference for one counter of drops.

    Args:
        o: The sample.
        counter: ``in_discards`` or ``out_discards``.
        reason: Why its other differences are missing, when they are.

    Returns:
        str: Operator words.

    Raises:
        None
    """
    if UNSUPPORTED[counter] in o.quality:
        return NOT_SUPPORTED
    if o.baseline_state is not BaselineState.VALID:
        return reason
    if getattr(o, counter) is None:
        return reason if Quality.MISSING_FIELDS in o.quality else NOT_MEASURED
    return WENT_BACK if Quality.DISCARDS_DECREASE in o.quality else NO_PRIOR


def drops_reading(o: InterfaceObservation, reason: str) -> Reading:
    """Return the packets dropped inbound and outbound since the previous sample.

    Args:
        o: The sample.
        reason: Why its other differences are missing, when they are.

    Returns:
        Reading: ``"in/out"`` counts, as errors have; the value is their sum when both are
        known, and the reason is about the first that is not.

    Raises:
        None
    """
    deltas = {"in_discards": o.in_discard_delta, "out_discards": o.out_discard_delta}
    lacking = [_why(o, counter, reason) for counter, delta in deltas.items() if delta is None]
    if len(lacking) == len(deltas):
        return missing(lacking[0])
    text = "/".join(DASH if d is None else str(d) for d in deltas.values())
    if lacking:
        return Reading(text, None, lacking[0])
    return Reading(text, sum(d for d in deltas.values() if d is not None))
