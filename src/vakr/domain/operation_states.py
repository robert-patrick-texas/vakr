"""What an admin operation does and where it is: the words of ``Operation`` (API-011).

``vakr.domain.operations`` has the record, and says which state follows which.

Dependencies:
    enum: The vocabularies.

Safety:
    Constants only. The values are stored, so a renamed one needs a migration.

Example:
    >>> OperationState.QUEUED in ACTIVE_STATES, OperationState.EXPIRED in FINISHED_STATES
    (True, True)
"""

from enum import StrEnum


class OperationKind(StrEnum):
    """What an operation does."""

    REDISCOVERY = "rediscovery"
    CHECK = "check"
    """One ping and one SNMP read from one collector or from every one (MPOS-011)."""


class OperationState(StrEnum):
    """Where an operation is."""

    QUEUED = "queued"
    RUNNING = "running"
    SUCCEEDED = "succeeded"
    FAILED = "failed"
    EXPIRED = "expired"
    CANCELLED = "cancelled"


ACTIVE_STATES = frozenset({OperationState.QUEUED, OperationState.RUNNING})
"""States of an operation that has not finished."""
FINISHED_STATES = frozenset(OperationState) - ACTIVE_STATES

_GIVEN_UP = frozenset({OperationState.EXPIRED, OperationState.CANCELLED})
ERROR_STATES = _GIVEN_UP | {OperationState.FAILED}
"""States that carry a reason."""
NEVER_STARTED = _GIVEN_UP | {OperationState.QUEUED}
"""States of an operation that no collector claimed."""
