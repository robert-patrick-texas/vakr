"""Work in the background that ends with its owner (E.85).

asyncio keeps only a weak reference to a task, so whoever starts one holds it
until it ends, and cancels it at shutdown. ``Background`` does both for what a
person asks of the collector: the checks, the waits, and the talks with the
other node.

Dependencies:
    asyncio: Tasks.

Safety:
    The owner bounds how much it starts; nothing here does.

Example:
    >>> Background.__name__
    'Background'
"""

import asyncio
from collections.abc import Coroutine


class Background:
    """The tasks of one owner."""

    def __init__(self) -> None:
        """Start with none.

        Args:
            None

        Returns:
            None

        Raises:
            None
        """
        self._tasks: set[asyncio.Task[None]] = set()

    def start(self, work: Coroutine[object, object, None]) -> None:
        """Run some work, and hold it until it ends.

        Args:
            work: The coroutine; it handles its own errors.

        Returns:
            None

        Raises:
            None
        """
        task = asyncio.create_task(work)
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)

    async def stop(self) -> None:
        """Cancel what still runs, and wait until it has ended.

        Args:
            None

        Returns:
            None

        Raises:
            None
        """
        tasks = tuple(self._tasks)
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
