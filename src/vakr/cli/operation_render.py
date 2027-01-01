"""Text and JSON shapes of admin operations for ``vakr inventory`` (API-011, DISC-T03).

``operation_row`` is the ``--json`` shape, the same fields the API answers,
with UTC times; ``operation_lines`` is the table of ``vakr inventory
operations``, with times in the master time zone (ADR-039); the words come
from ``vakr.query.operation_text``.

Dependencies:
    vakr.domain.operations, vakr.query: The record, JSON times, and the words.
    vakr.query.text: Times in the master time zone.

Safety:
    Pure; operations hold no secret.

Example:
    >>> from datetime import UTC
    >>> operation_lines((), {}, UTC)
    ['no operations']
"""

from collections.abc import Mapping
from dataclasses import asdict
from datetime import tzinfo

from vakr.domain.ids import CollectorId, DeviceId
from vakr.domain.operations import CheckAnswer, Operation, OperationKind
from vakr.query.jsonable import iso_utc
from vakr.query.operation_text import outcome_words
from vakr.query.text import shown

_KIND = {OperationKind.REDISCOVERY: "", OperationKind.CHECK: "check "}
"""What stands before the outcome in the list: nothing for a rediscovery, as ever."""


def operation_row(
    op: Operation, device_name: str | None, positions: Mapping[CollectorId, str] | None = None
) -> dict[str, object]:
    """Return the ``--json`` shape of one operation (the API's fields).

    Args:
        op: The operation.
        device_name: The device's name, if known.
        positions: Each collector's position, for the answers of a check.

    Returns:
        dict[str, object]: JSON-ready values.

    Raises:
        None
    """
    res = op.result
    return {
        "id": str(op.id), "kind": op.kind.value, "device_id": str(op.device_id),
        "device_name": device_name, "state": op.state.value, "requested_by": op.requested_by,
        "requested_at": iso_utc(op.requested_at),
        "started_at": None if op.started_at is None else iso_utc(op.started_at),
        "finished_at": None if op.finished_at is None else iso_utc(op.finished_at),
        "collector_id": None if op.collector_id is None else str(op.collector_id),
        "result": None if res is None else {
            "interfaces": res.interfaces, "new": res.new, "renumbered": res.renumbered,
            "missing": res.missing, "reviews_opened": res.reviews_opened,
            "capability_changes": res.capability_changes, "partial": res.partial,
            "duration_ms": res.duration_ms,
        },
        "error": op.error,
        "target_id": None if op.target_id is None else str(op.target_id),
        "answer": [_answer_row(a, positions or {}) for a in op.answer],
    }  # fmt: skip


def _answer_row(found: CheckAnswer, positions: Mapping[CollectorId, str]) -> dict[str, object]:
    """Return the ``--json`` shape of one collector's answer (the API's fields).

    Args:
        found: The answer.
        positions: Each collector's position.

    Returns:
        dict[str, object]: JSON-ready values.

    Raises:
        None
    """
    where = str(found.collector_id)
    return asdict(found) | {"collector_id": where, "asked_at": iso_utc(found.asked_at),
                            "position": positions.get(found.collector_id, where)}  # fmt: skip


def operation_lines(
    ops: tuple[Operation, ...], names: Mapping[DeviceId, str], zone: tzinfo,
    positions: Mapping[CollectorId, str] | None = None,
) -> list[str]:  # fmt: skip
    """Return the operations table, newest first.

    Args:
        ops: The operations.
        names: Device names by ID.
        zone: The master time zone.
        positions: Each collector's position, for the answers of a check.

    Returns:
        list[str]: A header and one line per operation, or a single note.

    Raises:
        None
    """
    if not ops:
        return ["no operations"]
    width = max(len(names.get(o.device_id, "?")) for o in ops)
    width = max(width, len("DEVICE"))
    times = [shown(op.requested_at, zone) for op in ops]
    tw = max(len("REQUESTED"), *map(len, times))  # a zone's short name may be +0545
    lines = [f"{'REQUESTED':<{tw}}  {'DEVICE':<{width}}  {'BY':<20}  OUTCOME"]
    for op, when in zip(ops, times, strict=True):
        name = names.get(op.device_id, str(op.device_id))
        lines.append(f"{when:<{tw}}  {name:<{width}}  "
                     f"{op.requested_by[:20]:<20}  {_KIND[op.kind]}"
                     f"{outcome_words(op, positions)}  ({op.id})")  # fmt: skip
    return lines
