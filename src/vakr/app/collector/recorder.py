"""Recording how an operation ended, again where the store fails once (E.32, E.85).

An operation whose end is not recorded stays ``running`` until vakr-collector
restarts. Its device then gets no new one, because each request joins the one
that is active. So one failure of the store, such as a lock that is held for
too long, is no reason to give up.

Dependencies:
    vakr.operations: The record.

Safety:
    One write at a time: a hundred checks can end at one moment, and the store
    has one writer. Each would hold a worker thread while it waits for it.

Example:
    >>> TRIES, PAUSE_S
    (3, 2.0)
"""

import asyncio
import logging

from vakr.domain.operations import CheckAnswer, Operation, OperationResult
from vakr.operations import CollectorOperations

_LOG = logging.getLogger(__name__)
TRIES = 3
"""How often the end of one operation is written at most."""
PAUSE_S = 2.0
"""Seconds between two tries."""


class Recorder:
    """Writes the ends of operations, one after the other."""

    def __init__(self, ops: CollectorOperations) -> None:
        """Bind to this collector's operations.

        Args:
            ops: The claims and the records.

        Returns:
            None

        Raises:
            None
        """
        self._ops, self._one = ops, asyncio.Lock()

    async def record(
        self, op: Operation, found: OperationResult | tuple[CheckAnswer, ...] | None, error: str
    ) -> bool:
        """Write how an operation ended.

        Args:
            op: The running operation.
            found: What a rediscovery or a check found, or ``None``.
            error: Why there is nothing.

        Returns:
            bool: False where every try failed; restart recovery then settles it.

        Raises:
            None
        """
        trouble = ""
        for again in range(TRIES):
            if again:
                await asyncio.sleep(PAUSE_S)
            try:
                async with self._one:
                    await asyncio.to_thread(self._ops.finish, op, found, error)
            except Exception as exc:  # noqa: BLE001 - the operation must not stay running
                trouble = type(exc).__name__
            else:
                return True
        _LOG.warning("cannot record operation %s (%s)", op.id, trouble,
                     extra={"event_id": "operations.unrecorded"})  # fmt: skip
        return False
