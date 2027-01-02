"""What explains a gap: telemetry loss and inventory (MVP-ACC-10).

A period without data is explained only by something vakr recorded
(E.35): telemetry-loss incidents (STORE-007), records that still wait in
the spool (E.95), and the inventory: when a
device was added, its admin state, what a person chose for the collector
(MPOS-009, E.86), and audited inventory changes.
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
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import timedelta

from vakr.domain.collector_choice import CollectorChoice, CollectorMode
from vakr.domain.enums import AdminState
from vakr.domain.source import POLLED
from vakr.domain.timestamps import to_epoch_us
from vakr.ports.telemetry.acceptance import PollMark
from vakr.query.acceptance_limits import DEFAULT_INTERVAL_S, US
from vakr.query.positions import SETTLES

NEVER_US = 1 << 62
"""Later than every time of a report."""
NOTHING_UNASKED = (0, 0)
"""The stretch without expected polls of a device for which nobody chose anything."""


def unasked(choice: CollectorChoice | None, marks: Sequence[PollMark]) -> tuple[int, int]:
    """Return the stretch in which a collector was not to poll a device, by what a person chose.

    Only the last choice counts (E.86 #7). Before one of On or Ping only there is such a stretch
    where the collector was Off until then, and it follows from the records: it begins at the last
    one before the choice.

    Args:
        choice: The choice for that collector; ``None`` when nobody chose.
        marks: Its poll records of the device, by scheduled time.

    Returns:
        tuple[int, int]: Start and end, epoch microseconds. From the choice on for Off. For On
        and Ping only it ends when the collector must have heard of it and polled once, and it
        begins with the choice where the collector polled until then.

    Raises:
        None
    """
    if choice is None:
        return NOTHING_UNASKED
    since_us = to_epoch_us(choice.since)
    if choice.mode is CollectorMode.OFF:
        return since_us, NEVER_US
    interval_s = marks[0].interval_s if marks else DEFAULT_INTERVAL_S
    end_us = since_us + int(SETTLES.total_seconds() + interval_s) * US
    if choice.mode_then(choice.since - timedelta(microseconds=1)) is not CollectorMode.OFF:
        return since_us, end_us
    before = bisect_left(marks, since_us, key=lambda m: m.scheduled_us)
    return marks[before - 1].scheduled_us if before else 0, end_us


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
class SpoolEvidence:
    """What one collector's spool folder on this node says about its gaps.

    Attributes:
        losses: Its telemetry-loss incidents, oldest first.
        waiting: When the oldest and the newest record that the store has not taken yet were
            written, epoch microseconds; ``None`` when nothing waits (E.95).
    """

    losses: tuple[LossRange, ...] = ()
    waiting: tuple[int, int] | None = None


@dataclass(frozen=True, slots=True)
class DeviceEvidence:
    """What the inventory says about one device over the window.

    Attributes:
        created_us: When the device record was created.
        admin_state: Its admin state now: what is polled.
        updated_us: When the record last changed.
        changes: Times of audited changes to the device or the whole inventory, sorted.
        maintenance: Its Maintenance mark now, from either layer (E.45 #10).
        choice: What a person chose for the collector that is judged, if anything.
    """

    created_us: int
    admin_state: AdminState
    updated_us: int
    changes: tuple[int, ...]
    maintenance: bool = False
    choice: CollectorChoice | None = None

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
