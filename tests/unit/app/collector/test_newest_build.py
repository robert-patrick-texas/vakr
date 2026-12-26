"""The build of the newest sample of each port at the collector's start (E.69, SVC-003).

Dependencies:
    pytest; vakr.app.collector; tests.integration.collector.collector_lab.

Example:
    $ uv run pytest tests/unit/app/collector/test_newest_build.py
"""

import asyncio
import threading
from pathlib import Path
from unittest.mock import patch

import pytest

from tests.integration.collector.collector_lab import make_root, wait_until
from vakr.adapters.sqlite.telemetry import SqliteTelemetry
from vakr.adapters.sqlite.telemetry.writer import SqliteObservationWriter
from vakr.app.collector.build import build_parts
from vakr.app.collector.service import CollectorService
from vakr.app.collector.timings import ServiceTimings
from vakr.domain.errors import StorageError

FAST = ServiceTimings(checkpoint_interval_s=0.2, health_interval_s=0.2, change_poll_s=0.1)


@pytest.mark.parametrize("fails", [False, True])
def test_e69_the_collector_builds_before_its_first_write(
    tmp_path: Path, caplog: pytest.LogCaptureFixture, fails: bool
) -> None:
    """E.69, invariant 8: one build, in a worker thread; one that fails does not stop collection.

    Args:
        tmp_path: Test directory.
        caplog: Captures the log.
        fails: Whether the build fails.

    Returns:
        None

    Raises:
        None
    """
    done: list[str] = []
    build, write = SqliteTelemetry.build_newest, SqliteObservationWriter.write_batch

    def built(self: SqliteTelemetry) -> int:
        """Note the build, and do it or fail.

        Args:
            self: The telemetry.

        Returns:
            int: Rows written.

        Raises:
            StorageError: If this one is to fail.
        """
        assert threading.current_thread() is not threading.main_thread()
        done.append("build")
        if fails:
            raise StorageError("the database is busy", retryable=True)
        return build(self)

    def written(self: SqliteObservationWriter, *args: object) -> object:
        """Note a write, and do it.

        Args:
            self: The writer.
            *args: The batch.

        Returns:
            object: The result.

        Raises:
            None
        """
        done.append("write")
        return write(self, *args)  # ty: ignore[invalid-argument-type]

    async def wrote() -> bool:
        """Tell whether a batch was stored.

        Args:
            None

        Returns:
            bool: The state.

        Raises:
            None
        """
        return "write" in done

    async def scenario() -> int:
        """Run until the first health report is stored, then stop.

        Args:
            None

        Returns:
            int: Exit status.

        Raises:
            None
        """
        service = CollectorService(await build_parts(make_root(tmp_path, 161)), FAST)
        task = asyncio.create_task(service.run())
        assert await wait_until(wrote, 15)
        service.request_stop()
        return await asyncio.wait_for(task, 20)

    with (caplog.at_level("INFO", logger="vakr.app.collector.newest_build"),
          patch.object(SqliteTelemetry, "build_newest", built),
          patch.object(SqliteObservationWriter, "write_batch", written)):  # fmt: skip
        assert asyncio.run(scenario()) == 0
    assert (done[0], done.count("build")) == ("build", 1)
    events = [getattr(r, "event_id", "") for r in caplog.records]
    assert ("telemetry.newest_failed" in events, "telemetry.newest_built" in events) == (
        fails, not fails)  # fmt: skip
