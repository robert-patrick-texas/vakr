"""A few answers of late, each worked out once however many ask (E.28, E.65).

The first request of a new minute scans every interface for a ranking. Those that ask for the
same ranking meanwhile wait for that scan, and do not start one of their own.

Dependencies:
    threading, collections: One lock for the store, one for each answer in the making.

Safety:
    Bounded by ``most``. An answer that fails is not kept: whoever waited tries by itself.

Example:
    >>> kept = Kept[str, int](2)
    >>> kept.get("a", lambda: 1), kept.get("a", lambda: 2)
    (1, 1)
"""

import threading
from collections import OrderedDict
from collections.abc import Callable, Hashable


class Kept[K: Hashable, V]:
    """The answers of late, by key; the one used longest ago goes first."""

    def __init__(self, most: int) -> None:
        """Start with none.

        Args:
            most: How many answers to keep.

        Returns:
            None

        Raises:
            None
        """
        self._most = most
        self._lock = threading.Lock()
        self._found: OrderedDict[K, V] = OrderedDict()
        self._making: dict[K, threading.Lock] = {}

    def get(self, key: K, make: Callable[[], V]) -> V:
        """Return an answer, and work it out when it is not kept.

        Args:
            key: Everything that the answer depends on.
            make: Works it out; what it raises goes to the caller.

        Returns:
            V: The answer.

        Raises:
            None
        """
        with self._lock:
            if key in self._found:
                self._found.move_to_end(key)
                return self._found[key]
            gate = self._making.setdefault(key, threading.Lock())
        with gate:
            with self._lock:
                if key in self._found:  # another thread worked it out while this one waited
                    return self._found[key]
            try:
                answer = make()
                with self._lock:
                    self._found[key] = answer
                    while len(self._found) > self._most:
                        self._found.popitem(last=False)
            finally:
                with self._lock:
                    self._making.pop(key, None)
        return answer

    def clear(self) -> None:
        """Forget every answer.

        Args:
            None

        Returns:
            None

        Raises:
            None
        """
        with self._lock:
            self._found.clear()
