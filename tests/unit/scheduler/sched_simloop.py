"""A virtual-time asyncio event loop driven by ``ManualClock`` (SCHED-T03..T07, TEST-004).

The scheduler waits with ordinary asyncio sleeps and timeouts, which read
``loop.time()``. This loop's ``time()`` is a ``ManualClock``'s monotonic
reading, and its selector never blocks: when the loop would wait for the
next timer, the selector advances the clock to it instead. Simulated hours
therefore run in milliseconds, deterministically, with the real scheduler
code and no patched sleeps.

Only timers exist here. The loop's self-pipe is registered but never
polled, so nothing may depend on file-descriptor readiness or threads; a
wait with no timer at all would hang forever in a real loop, and raises
``VirtualDeadlockError`` here instead.

Dependencies:
    asyncio, selectors: The loop and a selector that only advances time.
    vakr.ports.clock: ``ManualClock``.

Example:
    >>> import asyncio
    >>> clock = new_clock()
    >>> run_virtual(clock, asyncio.sleep(3600))
    >>> clock.monotonic()
    4600.0
"""

import asyncio
import math
import selectors
from collections.abc import Coroutine
from datetime import UTC, datetime, timedelta
from typing import Any

from vakr.ports.clock import ManualClock

START = datetime(2026, 10, 20, 12, 0, tzinfo=UTC)


class VirtualDeadlockError(RuntimeError):
    """The loop had nothing ready and no timer: a real loop would hang."""


class _TimeOnlySelector(selectors.SelectSelector):
    """Keeps the loop's registrations, reports no I/O, and advances virtual time.

    Only ``select`` is replaced, so the self-pipe is registered as usual and
    ``select.select`` is never called.
    """

    def __init__(self, clock: ManualClock) -> None:
        """Bind the selector to the clock it advances.

        Args:
            clock: The virtual clock.

        Returns:
            None

        Raises:
            None
        """
        super().__init__()
        self._clock = clock

    def select(self, timeout: float | None = None) -> list[tuple[selectors.SelectorKey, int]]:
        """Advance the clock to the next timer instead of waiting.

        Args:
            timeout: Seconds until the loop's next timer, or ``None``.

        Returns:
            list[tuple[selectors.SelectorKey, int]]: Always empty.

        Raises:
            VirtualDeadlockError: When there is no timer to advance to.
        """
        if timeout is None:
            raise VirtualDeadlockError("nothing is ready and no timer is scheduled")
        if timeout > 0:
            # Round up to the clock's microsecond step so the timer is due on wake-up.
            self._clock.advance(timedelta(microseconds=math.ceil(timeout * 1e6)))
        return []


class VirtualTimeLoop(asyncio.SelectorEventLoop):
    """An event loop whose time is a ``ManualClock``'s monotonic reading."""

    def __init__(self, clock: ManualClock) -> None:
        """Create the loop.

        Args:
            clock: The virtual clock; the loop advances it.

        Returns:
            None

        Raises:
            None
        """
        super().__init__(_TimeOnlySelector(clock))
        self._virtual_clock = clock
        self._clock_resolution = 1e-6  # ManualClock moves in whole microseconds

    def time(self) -> float:
        """Return virtual monotonic time.

        Args:
            None

        Returns:
            float: ``clock.monotonic()``.

        Raises:
            None
        """
        return self._virtual_clock.monotonic()


def new_clock() -> ManualClock:
    """Return a manual clock at the shared test start time.

    Args:
        None

    Returns:
        ManualClock: Wall clock at ``START``, monotonic at 1000 s.

    Raises:
        None
    """
    return ManualClock(START, monotonic_start=1000.0)


def run_virtual[T](clock: ManualClock, coro: Coroutine[Any, Any, T]) -> T:
    """Run a coroutine to completion in virtual time.

    Args:
        clock: The virtual clock.
        coro: The coroutine.

    Returns:
        T: The coroutine's result.

    Raises:
        VirtualDeadlockError: When the coroutine waits on something with no timer.
    """
    with asyncio.Runner(loop_factory=lambda: VirtualTimeLoop(clock)) as runner:
        return runner.run(coro)
