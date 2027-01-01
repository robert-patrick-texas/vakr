"""Admin operations: work an administrator asks for and then watches (API-011, DISC-010).

A manual rediscovery or a check never runs inside the web request or the CLI
command that asks for it. The request stores an ``Operation`` in ``queued``
state and answers at once with its ID; a collector claims it, runs it, and
records the outcome. The record is the progress and the result the requester
follows (API-T06). States move one way only:

- ``queued`` → ``running`` (a collector claimed it) → ``succeeded`` or ``failed``;
- ``queued`` → ``expired`` (no collector picked it up in time);
- ``queued`` → ``cancelled`` (an operator or an admin took it back, E.49).

A rediscovery ends with an ``OperationResult``, a check with a ``CheckAnswer``
of each collector that was asked (MPOS-011).

Dependencies:
    vakr.domain.checks, timestamps: Shared invariant checks.
    vakr.domain.operation_states: Kinds and states, re-exported here.
    vakr.domain.check_answers: What a check found.
    vakr.domain.operation_results: ``OperationResult`` and ``clip``, re-exported here.

Safety:
    ``error`` holds operator words built by vakr from fixed phrases and the
    SNMP adapter's own messages, which never carry a community or other
    secret; it is capped at ``MAX_ERROR_LENGTH``.

Example:
    >>> from datetime import UTC, datetime
    >>> from vakr.domain.ids import DeviceId, OperationId, new_id
    >>> t = datetime(2026, 10, 21, 12, 0, tzinfo=UTC)
    >>> op = Operation(new_id(OperationId), OperationKind.REDISCOVERY, new_id(DeviceId),
    ...                OperationState.QUEUED, "alice", t)
    >>> op.active, op.expired(t, "nobody came").state.value
    (True, 'expired')
"""

from dataclasses import dataclass, replace
from datetime import datetime

from vakr.domain.check_answers import CheckAnswer
from vakr.domain.checks import (
    require_enum,
    require_int,
    require_name,
    require_one_each,
    require_order,
    require_uuid,
)
from vakr.domain.errors import ValidationError
from vakr.domain.ids import CollectorId, DeviceId, OperationId
from vakr.domain.operation_results import MAX_ERROR_LENGTH, OperationResult, clip
from vakr.domain.operation_states import (
    ACTIVE_STATES,
    ERROR_STATES,
    FINISHED_STATES,
    NEVER_STARTED,
    OperationKind,
    OperationState,
)
from vakr.domain.timestamps import require_optional_utc, require_utc

MAX_ACTOR_LENGTH = 128
"""Longest stored requester name, such as ``cli:alice (sudo)`` or ``local:root``."""


@dataclass(frozen=True, slots=True)
class Operation:
    """One admin operation and its progress (API-011).

    No step is earlier than the one before it. The clock of a host can be set back between two
    steps, and the operation must still be able to go on.

    Attributes:
        id: The operation's UUID, which the requester follows.
        kind: What it does.
        device_id: The device it concerns.
        state: Where it is.
        requested_by: Who asked: a username, ``local:<account>``, or ``cli:<login>``.
        requested_at: When it was asked for (UTC).
        started_at: When a collector claimed it.
        finished_at: When it ended.
        collector_id: The collector that ran it.
        result: What a succeeded rediscovery found.
        error: Why a failed or expired operation did not succeed; who cancelled a cancelled one.
        version: Optimistic-concurrency version; every change adds one.
        target_id: The collector that shall do the work; ``None`` for every one (a check), or
            for the one that claims it (a rediscovery).
        answer: What each collector found in a succeeded check; with a target, that one alone.
    """

    id: OperationId
    kind: OperationKind
    device_id: DeviceId
    state: OperationState
    requested_by: str
    requested_at: datetime
    started_at: datetime | None = None
    finished_at: datetime | None = None
    collector_id: CollectorId | None = None
    result: OperationResult | None = None
    error: str | None = None
    version: int = 1
    target_id: CollectorId | None = None
    answer: tuple[CheckAnswer, ...] = ()

    def __post_init__(self) -> None:
        """Validate fields and that they fit the state.

        Args:
            None

        Returns:
            None

        Raises:
            ValidationError: If a field breaks its rule or does not fit the state.
        """
        require_uuid(self.id, "id")
        require_uuid(self.device_id, "device_id")
        require_uuid(self.collector_id, "collector_id", optional=True)
        require_uuid(self.target_id, "target_id", optional=True)
        require_one_each(self.answer, CheckAnswer, "collector_id", "answer")
        require_enum(self.kind, OperationKind, "kind")
        require_enum(self.state, OperationState, "state")
        require_name(self.requested_by, "requested_by")
        if len(self.requested_by) > MAX_ACTOR_LENGTH:
            raise ValidationError(f"requested_by is limited to {MAX_ACTOR_LENGTH} characters",
                                  field="requested_by")  # fmt: skip
        require_utc(self.requested_at, "requested_at")
        require_optional_utc(self.started_at, "started_at")
        require_optional_utc(self.finished_at, "finished_at")
        require_order(self.requested_at, self.started_at, "started_at")
        require_order(self.started_at or self.requested_at, self.finished_at, "finished_at")
        require_int(self.version, "version", minimum=1)
        if self.error is not None and not 0 < len(self.error) <= MAX_ERROR_LENGTH:
            raise ValidationError(f"error must be 1 to {MAX_ERROR_LENGTH} characters",
                                  field="error")  # fmt: skip
        self._require_state_fit()

    def _require_state_fit(self) -> None:
        """Require exactly the fields the state implies.

        Args:
            None

        Returns:
            None

        Raises:
            ValidationError: If a field is missing or present against the state.
        """
        started = self.state not in NEVER_STARTED
        done, check = self.state is OperationState.SUCCEEDED, self.kind is OperationKind.CHECK
        found_by = {a.collector_id for a in self.answer}
        checks = (
            ("started_at", (self.started_at is not None) == started),
            ("collector_id", (self.collector_id is not None) == started),
            ("finished_at", (self.finished_at is not None) == (self.state in FINISHED_STATES)),
            ("result", (self.result is not None) == (done and not check)),
            ("answer", bool(self.answer) == (done and check)),
            ("answer", self.target_id is None or found_by <= {self.target_id}),
            ("error", (self.error is not None) == (self.state in ERROR_STATES)),
        )
        for name, fits in checks:
            if not fits:
                raise ValidationError(f"{name} does not fit state {self.state.value}", field=name)

    @property
    def active(self) -> bool:
        """Whether the operation has not finished.

        Args:
            None

        Returns:
            bool: True while ``queued`` or ``running``.

        Raises:
            None
        """
        return self.state in ACTIVE_STATES

    def claimed(self, collector_id: CollectorId, at: datetime) -> Operation:
        """Return the operation as a collector that claimed it at ``at`` has it.

        Args:
            collector_id: The claiming collector.
            at: When (UTC).

        Returns:
            Operation: ``running``, one version later.

        Raises:
            ValidationError: If it is not ``queued``.
        """
        self._require(OperationState.QUEUED)
        return replace(self, state=OperationState.RUNNING, started_at=max(at, self.requested_at),
                       collector_id=collector_id, version=self.version + 1)  # fmt: skip

    def succeeded(
        self, at: datetime, found: OperationResult | tuple[CheckAnswer, ...]
    ) -> Operation:
        """Return the operation finished with what it found.

        Args:
            at: When it ended (UTC).
            found: The result of a rediscovery, or the answers of a check.

        Returns:
            Operation: ``succeeded``, one version later.

        Raises:
            ValidationError: If it is not ``running``, or ``found`` does not fit its kind.
        """
        self._require(OperationState.RUNNING)
        result, answer = (found, ()) if isinstance(found, OperationResult) else (None, found)
        return replace(self, state=OperationState.SUCCEEDED, result=result, answer=answer,
                       finished_at=max(at, self.started_at or at),
                       version=self.version + 1)  # fmt: skip

    def failed(self, at: datetime, error: str) -> Operation:
        """Return the operation finished without a result.

        Args:
            at: When it ended (UTC).
            error: Why, in operator words; cut to ``MAX_ERROR_LENGTH``.

        Returns:
            Operation: ``failed``, one version later.

        Raises:
            ValidationError: If it is not ``running``.
        """
        self._require(OperationState.RUNNING)
        return replace(self, state=OperationState.FAILED, version=self.version + 1,
                       error=clip(error), finished_at=max(at, self.started_at or at))  # fmt: skip

    def expired(self, at: datetime, error: str) -> Operation:
        """Return the operation given up because no collector picked it up.

        Args:
            at: When it was given up (UTC).
            error: Why, in operator words.

        Returns:
            Operation: ``expired``, one version later.

        Raises:
            ValidationError: If it is not ``queued``.
        """
        self._require(OperationState.QUEUED)
        return replace(self, state=OperationState.EXPIRED, finished_at=max(at, self.requested_at),
                       error=clip(error), version=self.version + 1)  # fmt: skip

    def cancelled(self, at: datetime, actor: str) -> Operation:
        """Return the operation taken back before any collector claimed it (E.49).

        Args:
            at: When it was cancelled (UTC).
            actor: Who cancelled it, already cleaned.

        Returns:
            Operation: ``cancelled``, one version later, with ``by <actor>`` as its error.

        Raises:
            ValidationError: If it is not ``queued``: a running discovery is never stopped.
        """
        self._require(OperationState.QUEUED)
        return replace(self, state=OperationState.CANCELLED, finished_at=max(at, self.requested_at),
                       error=clip(f"by {actor}"), version=self.version + 1)  # fmt: skip

    def _require(self, state: OperationState) -> None:
        """Refuse a transition from any other state.

        Args:
            state: The state the transition starts from.

        Returns:
            None

        Raises:
            ValidationError: If the operation is in another state.
        """
        if self.state is not state:
            raise ValidationError(f"the operation is {self.state.value}, not {state.value}",
                                  field="state")  # fmt: skip


__all__ = [
    "ACTIVE_STATES",
    "FINISHED_STATES",
    "MAX_ACTOR_LENGTH",
    "MAX_ERROR_LENGTH",
    "CheckAnswer",
    "Operation",
    "OperationKind",
    "OperationResult",
    "OperationState",
    "clip",
]
