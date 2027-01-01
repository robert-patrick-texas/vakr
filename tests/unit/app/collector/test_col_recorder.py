"""Recording how an operation ended: again after a failure, and one at a time (E.32, E.85).

Dependencies:
    pytest; vakr.app.collector.recorder.

Example:
    $ uv run pytest tests/unit/app/collector/test_col_recorder.py
"""

import asyncio
import threading
import time

import pytest

from tests.contract import contract_samples as s
from tests.contract.contract_metadata_operations import operation
from vakr.app.collector import recorder
from vakr.domain.errors import StorageError
from vakr.domain.operations import Operation


class Ends:
    """The records of a collector, which note how they are written.

    Attributes:
        broken: Whether every write fails.
        written: How often a write was tried.
        most: The most writes at one time.
    """

    def __init__(self) -> None:
        """Start with none.

        Args:
            None

        Returns:
            None

        Raises:
            None
        """
        self.broken, self.written, self.most = False, 0, 0
        self._now, self._lock = 0, threading.Lock()

    def finish(self, _op: Operation, _found: object, _error: str) -> None:
        """Take 2 ms for one write.

        Args:
            _op: The operation.
            _found: What it found.
            _error: Why it found nothing.

        Returns:
            None

        Raises:
            StorageError: While ``broken``.
        """
        with self._lock:
            self.written, self._now = self.written + 1, self._now + 1
            self.most = max(self.most, self._now)
        time.sleep(0.002)
        with self._lock:
            self._now -= 1
        if self.broken:
            raise StorageError("database is locked", retryable=True)


def test_e85_ends_are_written_one_at_a_time_and_a_dead_store_is_given_up(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """E.85: a hundred checks that end at once take one worker thread; a write has three tries.

    Args:
        monkeypatch: Shortens the pause.

    Returns:
        None

    Raises:
        None
    """
    monkeypatch.setattr(recorder, "PAUSE_S", 0.001)

    async def scenario() -> Ends:
        """Record many ends at once, then one on a store that stays broken.

        Args:
            None

        Returns:
            Ends: The records.

        Raises:
            None
        """
        ends, op = Ends(), operation(s.device().id)
        writer = recorder.Recorder(ends)  # ty: ignore[invalid-argument-type]
        assert all(await asyncio.gather(*(writer.record(op, None, "no") for _ in range(20))))
        assert ends.written == 20
        ends.broken = True
        assert not await writer.record(op, None, "no")
        assert ends.written == 20 + recorder.TRIES
        return ends

    assert asyncio.run(scenario()).most == 1
