"""Storage and collector health for the header of every view (13.2, TUI-009, MPOS-006).

Dependencies:
    vakr.query.evidence: How a collector's own report is judged.
    vakr.query.snapshot: The reports that were read.

Safety:
    Read-only. A failure to read replication health never costs the view.

Example:
    >>> OK.text
    'ok'
"""

from collections.abc import Callable, Sequence
from datetime import datetime

from vakr.domain.catalog import Collector
from vakr.query.evidence import collector_state
from vakr.query.settings import QuerySettings
from vakr.query.snapshot import TelemetrySnapshot
from vakr.query.text import age_text, percent
from vakr.query.views import CollectorHealthView, HealthView, Reading, missing

OK = Reading("ok", "ok")


def health_view(
    collectors: Sequence[Collector], snap: TelemetrySnapshot, now: datetime,
    settings: QuerySettings, replication: Callable[[], Reading | None] | None,
) -> HealthView:  # fmt: skip
    """Summarise storage and collector health for the header (13.2, TUI-009).

    Args:
        collectors: The collectors.
        snap: Telemetry snapshot.
        now: Reference time (UTC).
        settings: The freshness rule and the default interval.
        replication: Reads replication health; ``None`` shows none.

    Returns:
        HealthView: Metadata, telemetry, and per-collector health.

    Raises:
        None
    """
    if snap.available:
        telemetry = OK
    else:
        telemetry = Reading(f"unavailable: {snap.detail}", "unavailable", snap.detail)
    found = tuple(_collector(c, snap, now, settings) for c in collectors)
    return HealthView(OK, telemetry, found, _replication(replication))


def _collector(
    c: Collector, snap: TelemetrySnapshot, now: datetime, settings: QuerySettings
) -> CollectorHealthView:
    """Judge one collector's latest report.

    Args:
        c: The collector.
        snap: Telemetry snapshot.
        now: Reference time (UTC).
        settings: The freshness rule and the default interval.

    Returns:
        CollectorHealthView: Its state, age, and spool fill.

    Raises:
        None
    """
    report = snap.health.get(c.id)
    judged = collector_state(report, now, settings)
    if report is None or judged is None:
        none = missing("no health report yet")
        return CollectorHealthView(c.id, c.position, none, none, none)
    age_s = (now - report.timestamp).total_seconds()
    pct = report.spool_used_pct
    spool = Reading(percent(pct), pct) if pct is not None else missing("not reported")
    return CollectorHealthView(
        c.id,
        c.position,
        Reading(judged.value, judged.value),
        Reading(age_text(age_s), age_s),
        spool,
    )


def _replication(read: Callable[[], Reading | None] | None) -> Reading | None:
    """Read replication health; a failure to read it never costs the view.

    Args:
        read: The reader, if there is one.

    Returns:
        Reading | None: The reading, or ``None`` without a reader or partner.

    Raises:
        None
    """
    if read is None:
        return None
    try:
        return read()
    except Exception:  # noqa: BLE001 - a status-file problem must not hide the devices
        return missing("replication status unreadable")
