"""The dropped packets of an interface row, in words that keep three cases apart (E.57 #3, #6).

A port that dropped nothing reads ``0/0``. Three others have no number, and
each says why: the device has no counter of drops ("not supported"), an
older release took the sample ("not measured"), or no difference could be
made, for the reasons that errors have (RATE-004).

Dependencies:
    vakr.domain: The sample and its quality flags.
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
from vakr.query.views import DASH, Reading, missing

NOT_SUPPORTED = "not supported"
NOT_MEASURED = "not measured"
"""A sample from before vakr read dropped packets."""
NO_PRIOR = "no previous sample"


def _why(o: InterfaceObservation, reason: str) -> str:
    """Say why a sample has no count of drops.

    Args:
        o: The sample.
        reason: Why its other differences are missing, when they are.

    Returns:
        str: Operator words.

    Raises:
        None
    """
    if Quality.DISCARDS_UNSUPPORTED in o.quality:
        return NOT_SUPPORTED
    if o.baseline_state is not BaselineState.VALID or Quality.MISSING_FIELDS in o.quality:
        return reason
    return NOT_MEASURED if o.in_discards is None and o.out_discards is None else NO_PRIOR


def drops_reading(o: InterfaceObservation, reason: str) -> Reading:
    """Return the packets dropped inbound and outbound since the previous sample.

    Args:
        o: The sample.
        reason: Why its other differences are missing, when they are.

    Returns:
        Reading: ``"in/out"`` counts, as errors have; the value is their sum when both are known.

    Raises:
        None
    """
    deltas = (o.in_discard_delta, o.out_discard_delta)
    if all(d is None for d in deltas):
        return missing(_why(o, reason))
    text = "/".join(DASH if d is None else str(d) for d in deltas)
    total = None if None in deltas else sum(d for d in deltas if d is not None)
    return Reading(text, total, None if total is not None else reason)
