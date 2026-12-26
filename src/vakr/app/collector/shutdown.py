"""Graceful shutdown of the collector service, in the order of 16.4 (SVC-003, SVC-T03).

1. Mark the service draining (``STOPPING=1``), and stop the timers,
   telemetry upkeep, the ingester's write cycles, and discovery: nothing new
   starts. An upkeep pass or a write already in progress finishes.
2. Stop the scheduler: running polls get ``scheduler.shutdown_grace``, the
   rest are cancelled and recorded with what their finished steps produced,
   and every slot that will not run is recorded as not attempted.
3. Drain the outbox into the spool, then spool a last collector-health
   observation marked ``UNAVAILABLE``, so its devices read "collector
   unavailable" while it is stopped instead of a stale "degraded".
4. Close the spool: queued records are written and fsynced, and the
   clean-stop marker is set.
5. Stop the ingester after one last write of everything spooled.
6. Write the final rate-baseline checkpoint, so the next start resumes rates.
7. Close the adapters and both databases.

A stop during the build at the start (E.69) keeps this order. The upkeep and
the partner's pull then never start. The last write of step 5 waits for the
write lock as any other, at most ``lock_wait_ms``; without it the results stay
in the spool for the next start. Step 7 waits for the end of the build: its
thread cannot be cancelled, and it reads the telemetry. By then everything is
on disk, so a kill at the unit's timeout loses nothing.

A part that ended before the stop, or fails during it, is logged once, and
the run exits 1.
The steps are bounded by ``scheduler.shutdown_grace`` plus the adapters'
own bounds; the total is logged against the budget in Appendix E.27. The
option's maximum keeps that budget below the unit's ``TimeoutStopSec``.

Dependencies:
    asyncio: Waiting for tasks.
    vakr.service.sdnotify: The ``STOPPING=1`` notification.

Safety:
    Never cancels a spool append or a database write in progress.

Example:
    >>> shut_down.__name__
    'shut_down'
"""

import asyncio
import contextlib
import logging
from typing import TYPE_CHECKING

from vakr.app.collector.timers import health_tick, write_checkpoint
from vakr.service.sdnotify import notify

if TYPE_CHECKING:
    from vakr.app.collector.service import CollectorService

_LOG = logging.getLogger(__name__)


async def shut_down(service: CollectorService, tasks: dict[str, asyncio.Task[None]]) -> None:
    """Stop in 16.4 order, and log how long it took against the stop budget.

    Args:
        service: The service.
        tasks: The long-running tasks by name.

    Returns:
        None

    Raises:
        None
    """
    began = service.clock.monotonic()
    ended = {name: task for name, task in tasks.items() if task.done()}
    for name, task in ended.items():  # every part runs until the stop: one that ended failed
        note_failure(service, name, task, stopping=False)
    notify("STOPPING=1\nSTATUS=draining")
    service.loops_stop.set()
    service.upkeep.stop()
    service.ingester.begin_stop()  # its last write comes after the spool closes
    await service.discovery.stop()
    service.scheduler.stop()
    await asyncio.gather(tasks["scheduler"], return_exceptions=True)
    service.pump.stop()
    await asyncio.gather(tasks["spool pump"], return_exceptions=True)
    await service.pump.drain()
    with contextlib.suppress(Exception):
        await health_tick(service, stopping=True)
    await asyncio.gather(*tasks.values(), *service.reloads, return_exceptions=True)
    for name, task in tasks.items():
        if name not in ended and not task.cancelled() and task.exception() is not None:
            note_failure(service, name, task, stopping=True)  # return_exceptions must not hide it
    await service.parts.spool.close()
    await service.ingester.stop()
    await write_checkpoint(service)
    await service.newest
    await service.parts.close()
    took = service.clock.monotonic() - began
    budget = service.parts.scheduler.shutdown_grace_s + service.timings.stop_budget_s
    level = logging.WARNING if took > budget else logging.INFO
    _LOG.log(
        level,
        "collector stopped in %.1f s (budget %.0f s)",
        took,
        budget,
        extra={"event_id": "collector.stopped"},
    )


def note_failure(
    service: CollectorService, name: str, task: asyncio.Task[None], *, stopping: bool
) -> None:
    """Log a part that ended on its own, and make the run exit 1.

    Args:
        service: The service.
        name: The part's name, as the log shows it.
        task: The part's finished task.
        stopping: True when the part failed after the stop began, so the
            line does not say the failure starts the stop.

    Returns:
        None

    Raises:
        None
    """
    service.failed = name
    error = None if task.cancelled() else task.exception()
    _LOG.error(
        "%s stopped unexpectedly (%s)%s",
        name,
        type(error).__name__,
        " during the stop" if stopping else "; shutting down",
        extra={"event_id": "collector.component_failed"},
    )
