"""Which hardware took the place of which: the lines of replacement in a bundle (D-03, E.43).

When hirdir replaces a device, the new hardware gets a key of its own. The new
record names the keys before it in ``replaces``, the newest first, and the
tombstone of the old one names the new one in ``replaced_by``. Either may be
missing, and vakr may have missed the hardware in between. So both are read as
steps of one line, which can be walked either way.

Dependencies:
    vakr.inventory.source.records: The bundle.

Safety:
    Pure. A loop in the data ends the walk.

Example:
    >>> from datetime import datetime
    >>> new = SourceDevice("r3", "r3", "exa", replaces=("r2",))
    >>> old = Tombstone("device", "r1", "r1", datetime(2026, 12, 13), "replaced", "r2")
    >>> list(Lines([new], [old]).before("r3")), list(Lines([new], [old]).after("r1"))
    (['r2', 'r1'], ['r2', 'r3'])
"""

from collections import defaultdict, deque
from collections.abc import Collection, Iterable, Iterator

from vakr.inventory.source.records import SourceDevice, Tombstone

REPLACED = "replaced"


class Lines:
    """The steps from old hardware to new."""

    def __init__(self, devices: Iterable[SourceDevice], tombstones: Iterable[Tombstone]) -> None:
        """Read the steps.

        Args:
            devices: The bundle's devices.
            tombstones: The bundle's tombstones.

        Returns:
            None

        Raises:
            None
        """
        self._before: defaultdict[str, list[str]] = defaultdict(list)
        self._after: defaultdict[str, list[str]] = defaultdict(list)
        steps = [(old, one.id) for one in devices for old in one.replaces]
        steps += [(t.id, t.replaced_by) for t in tombstones
                  if t.entity == "device" and t.reason == REPLACED and t.replaced_by]  # fmt: skip
        for old, new in steps:
            self._before[new].append(old)
            self._after[old].append(new)

    def before(self, key: str, *, stop: Collection[str] = ()) -> Iterator[str]:
        """Walk back from a device.

        Args:
            key: The device's key in hirdir.
            stop: Keys whose own line is not walked: those go on by themselves.

        Returns:
            Iterator[str]: The keys before it, the nearest first.

        Raises:
            None
        """
        return self._walk(self._before, key, stop)

    def after(self, key: str) -> Iterator[str]:
        """Walk on from a device.

        Args:
            key: The device's key in hirdir.

        Returns:
            Iterator[str]: The keys after it, the nearest first.

        Raises:
            None
        """
        return self._walk(self._after, key, ())

    @staticmethod
    def _walk(steps: defaultdict[str, list[str]], key: str, stop: Collection[str]) -> Iterator[str]:
        """Follow the steps, the nearest first, each key once.

        Args:
            steps: The steps, either way.
            key: Where to start.
            stop: Keys whose own steps are not followed.

        Yields:
            str: Each key on the way.

        Raises:
            None
        """
        seen, queue = {key}, deque([key])
        while queue:
            for found in steps.get(queue.popleft(), ()):
                if found not in seen:
                    seen.add(found)
                    yield found
                    if found not in stop:
                        queue.append(found)
