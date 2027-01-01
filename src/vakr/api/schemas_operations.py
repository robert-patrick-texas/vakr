"""Shapes of the operation endpoints: one operation, a page, a batch (API-011, E.32, E.48, E.85).

An operation is the progress and result of an asynchronous admin request:
``queued`` until a collector claims it, ``running`` while it runs, then
``succeeded`` with ``result`` (a rediscovery) or ``answer`` (a check), or
``failed``/``expired`` with ``error``.
``device_name`` is the device's current name, for display; the device's
identity is ``device_id``.

Dependencies:
    vakr.api.paging: Paging facts.
    vakr.domain.operations: The record and its result.

Safety:
    No field holds a secret; ``error`` is operator text capped at 500 characters.

Example:
    >>> sorted(OperationPage.__dataclass_fields__)
    ['page', 'rows']
"""

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime
from typing import Annotated
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from vakr.api.paging import PageInfo
from vakr.api.schemas_inventory import Reference
from vakr.domain.check_answers import CheckAnswer, PingAnswer, SnmpAnswer
from vakr.domain.ids import CollectorId
from vakr.domain.operations import MAX_ACTOR_LENGTH, Operation, OperationKind, OperationResult
from vakr.operations.limits import MAX_CHECK_BATCH

CheckedDevices = Annotated[list[UUID], Field(min_length=1, max_length=MAX_CHECK_BATCH,
                                             description="Device UUIDs.")]  # fmt: skip


class CheckRequest(BaseModel):
    """Body of ``POST /api/v1/devices/check`` (MPOS-011, E.85)."""

    model_config = ConfigDict(extra="forbid")
    devices: CheckedDevices
    collector: Reference | None = Field(None, description="The one collector to check from, by its "
                                        "name, position, or UUID; null: all.")  # fmt: skip


class PartnerRequest(BaseModel):
    """Body of ``POST /api/v1/replication/operations``: what the other node asks (E.85)."""

    model_config = ConfigDict(extra="forbid")
    kind: OperationKind
    devices: CheckedDevices
    requested_by: str = Field(max_length=MAX_ACTOR_LENGTH, description="Who asked at that node.")
    collector: UUID | None = Field(None, description="The collector that is meant, if one is.")


@dataclass(frozen=True, slots=True)
class CheckAnswerOut:
    """What one collector found in a check, or why it gave no answer (MPOS-011).

    Attributes:
        collector_id: The collector.
        position: Its position, such as ``east``; its name where vakr knows no position.
        asked_at: When it was asked (UTC).
        ping: The ping: its time, or why there is none.
        snmp: The SNMP read: its time and what the device says of itself, or why there is none.
        error: Why the collector itself gave no answer. It says nothing of the device.
    """

    collector_id: UUID
    position: str
    asked_at: datetime
    ping: PingAnswer | None
    snmp: SnmpAnswer | None
    error: str | None

    @classmethod
    def of(cls, found: CheckAnswer, positions: Mapping[CollectorId, str]) -> CheckAnswerOut:
        """Describe one collector's answer.

        Args:
            found: The answer.
            positions: Each collector's position.

        Returns:
            CheckAnswerOut: The description.

        Raises:
            None
        """
        where = positions.get(found.collector_id, str(found.collector_id))
        return cls(found.collector_id, where, found.asked_at, found.ping, found.snmp, found.error)


@dataclass(frozen=True, slots=True)
class OperationOut:
    """One admin operation (API-011).

    Attributes:
        id: Operation UUID; ``GET /api/v1/operations/{id}`` follows it.
        kind: ``rediscovery`` or ``check``.
        device_id: The device.
        device_name: Its current display name; ``null`` if it cannot be read.
        state: ``queued``, ``running``, ``succeeded``, ``failed``, ``expired``, or
            ``cancelled`` (E.49).
        requested_by: Username, ``local:<account>``, or ``cli:<login>``.
        requested_at: When it was asked for (UTC).
        started_at: When a collector claimed it.
        finished_at: When it ended.
        collector_id: The collector that ran it.
        result: What a succeeded rediscovery found and changed.
        error: Why a failed or expired operation did not succeed.
        target_id: The one collector that was asked, if not every one.
        answer: What each collector found in a succeeded check; empty otherwise.
    """

    id: UUID
    kind: str
    device_id: UUID
    device_name: str | None
    state: str
    requested_by: str
    requested_at: datetime
    started_at: datetime | None
    finished_at: datetime | None
    collector_id: UUID | None
    result: OperationResult | None
    error: str | None
    target_id: UUID | None
    answer: tuple[CheckAnswerOut, ...]

    @classmethod
    def of(
        cls, op: Operation, device_name: str | None,
        positions: Mapping[CollectorId, str] | None = None,
    ) -> OperationOut:  # fmt: skip
        """Describe a stored operation.

        Args:
            op: The record.
            device_name: The device's name, if known.
            positions: Each collector's position, for a check that has ended.

        Returns:
            OperationOut: The description.

        Raises:
            None
        """
        return cls(op.id, op.kind.value, op.device_id, device_name, op.state.value,
                   op.requested_by, op.requested_at, op.started_at, op.finished_at,
                   op.collector_id, op.result, op.error, op.target_id,
                   tuple(CheckAnswerOut.of(a, positions or {}) for a in op.answer))  # fmt: skip


@dataclass(frozen=True, slots=True)
class OperationBatch:
    """What one Discover now or Check now request for many devices did (E.48, E.85).

    Attributes:
        queued: The new operations, in request order.
        waiting: The operations that were already queued or running.
    """

    queued: tuple[OperationOut, ...]
    waiting: tuple[OperationOut, ...]


@dataclass(frozen=True, slots=True)
class OperationPage:
    """One page of operations, newest first (API-005).

    Attributes:
        rows: The operations.
        page: Paging facts.
    """

    rows: tuple[OperationOut, ...]
    page: PageInfo
