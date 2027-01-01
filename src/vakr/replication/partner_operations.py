"""Asking the other node to run a check or a discovery, and reading how it ended (MPOS-011, E.85).

A node runs its own part of a check itself. For the part of the other
collector it asks that node with the replication token, in three steps:
``start`` names the devices and gets an operation for each, or the reason why
not; ``progress`` reads those operations; whoever follows them repeats it
until each has ended. **Discover now** for a device that only the peer reads
goes the same way (MPOS-010).

Dependencies:
    vakr.replication.client: The bounded, verified requests.
    vakr.domain: Operations and answers, which check every value.

Safety:
    Blocking: call it in a worker thread. What the other node sends is
    checked like any input: an answer that breaks a rule becomes an error of
    that node, and never a statement about the device.

Example:
    >>> trouble(PartnerError(404, "not_found", "no such route"))
    'the other node runs an older release of vakr, which has no such request: update it'
"""

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Protocol
from uuid import UUID

from vakr.domain.check_answers import CheckAnswer, answer_from
from vakr.domain.ids import CollectorId, DeviceId
from vakr.domain.operations import ACTIVE_STATES, OperationKind, OperationResult, clip
from vakr.replication.client import EgressError, PartnerError, Query
from vakr.replication.token_file import TokenFileError

PATH = "operations"
_CODE = "unusable"
_UNUSABLE = "the other node sent an answer that vakr can't read"
_ODD = (KeyError, TypeError, ValueError, AttributeError)
"""What reading an answer raises where it is not as agreed; ``UUID(5)`` the last one."""


@dataclass(frozen=True, slots=True)
class PartnerReply:
    """How the other node's part ended for one device.

    Attributes:
        answer: What its collector found in a check.
        result: What it found in a discovery.
        error: Why there is neither. It is about the other node, unless a discovery ran and
            says itself what was wrong.
        said: Whether ``error`` is in the other node's own words, which don't name that node.
    """

    answer: CheckAnswer | None = None
    result: OperationResult | None = None
    error: str | None = None
    said: bool = False


class Partner(Protocol):
    """The requests that this module makes; ``PartnerClient`` has them."""

    def get_json(self, path: str, query: Query | None = None) -> Any:
        """GET one replication endpoint.

        Args:
            path: Relative to ``/api/v1/replication/``.
            query: Its parameters.

        Returns:
            Any: The parsed answer.

        Raises:
            PartnerError, EgressError: As ``PartnerClient.get_json``.
        """
        ...

    def post_json(self, path: str, body: Mapping[str, Any]) -> Any:
        """POST to one replication endpoint.

        Args:
            path: Relative to ``/api/v1/replication/``.
            body: What is asked.

        Returns:
            Any: The parsed answer.

        Raises:
            PartnerError, EgressError: As ``PartnerClient.post_json``.
        """
        ...


def start(
    partner: Partner, kind: OperationKind, devices: Sequence[DeviceId], actor: str,
    collector: CollectorId | None,
) -> tuple[dict[str, DeviceId], dict[DeviceId, PartnerReply]]:  # fmt: skip
    """Ask the other node for an operation of each device (blocking).

    Args:
        partner: The other node.
        kind: A check or a discovery.
        devices: At most ``limits.MAX_CHECK_BATCH`` devices.
        actor: Who asked here; the other node records it.
        collector: The collector that is meant; ``None`` for whichever that node has.

    Returns:
        tuple: The device of each operation by the operation's ID, and the devices that the
        other node refused, each with its reason.

    Raises:
        PartnerError, EgressError: If the other node can't be asked, or its answer is unusable.
    """
    found = partner.post_json(PATH, {
        "kind": kind.value, "devices": [str(d) for d in devices], "requested_by": actor,
        "collector": None if collector is None else str(collector),
    })  # fmt: skip
    try:
        refused = {DeviceId(UUID(r["device"])): PartnerReply(error=clip(str(r["reason"])),
                                                             said=True)
                   for r in found["refused"]}  # fmt: skip
        return {str(o["id"]): DeviceId(UUID(o["device_id"])) for o in found["operations"]}, refused
    except _ODD as exc:
        raise PartnerError(200, _CODE, _UNUSABLE) from exc


def progress(partner: Partner, ids: Iterable[str]) -> dict[str, PartnerReply]:
    """Read how the operations at the other node stand (blocking).

    Args:
        partner: The other node.
        ids: The operations that have not ended yet.

    Returns:
        dict[str, PartnerReply]: Each one that has ended since, by its ID.

    Raises:
        PartnerError, EgressError: If the other node can't be read, or its answer is unusable.
    """
    found = partner.get_json(PATH, {"id": list(ids)})
    try:
        return {str(o["id"]): _reply(o) for o in found["operations"]
                if o["state"] not in ACTIVE_STATES}  # fmt: skip
    except _ODD as exc:
        raise PartnerError(200, _CODE, _UNUSABLE) from exc


def _reply(op: Mapping[str, Any]) -> PartnerReply:
    """Read one operation that has ended.

    Args:
        op: The operation as the API describes it.

    Returns:
        PartnerReply: Its answer, its result or its error.

    Raises:
        None
    """
    try:
        if op["answer"]:
            (found,) = op["answer"]
            return PartnerReply(answer=answer_from(found, _utc(found["asked_at"])))
        if op["result"]:
            return PartnerReply(result=OperationResult(**op["result"]))
        if op["error"]:
            return PartnerReply(error=clip(str(op["error"])), said=True)
    except _ODD:  # of one operation: the others stay good
        pass
    return PartnerReply(error=_UNUSABLE)


def _utc(text: str) -> datetime:
    """Read a time of the API.

    Args:
        text: ISO 8601 in UTC.

    Returns:
        datetime: The time; the record that takes it checks that it is UTC.

    Raises:
        TypeError, ValueError: If it is no time.
    """
    return datetime.fromisoformat(text)


def trouble(error: Exception) -> str:
    """Say why the other node gave no answer, in operator words.

    Args:
        error: What a request raised.

    Returns:
        str: One phrase, never about the device.

    Raises:
        None
    """
    if isinstance(error, PartnerError):
        if error.status in (404, 405):  # this route has no 404 of its own
            return ("the other node runs an older release of vakr, which has no such request: "
                    "update it")  # fmt: skip
        if not error.code:  # a proxy in front of it answered, and not vakr
            return f"the other node can't be asked: HTTP {error.status}"
        return clip(error.message if error.code == _CODE
                    else f"the other node refused: {error.message}")  # fmt: skip
    if isinstance(error, EgressError):
        return clip(f"the other node can't be reached: {error}")
    if isinstance(error, (TokenFileError, OSError, ValueError)):  # this node's own files
        return clip(f"this node can't ask the other one: {error}")
    return f"an error inside the collector ({type(error).__name__})"
