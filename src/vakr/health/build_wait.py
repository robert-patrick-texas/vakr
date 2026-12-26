"""The build at the collector's start, as the ``spool`` check names it (E.69, E.73 #2, OBS-007).

At each start the collector builds the rows of the newest samples. The build holds the telemetry's
write lock, so results wait in the spool and the ingester writes no ``status.json``. Seen from
outside, that is what a collector looks like that has stopped, or whose ingestion is behind. The
collector itself still works: each health report puts the build's start into ``trouble.json``,
which needs no database.

A build never hides a stop. It counts only while the collector reports, only until the ingester
writes again, and as the reason of a wait only for ``LIMIT_S``.

Dependencies:
    vakr.app.collector.problems: ``TroubleReport``.
    vakr.health.collector_check: ``STALE_S``, from when on a report is not current.
    vakr.query.text: Times and ages as vakr shows them.

Safety:
    Pure.

Example:
    >>> from vakr.app.collector.problems import TroubleReport
    >>> report = TroubleReport("c1", 300_000_000, "healthy", building_us=0)
    >>> build_of(report, None, 300_000_000)
    BuildWait(since_us=0, age_s=300.0)
"""

from dataclasses import dataclass
from datetime import tzinfo

from vakr.app.collector.problems import TroubleReport
from vakr.domain.timestamps import from_epoch_us
from vakr.health.collector_check import STALE_S
from vakr.query.text import age_text, shown

LIMIT_S = 900.0
"""Longest build that is no trouble (E.73 #2)."""


@dataclass(frozen=True, slots=True)
class BuildWait:
    """A build that runs now. Immutable.

    Attributes:
        since_us: When it began (epoch microseconds, UTC).
        age_s: How long it has run.
    """

    since_us: int
    age_s: float

    @property
    def late(self) -> bool:
        """Say whether it takes too long.

        Args:
            None

        Returns:
            bool: True after ``LIMIT_S``.

        Raises:
            None
        """
        return self.age_s > LIMIT_S

    def excuses(self, waiting_s: float) -> bool:
        """Say whether the build explains that a result waits this long.

        A collector that systemd starts again and again begins a new build each time, so the
        age of the build alone would hide that nothing gets into the database.

        Args:
            waiting_s: Age of the oldest result in the spool.

        Returns:
            bool: False when either is over ``LIMIT_S``.

        Raises:
            None
        """
        return not self.late and waiting_s <= LIMIT_S

    def text(self, zone: tzinfo) -> str:
        """Name the build for a person.

        Args:
            zone: The master time zone (TIME-002).

        Returns:
            str: What runs, since when, and what goes on meanwhile.

        Raises:
            None
        """
        since = f"since {shown(from_epoch_us(self.since_us), zone)} ({age_text(self.age_s)}"
        what = "the collector builds the rows of the newest samples"
        if not self.late:
            return f"{what} {since}); polling goes on, and the results wait in the spool"
        return (f"{what} {since}, and {age_text(LIMIT_S)} is the limit); polling goes on, but no "
                "new result reaches a page; see `sudo journalctl -u vakr-collector`")  # fmt: skip


def build_of(
    report: TroubleReport | None, status_us: int | None, now_us: int
) -> BuildWait | None:  # fmt: skip
    """Find the build that runs now, if one does.

    Args:
        report: The collector's last ``trouble.json``.
        status_us: When the ingester last wrote ``status.json``. Its first cycle waits for the
            build, so a file from after the build's start says that the build has ended.
        now_us: Current time.

    Returns:
        BuildWait | None: The build; ``None`` also when the collector no longer reports.

    Raises:
        None
    """
    if report is None or report.building_us is None:
        return None
    if (now_us - report.taken_us) / 1e6 > STALE_S:
        return None
    if status_us is not None and status_us > report.building_us:
        return None
    return BuildWait(report.building_us, max(0.0, (now_us - report.building_us) / 1e6))
