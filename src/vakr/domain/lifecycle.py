"""Interface lifecycle transitions as stored records (LIFE-006, Appendix E.51).

``vakr.logic.lifecycle`` decides each transition; this module holds what a
transition is, so the metadata port can store it: the prior and new state,
the reason, the effective time, the source, and the administrator for an
admin action. A device's most recent change in the device list (7.7,
TUI-002) is its interfaces' newest transition.

Each interface keeps at most ``MAX_TRANSITIONS``; the oldest go first. A
peer does not copy them (E.13, E.51): they are history, written where
lifecycle is written, on the primary.

Dependencies:
    dataclasses, datetime, enum: Immutable records.
    vakr.domain.enums: ``InterfaceLifecycle``.
    vakr.domain.errors: ``ValidationError``.

Safety:
    Pure data. An actor is a login name, bounded; never a secret.

Example:
    >>> from datetime import UTC, datetime
    >>> t = LifecycleTransition(InterfaceLifecycle.ACTIVE, InterfaceLifecycle.INACTIVE,
    ...     LifecycleReason.OPER_NOT_UP, datetime(2026, 1, 1, tzinfo=UTC), LifecycleSource.STAGE1)
    >>> t.new.value, t.actor
    ('inactive', None)
"""

from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum

from vakr.domain.enums import InterfaceLifecycle
from vakr.domain.errors import ValidationError

MAX_TRANSITIONS = 100
"""Transitions kept per interface; the oldest go first (E.51)."""
MAX_ACTOR = 255
"""Longest actor name a transition keeps (E.26's name length)."""


class LifecycleReason(StrEnum):
    """Why an interface is in its current lifecycle state."""

    UP_UP = "up_up"
    RECONCILED = "reconciled"  # rediscovery matched an existing identity
    ADMIN_DOWN = "admin_down"
    OPER_NOT_UP = "oper_not_up"  # down, lowerLayerDown, notPresent, dormant, testing
    NOT_DISCOVERED = "not_discovered"
    STALE_AFTER = "stale_after"  # transition reason only; the record keeps the cause
    RETIRED_BY_ADMIN = "retired_by_admin"
    RESTORED_BY_ADMIN = "restored_by_admin"


class LifecycleSource(StrEnum):
    """What produced a transition (LIFE-006)."""

    STAGE1 = "stage1"
    DISCOVERY = "discovery"
    TIMER = "timer"
    ADMIN = "admin"


@dataclass(frozen=True, slots=True)
class LifecycleTransition:
    """One recorded lifecycle change (LIFE-006).

    Attributes:
        prior: State before.
        new: State after.
        reason: Why it changed.
        effective_at: When the change took effect.
        source: What produced it.
        actor: Administrator for admin actions; None otherwise.
    """

    prior: InterfaceLifecycle
    new: InterfaceLifecycle
    reason: LifecycleReason
    effective_at: datetime
    source: LifecycleSource
    actor: str | None = None

    def __post_init__(self) -> None:
        """Bound the actor, the one field a person's input reaches.

        Args:
            None

        Returns:
            None

        Raises:
            ValidationError: If the actor is empty or longer than ``MAX_ACTOR``.
        """
        if self.actor is not None and not 0 < len(self.actor) <= MAX_ACTOR:
            raise ValidationError(f"actor must be 1 to {MAX_ACTOR} characters", field="actor")
