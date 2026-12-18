"""What explains a gap: telemetry loss and inventory (MVP-ACC-10).

A period without data is explained only by something vakr recorded
(E.35): telemetry-loss incidents (STORE-007) and the inventory: when a
device was added, its admin state, and audited inventory changes.
``DeviceEvidence`` answers the questions the classifier asks about one
instant; the collector's own activity is in ``acceptance_collector``.

Dependencies:
    bisect: Time lookups in sorted lists.
    vakr.domain: Admin states.

Safety:
    Pure lookups over data the caller read.

Example:
    >>> LossRange("unclean_stop", 0, 10, (), "stopped").covers(5, "icmp")
    True
"""

from bisect import bisect_left
from dataclasses import dataclass

from vakr.domain.enums import AdminState
from vakr.domain.source import POLLED


@dataclass(frozen=True, slots=True)
class LossRange:
    """A telemetry-loss incident as the gap report needs it (STORE-007, E.8).

    Attributes:
        kind: The incident kind, such as ``unclean_stop``.
        start_us: Start of the affected range, if known.
        end_us: End of the affected range, if known.
        classes: Affected observation types; empty when unknown (then every type).
        detail: The incident's operator sentence.
    """

    kind: str
    start_us: int | None
    end_us: int | None
    classes: tuple[str, ...]
    detail: str

    def covers(self, at_us: int, observation_class: str) -> bool:
        """Tell whether the incident accounts for one observation class at one instant.

        Args:
            at_us: The instant.
            observation_class: An ``ObservationType`` value.

        Returns:
            bool: Inside a known range, and the class is affected or unknown.

        Raises:
            None
        """
        if self.start_us is None or self.end_us is None:
            return False
        affected = not self.classes or observation_class in self.classes
        return affected and self.start_us <= at_us <= self.end_us


@dataclass(frozen=True, slots=True)
class DeviceEvidence:
    """What the inventory says about one device over the window.

    Attributes:
        created_us: When the device record was created.
        admin_state: Its admin state now: what is polled.
        updated_us: When the record last changed.
        changes: Times of audited changes to the device or the whole inventory, sorted.
        maintenance: Its Maintenance mark now, from either layer (E.45 #10).
    """

    created_us: int
    admin_state: AdminState
    updated_us: int
    changes: tuple[int, ...]
    maintenance: bool = False

    def offline_since(self, at_us: int) -> bool:
        """Tell whether the device polls nothing, or carries the mark, since before an instant.

        Args:
            at_us: The instant.

        Returns:
            bool: Not scheduled then, or in Maintenance, by its state: never a loss (E.45 #10).

        Raises:
            None
        """
        return (self.admin_state not in POLLED or self.maintenance) and self.updated_us <= at_us

    def changed_near(self, start_us: int, end_us: int) -> int | None:
        """Return the first audited change inside ``[start_us, end_us]``, if any.

        Args:
            start_us: Start.
            end_us: End.

        Returns:
            int | None: The change time.

        Raises:
            None
        """
        i = bisect_left(self.changes, start_us)
        return self.changes[i] if i < len(self.changes) and self.changes[i] <= end_us else None
