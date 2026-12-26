"""The build of the newest sample of each port at the collector's start (E.69 #4, SVC-003).

Polling and the service's readiness do not wait for it, and each writer of telemetry does. A test
holds the build back, with the write lock in its hand as the real one has it, and notes what else
happens.

Dependencies:
    pytest; vakr.app.collector; tests.integration.collector.collector_lab.

Example:
    $ uv run pytest tests/unit/app/collector/test_newest_build.py
"""

import asyncio
import threading
from collections.abc import Awaitable, Callable
from contextlib import AbstractContextManager
from pathlib import Path
from typing import Any

import pytest

from tests.contract import contract_samples as samples
from tests.integration.collector.collector_lab import lab_parts, make_root, wait_until
from tests.unit.adapters.sqlite.telemetry.telemetry_testkit import raw
from vakr.adapters.sqlite.telemetry import TELEMETRY_FILE, SqliteTelemetry, SqliteTelemetryStore
from vakr.app.collector import observation_loop
from vakr.app.collector import service as service_module
from vakr.app.collector.problems import read_trouble
from vakr.app.collector.service import CollectorService
from vakr.app.collector.timings import ServiceTimings
from vakr.domain.errors import StorageError

FAST = ServiceTimings(checkpoint_interval_s=600, health_interval_s=0.2, change_poll_s=0.1)
"""The baselines are written at the stop alone; health reports are the results that come in."""


class _HeldBuild:
    """The real build, which then keeps the write lock until ``go`` is set.

    Attributes:
        notes: What happened, in order: ``build``, ``built``, ``ready``, ``write``, ``pull``.
        go: Lets the build end.
    """

    def __init__(self, monkeypatch: pytest.MonkeyPatch, *, fails: bool = False) -> None:
        """Put the build in place, and the notes.

        Args:
            monkeypatch: Replaces the build, the write transaction, the partner's pull, and the
                message to systemd.
            fails: Whether the build fails in the end.

        Returns:
            None

        Raises:
            None
        """
        self.notes: list[str] = []
        self.go, self._thread = threading.Event(), 0
        build, writing = SqliteTelemetry.build_newest, SqliteTelemetryStore.writing

        def held(telemetry: SqliteTelemetry) -> int:
            """Build, wait, and end as asked.

            Args:
                telemetry: The telemetry.

            Returns:
                int: Rows written.

            Raises:
                StorageError: If this one is to fail.
            """
            assert threading.current_thread() is not threading.main_thread()
            self._thread = threading.get_ident()
            self.notes.append("build")
            rows = build(telemetry)
            with telemetry._store.writing():
                assert self.go.wait(30)
                self.notes.append("built")
            self._thread = 0
            if fails:
                raise StorageError("the database is busy", retryable=True)
            return rows

        def noted(store: SqliteTelemetryStore) -> AbstractContextManager[Any]:
            """Note who asks to write, but for the build.

            Args:
                store: The store.

            Returns:
                AbstractContextManager[Any]: The transaction.

            Raises:
                None
            """
            if threading.get_ident() != self._thread:
                self.notes.append("write")
            return writing(store)

        async def pull(service: CollectorService) -> None:
            """Stand for the pull of a partner's results.

            Args:
                service: The service.

            Returns:
                None

            Raises:
                None
            """
            self.notes.append("pull")
            await service.loops_stop.wait()

        monkeypatch.setattr(SqliteTelemetry, "build_newest", held)
        monkeypatch.setattr(SqliteTelemetryStore, "writing", noted)
        monkeypatch.setattr(observation_loop, "observation_pull_loop", pull)
        monkeypatch.setattr(service_module, "notify", lambda _text: self.notes.append("ready"))


async def _started(tmp_path: Path) -> tuple[CollectorService, asyncio.Task[int]]:
    """Start a collector whose spool still holds a result of its last run.

    Args:
        tmp_path: Test directory.

    Returns:
        tuple[CollectorService, asyncio.Task[int]]: The service, and its run.

    Raises:
        None
    """
    parts = await lab_parts(make_root(tmp_path, 161))
    await parts.spool.append([samples.health(parts.collector.id, samples.T0)])
    service = CollectorService(parts, FAST)
    return service, asyncio.create_task(service.run())


def _soon(check: Callable[[], bool]) -> Awaitable[bool]:
    """Wait until something holds.

    Args:
        check: The condition.

    Returns:
        Awaitable[bool]: False when it does not hold in time.

    Raises:
        None
    """

    async def holds() -> bool:
        """Ask once.

        Args:
            None

        Returns:
            bool: The state.

        Raises:
            None
        """
        return check()

    return wait_until(holds, 15)


def _building(service: CollectorService) -> bool:
    """Say whether the collector's last report names a build that began before it.

    Args:
        service: The collector.

    Returns:
        bool: True during the build.

    Raises:
        None
    """
    report = read_trouble(service.parts.spool.directory)
    assert report is not None
    return report.building_us is not None and report.building_us <= report.taken_us


@pytest.mark.parametrize("fails", [False, True])
def test_e69_4_polling_does_not_wait_for_the_build_and_each_writer_does(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture, fails: bool
) -> None:
    """E.69 #4, SVC-003, invariant 8: also after a build that failed the writers start.

    Args:
        tmp_path: Test directory.
        monkeypatch: Holds the build.
        caplog: Captures the log.
        fails: Whether the build fails.

    Returns:
        None

    Raises:
        None
    """
    build = _HeldBuild(monkeypatch, fails=fails)

    async def scenario() -> int:
        """Let results come in during the build, end it, and stop once they are stored.

        Args:
            None

        Returns:
            int: Exit status.

        Raises:
            None
        """
        service, run = await _started(tmp_path)
        spool, upkeep = service.parts.spool, service.upkeep
        # Four reports at 0.2 s: an ingester that did not wait has had time for a cycle.
        assert await _soon(lambda: "ready" in build.notes and spool.durable_seq >= 5)
        assert sorted(build.notes) == ["build", "ready"]
        assert service.scheduler.snapshot().draining is False
        assert _building(service) is True  # what `vakr check health` reads (E.73 #2)
        build.go.set()
        assert await _soon(lambda: service.ingester.status.acked_seq >= 5 and "pull" in build.notes
                           and upkeep.passes["retention"] > 0)  # fmt: skip
        assert not any(upkeep.failures.values())
        assert await _soon(lambda: _building(service) is False)
        service.request_stop()
        return await asyncio.wait_for(run, 20)

    with caplog.at_level("INFO", logger="vakr.app.collector.newest_build"):
        assert asyncio.run(scenario()) == 0
    assert build.notes.count("build") == 1
    events = [getattr(r, "event_id", "") for r in caplog.records]
    told = [e for e in events if e.startswith("telemetry.newest")]
    assert told == ["telemetry.newest_failed" if fails else "telemetry.newest_built"]


def test_e69_4_a_stop_during_the_build_loses_nothing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """E.69 #4, 16.4, SVC-T03: all is on disk before the stop waits for the build's thread.

    Args:
        tmp_path: Test directory.
        monkeypatch: Holds the build.

    Returns:
        None

    Raises:
        None
    """
    build = _HeldBuild(monkeypatch)
    count = "SELECT count(*) FROM obs_health_hot"

    async def stopped() -> tuple[Path, int]:
        """Stop while the build runs.

        Args:
            None

        Returns:
            tuple[Path, int]: The telemetry file, and how many results came in.

        Raises:
            None
        """
        service, run = await _started(tmp_path)
        parts = service.parts
        parts.telemetry_store._gate._wait_ms = 200  # the last write tries for 10 s in production
        assert await _soon(lambda: "ready" in build.notes and parts.spool.durable_seq >= 3)
        service.request_stop()
        assert await _soon(parts.checkpoint.is_file)  # step 6, after the spool and the last write
        await asyncio.sleep(0.1)
        assert not run.done()
        assert "built" not in build.notes
        assert _building(service) is False  # polling has ended, so the report names no build
        build.go.set()
        assert await asyncio.wait_for(run, 20) == 0
        assert "pull" not in build.notes
        assert not any(service.upkeep.passes.values())
        return parts.telemetry_store.path, parts.spool.durable_seq

    path, came = asyncio.run(stopped())
    assert path.name == TELEMETRY_FILE
    assert raw(path, count) == [(0,)]  # they stand in the spool

    async def again() -> None:
        """Start once more, and stop when everything of the first run is stored.

        Args:
            None

        Returns:
            None

        Raises:
            None
        """
        service, run = await _started(tmp_path)
        assert await _soon(lambda: service.ingester.status.acked_seq >= came)
        service.request_stop()
        assert await asyncio.wait_for(run, 20) == 0

    asyncio.run(again())
    assert raw(path, count)[0][0] >= came
