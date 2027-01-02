"""Requests and shared evidence of the acceptance reports (E.35 windows and bounds).

``AcceptanceRequest`` carries a report's window and row limit and refuses
anything outside the E.35 bounds. ``evidence_of`` reads one collector's
health reports (its activity and spool fill level) and combines them with
what its spool folder says; ``notes_of`` states the limits of the
evidence that apply to a whole report. A note names a time in the
request's zone: the master time zone for text, UTC ISO 8601 for ``--json``
(ADR-039, TIME-004).

Dependencies:
    vakr.domain, vakr.ports.telemetry: Observations and the acceptance port.
    vakr.query.acceptance_evidence, acceptance_limits, snapshot.
    vakr.query.text: Times in the master time zone.

Safety:
    Read-only and bounded.

Example:
    >>> AcceptanceRequest().window.days
    7
"""

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta, tzinfo

from vakr.domain.catalog import Collector
from vakr.domain.enums import ObservationType
from vakr.domain.errors import ValidationError
from vakr.domain.ids import CollectorId
from vakr.domain.observations import CollectorHealthObservation
from vakr.domain.series import TimeWindow
from vakr.domain.timestamps import to_epoch_us
from vakr.ports.telemetry.acceptance import AcceptanceBackend
from vakr.query.acceptance_collector import CollectorEvidence
from vakr.query.acceptance_evidence import SpoolEvidence
from vakr.query.acceptance_limits import (
    BESIDE_WINDOW,
    DEFAULT_ROWS,
    MAX_HEALTH_REPORTS,
    MAX_LOSS_INCIDENTS,
    MAX_ROWS,
    MAX_WINDOW,
    MIN_WINDOW,
    SCHEDULE_DEFAULT,
    SETTLE,
    SPOOL_FULL_PCT,
)
from vakr.query.acceptance_subjects import as_time
from vakr.query.snapshot import pages
from vakr.query.text import shown

type SpoolReader = Callable[[CollectorId], SpoolEvidence]
"""Returns what one collector's spool folder on this node says (the CLI reads it)."""


@dataclass(frozen=True, slots=True)
class AcceptanceRequest:
    """What to judge.

    Attributes:
        window: How far back from ``now - SETTLE`` to look.
        limit: Rows to list per collector.
        collector: Only this collector (by name), or every collector.
        zone: The zone of times in the notes: the master time zone for text,
            ``None`` for UTC ISO 8601 in machine output.
    """

    window: timedelta = SCHEDULE_DEFAULT
    limit: int = DEFAULT_ROWS
    collector: str | None = None
    zone: tzinfo | None = None

    def __post_init__(self) -> None:
        """Validate the bounds (E.35).

        Args:
            None

        Returns:
            None

        Raises:
            ValidationError: If the window or limit is out of range.
        """
        if not MIN_WINDOW <= self.window <= MAX_WINDOW:
            raise ValidationError(f"the window must be from {MIN_WINDOW} to {MAX_WINDOW.days} "
                                  "days", field="window")  # fmt: skip
        if not 1 <= self.limit <= MAX_ROWS:
            raise ValidationError(f"the row limit must be from 1 to {MAX_ROWS}", field="limit")


def evidence_of(
    backend: AcceptanceBackend, collector: Collector, window: tuple[int, int],
    spool: SpoolEvidence, *, local: bool,
) -> CollectorEvidence:  # fmt: skip
    """Read one collector's health reports, with their workers and boots, and its spool.

    Args:
        backend: The telemetry backend.
        collector: The collector.
        window: ``(start_us, end_us)``.
        spool: What its spool folder says.
        local: Whether the collector is this node's.

    Returns:
        CollectorEvidence: The evidence.

    Raises:
        StorageError: If the store is unavailable.
    """
    tw = TimeWindow(as_time(window[0]) - BESIDE_WINDOW, as_time(window[1]) + SETTLE)
    reports, _cut = pages(lambda p: backend.query.read_raw(
        ObservationType.COLLECTOR_HEALTH, collector.id, tw, p, collector_id=collector.id),
        MAX_HEALTH_REPORTS)  # fmt: skip
    near = [r for r in reports if isinstance(r, CollectorHealthObservation)]
    health = [r for r in near if window[0] <= to_epoch_us(r.timestamp) < window[1]]
    before = [r.worker_id for r in near if to_epoch_us(r.timestamp) < window[0]]
    after = [r.worker_id for r in near if to_epoch_us(r.timestamp) >= window[1]]
    times = [to_epoch_us(r.timestamp) for r in health]
    full = [
        to_epoch_us(r.timestamp)
        for r in health
        if r.spool_used_pct is not None and r.spool_used_pct >= SPOOL_FULL_PCT
    ]
    kept = SpoolEvidence(spool.losses[-MAX_LOSS_INCIDENTS:], spool.waiting)
    workers, boots = [r.worker_id for r in health], [r.boot_id for r in health]
    return CollectorEvidence.build(times, full, kept, window=window, local=local, workers=workers,
                                   boots=boots,
                                   beside=(before[-1] if before else None,
                                           after[0] if after else None))  # fmt: skip


def notes_of(truncated: Sequence[str], frontier: datetime | None, end_us: int,
             zone: tzinfo | None = None) -> tuple[str, ...]:  # fmt: skip
    """Describe the limits of the evidence that apply to every collector.

    Args:
        truncated: Inventory lists cut short by a bound.
        frontier: The rollup frontier, or ``None``.
        end_us: Window end.
        zone: The master time zone for text; ``None`` writes UTC ISO 8601.

    Returns:
        tuple[str, ...]: Operator sentences.

    Raises:
        None
    """
    notes = [f"inventory read cut short: {t}" for t in truncated]
    if frontier is None:
        notes.append("no rollups yet: every sample in the window was read natively")
    elif to_epoch_us(frontier) < end_us - 6 * 3_600_000_000:
        when = frontier.isoformat() if zone is None else shown(frontier, zone)
        notes.append(f"rollups end at {when}; later samples were read natively")
    return tuple(notes)
