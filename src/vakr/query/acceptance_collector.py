"""One collector's activity over a gaps report's window (MVP-ACC-10, E.44 #22, E.45 #40, E.95).

A period without data is explained only by something vakr recorded
(E.35): the collector's own health reports (every 60 s while it runs, so
a silence longer than 150 s means it was stopped or restarting, and two
reports in a row from different workers mean it restarted between them,
however quickly, E.44 #22), its telemetry-loss incidents (STORE-007), and
its spool fill level (a full spool refuses new polls, E.24). Two reports
in a row from different kernel boots mean the host restarted between them
(E.45 #40); reports stored before telemetry schema 5 carry no boot ID, so
their stops read as a collector stop, as before.

A collector that runs while its results are not stored is silent too, and it did not stop
(E.95). One worker on both sides of a silence ran all the while: a poll with no record there
was lost. And what waits in the spool of this node was polled, and is not lost.

Dependencies:
    bisect, itertools: Time lookups and pairs.
    vakr.query.acceptance_evidence, acceptance_limits: Loss ranges and thresholds.

Safety:
    Pure lookups over data the caller read.

Example:
    >>> m, none = 1_000_000, SpoolEvidence()
    >>> ev = CollectorEvidence.build([0, 60 * m, 400 * m], [], none, window=(0, 600 * m),
    ...                              local=True)
    >>> ev.silent(100 * m), ev.silent(30 * m), ev.silent(500 * m)
    (True, False, True)
    >>> ev = CollectorEvidence.build([0, 60 * m, 120 * m], [], none, window=(0, 180 * m),
    ...                              local=True, workers=["a", "a", "b"], boots=["x", "x", "y"])
    >>> ev.silent(30 * m), ev.silent(90 * m), ev.rebooted(90 * m, 60 * m)
    (False, True, True)
    >>> ev = CollectorEvidence.build([0, 400 * m], [], none, window=(0, 400 * m), local=True,
    ...                              workers=["a", "a"])
    >>> ev.silent(200 * m)
    False
"""

from bisect import bisect_left, bisect_right
from collections.abc import Sequence
from dataclasses import dataclass
from itertools import pairwise

from vakr.query.acceptance_evidence import LossRange, SpoolEvidence
from vakr.query.acceptance_limits import HEALTH_SILENCE_US, LATE_RECORD_US


def _changes(reports: Sequence[int], marks: Sequence[object | None]) -> set[tuple[int, int]]:
    """Return the stretches between two reports in a row whose marks differ.

    Args:
        reports: Health report times, sorted.
        marks: One mark (a worker or a boot) per report; empty when unknown.

    Returns:
        set[tuple[int, int]]: The stretches; a report without a mark changes nothing.

    Raises:
        None
    """
    who = marks or [None] * len(reports)
    return {
        (a, b) for (a, x), (b, y) in pairwise(zip(reports, who, strict=True))
        if x is not None and y is not None and x != y
    }  # fmt: skip


@dataclass(frozen=True, slots=True)
class CollectorEvidence:
    """One collector's activity, storage refusals, and losses over the report window.

    Attributes:
        silences: ``(start_us, end_us)`` stretches without a health report, or
            between two reports of different workers (a restart), sorted.
        full: Times of health reports with the spool at or above the full threshold, sorted.
        losses: Telemetry-loss incidents of this collector.
        window_end_us: End of the report window.
        local: Whether this is the node's own collector (a peer's silence may be replication lag).
        reboots: Stretches between two reports of different kernel boots (a host
            restart, E.45 #40), sorted; a subset of ``silences``.
        waiting: When the oldest and the newest record in the spool that the store has not
            taken were written; ``None`` when nothing waits.
    """

    silences: tuple[tuple[int, int], ...]
    full: tuple[int, ...]
    losses: tuple[LossRange, ...]
    window_end_us: int
    local: bool
    reboots: tuple[tuple[int, int], ...] = ()
    waiting: tuple[int, int] | None = None

    @classmethod
    def build(
        cls, reports: Sequence[int], full: Sequence[int], spool: SpoolEvidence, *,
        window: tuple[int, int], local: bool, workers: Sequence[object | None] = (),
        boots: Sequence[object | None] = (),
        beside: tuple[object | None, object | None] = (None, None),
    ) -> CollectorEvidence:  # fmt: skip
        """Derive the silences from the health report times and the workers that wrote them.

        Each start of the collector makes a new worker, so a change of worker
        between two reports is a restart, however short. Reports stored
        before this rule carry their worker too, so it explains them as well.
        One worker on both sides of a silence is no stop: a stalled one records
        each slot that it missed (SCHED-017), so a slot with no record was lost,
        unless the host was suspended or its clock was set forward (E.95 #5).

        Args:
            reports: Health report times, sorted.
            full: Report times with a full spool, sorted.
            spool: What its spool folder says: loss incidents, and what waits there.
            window: ``(start_us, end_us)``.
            local: Whether the collector is this node's.
            workers: The worker of each report, in the same order; empty when unknown.
            boots: The kernel boot of each report, in the same order; empty when
                unknown. Reports stored before telemetry schema 5 have none.
            beside: The worker of the last report before the window and of the first one
                after it, so that a window that cuts a silence reads as a longer one.

        Returns:
            CollectorEvidence: The evidence.

        Raises:
            None
        """
        edges = [window[0], *reports, window[1]]
        who = [beside[0], *(workers or [None] * len(reports)), beside[1]]
        silent = {
            (a, b) for (a, x), (b, y) in pairwise(zip(edges, who, strict=True))
            if (b - a > HEALTH_SILENCE_US or (not reports and b > a)) and (x is None or x != y)
        }  # fmt: skip
        restarts, reboots = _changes(reports, workers), _changes(reports, boots)
        return cls(tuple(sorted(silent | restarts)), tuple(full), spool.losses, window[1], local,
                   tuple(sorted(reboots)), spool.waiting)  # fmt: skip

    def _silence(self, at_us: int) -> tuple[int, int] | None:
        """Return the silence containing an instant, if any.

        Args:
            at_us: The instant.

        Returns:
            tuple[int, int] | None: The stretch.

        Raises:
            None
        """
        i = bisect_right(self.silences, (at_us, 1 << 62)) - 1
        if i >= 0 and self.silences[i][0] <= at_us < self.silences[i][1]:
            return self.silences[i]
        return None

    def silent(self, at_us: int) -> bool:
        """Tell whether the collector reported no health around an instant.

        Args:
            at_us: The instant.

        Returns:
            bool: Inside a silence.

        Raises:
            None
        """
        return self._silence(at_us) is not None

    def silent_to_end(self, at_us: int) -> bool:
        """Tell whether a silence containing the instant lasts until the window ends.

        Args:
            at_us: The instant.

        Returns:
            bool: The collector has not reported since, in this window.

        Raises:
            None
        """
        span = self._silence(at_us)
        return span is not None and span[1] >= self.window_end_us

    def stopping(self, at_us: int, period_us: int) -> bool:
        """Tell whether the collector was stopped, or stopping, when a slot came due (E.44 #22).

        A clean stop ends new polls at once, but its worker writes one more
        report as it ends: a slot due up to two intervals before a silence
        is the stop's too.

        Args:
            at_us: The slot's time.
            period_us: The slot's poll interval.

        Returns:
            bool: Inside a silence, or one starts within two intervals.

        Raises:
            None
        """
        return self._stop(at_us, period_us) is not None

    def rebooted(self, at_us: int, period_us: int) -> bool:
        """Tell whether the stop ``stopping`` finds was a host restart (E.45 #40).

        Args:
            at_us: The slot's time.
            period_us: The slot's poll interval.

        Returns:
            bool: The boot ID changed across that stop's silence.

        Raises:
            None
        """
        return self._stop(at_us, period_us) in self.reboots

    def _stop(self, at_us: int, period_us: int) -> tuple[int, int] | None:
        """Find the silence of a stop that a slot falls in (E.44 #22).

        Args:
            at_us: The slot's time.
            period_us: The slot's poll interval.

        Returns:
            tuple[int, int] | None: The silence that holds the slot, else one that
            starts within two intervals after it, else ``None``.

        Raises:
            None
        """
        if (span := self._silence(at_us)) is not None:
            return span
        i = bisect_left(self.silences, (at_us, 0))
        return next((s for s in self.silences[i : i + 1] if s[0] - at_us <= 2 * period_us), None)

    def waits(self, at_us: int, period_us: int) -> bool:
        """Tell whether the record of a slot can be one that still waits in the spool (E.95).

        Args:
            at_us: The slot's time.
            period_us: The slot's poll interval.

        Returns:
            bool: The collector wrote records then that the store has not taken.

        Raises:
            None
        """
        if self.waiting is None:
            return False
        return self.waiting[0] - max(period_us, LATE_RECORD_US) <= at_us <= self.waiting[1]

    def spool_full(self, at_us: int, within_us: int) -> bool:
        """Tell whether a health report within ``within_us`` of an instant showed a full spool.

        Args:
            at_us: The instant.
            within_us: Tolerance either side.

        Returns:
            bool: The spool was full then.

        Raises:
            None
        """
        i = bisect_left(self.full, at_us - within_us)
        return i < len(self.full) and self.full[i] <= at_us + within_us

    def loss(self, at_us: int, observation_class: str) -> LossRange | None:
        """Return a loss incident that accounts for a class at an instant.

        Args:
            at_us: The instant.
            observation_class: An ``ObservationType`` value.

        Returns:
            LossRange | None: The first such incident.

        Raises:
            None
        """
        return next((x for x in self.losses if x.covers(at_us, observation_class)), None)
