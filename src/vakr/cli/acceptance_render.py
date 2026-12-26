"""Text output of ``vakr acceptance schedule|gaps|coverage`` (MVP-ACC-01, -02, -10).

Each report prints its window, one block per collector with the measured
figures and every check, and ends with one line an operator can grep:
``RESULT MVP-ACC-01: PASS`` (or ``FAIL`` or ``INCOMPLETE``). Unexplained gaps
are listed first and marked ``!`` so they stand out. Times are in the
master time zone (ADR-039); ``--json`` keeps UTC. Days are UTC days, as the
judges count them.

Dependencies:
    vakr.query.acceptance_views, acceptance_coverage_views: The views.
    vakr.query.text: Times in the master time zone.

Safety:
    Prints names, counts, and times only.

Example:
    >>> from datetime import UTC, datetime
    >>> from vakr.query.acceptance_views import AcceptanceReport, Verdict
    >>> t = datetime(2026, 10, 1, tzinfo=UTC)
    >>> render(AcceptanceReport("gaps", "MVP-ACC-10", t, t, t, (), Verdict.INCOMPLETE), UTC)[-1]
    'RESULT MVP-ACC-10: INCOMPLETE'
"""

from datetime import tzinfo

from vakr.domain.plurals import counted
from vakr.query.acceptance_coverage_views import CollectorCoverage
from vakr.query.acceptance_views import (
    AcceptanceReport,
    Check,
    CollectorGaps,
    CollectorSchedule,
)
from vakr.query.text import shown


def _checks(checks: tuple[Check, ...]) -> list[str]:
    """Render checks, one per line.

    Args:
        checks: The checks.

    Returns:
        list[str]: Lines.

    Raises:
        None
    """
    return [f"  [{c.verdict.value.upper():10}] {c.name}: {c.detail}" for c in checks]


def _schedule(c: CollectorSchedule, zone: tzinfo) -> list[str]:
    """Render one collector's MVP-ACC-01 section.

    Args:
        c: The section.
        zone: The master time zone.

    Returns:
        list[str]: Lines.

    Raises:
        None
    """
    share = "—" if c.on_time_share is None else f"{c.on_time_share:.4%}"
    lines = [
        f"collector {c.collector}: {counted(c.devices, 'device')}, "
        f"{counted(c.records, 'poll record')}, {counted(c.counted, 'slot')} counted, "
        f"on time {share}",
        f"  start offset p50 {c.offset_p50_ms} ms, |p99| {c.offset_p99_ms} ms, "
        f"max {c.offset_max_ms} ms; excluded {c.excluded or 'none'}; "
        f"slots without a record {c.slots_without_record}",
        f"  intervals {c.intervals}; drift slopes: offset {c.offset_slope_ms_per_day} "
        f"ms/day, phase {c.phase_slope_ms_per_day} ms/day",
    ]  # fmt: skip
    lines += [f"  UTC day {d.day}: {counted(d.polls, 'poll')}, "
              f"median offset {d.median_offset_ms} ms, median phase {d.median_phase_ms} ms"
              for d in c.days]  # fmt: skip
    lines += [f"  overlap {o.device} at {shown(o.scheduled_at, zone)}: {o.overlap_ms} ms"
              for o in c.overlap_rows]  # fmt: skip
    return lines + _checks(c.checks)


def _gaps(c: CollectorGaps, zone: tzinfo) -> list[str]:
    """Render one collector's MVP-ACC-10 section.

    Args:
        c: The section.
        zone: The master time zone.

    Returns:
        list[str]: Lines.

    Raises:
        None
    """
    lines = [f"collector {c.collector}: {counted(c.devices, 'device')}, "
             f"{counted(c.interfaces, 'interface')}, {counted(c.rows_total, 'gap row')}, "
             f"{c.unexplained} unexplained"]  # fmt: skip
    lines += [f"  subject-slots by cause: {c.by_cause or 'none'}"]
    lines += [f"  note: {n}" for n in c.notes]
    for r in c.rows:
        mark = " " if r.explained else "!"
        who = r.device if not r.subjects else f"{r.device} {', '.join(r.subjects[:5])}" + (
            f" (+{len(r.subjects) - 5})" if len(r.subjects) > 5 else "")  # fmt: skip
        lines.append(f" {mark} {r.kind:9} {who}: {shown(r.start, zone)} → {shown(r.end, zone)} "
                     f"({counted(r.slots, 'slot')}) {r.cause}: {r.detail}")  # fmt: skip
    if len(c.rows) < c.rows_total:
        rest = counted(c.rows_total - len(c.rows), "more row")
        lines.append(f"  … {rest} (raise --limit or use --json)")
    return lines + _checks(c.checks)


def _coverage(c: CollectorCoverage, zone: tzinfo) -> list[str]:
    """Render one collector's MVP-ACC-02 section.

    Args:
        c: The section.
        zone: The master time zone.

    Returns:
        list[str]: Lines.

    Raises:
        None
    """
    lines = [f"collector {c.collector}: {counted(c.interfaces, 'monitored interface')}; "
             f"{counted(c.reloads, 'reload')}, {counted(c.discontinuities, 'discontinuity')}, "
             f"{counted(c.spikes, 'spike')}, "
             f"{counted(c.over_capacity, 'other over-capacity sample')}"]  # fmt: skip
    lines += [f"  note: {n}" for n in c.notes]
    lines += [f"  {r.range:>4} {r.family:8} data {r.data}, gap {r.gap}, pending {r.pending}, "
              f"missing {r.missing}" for r in c.ranges]  # fmt: skip
    for row in c.rows:
        parts = [f"missing {' '.join(row.missing)}" if row.missing else "",
                 f"gap {' '.join(row.gaps)}" if row.gaps else "",
                 f"pending {' '.join(row.pending)}" if row.pending else ""]  # fmt: skip
        mark = "!" if row.missing else " "
        lines.append(f" {mark} {row.device} {row.interface}: {'; '.join(p for p in parts if p)}")
    for e in c.events:
        mark = "!" if e.spikes else " "
        lines.append(f" {mark} {e.kind} {e.device} {e.interface} at {shown(e.at, zone)}: "
                     f"{e.resets} reset, {counted(e.spikes, 'spike')}; {e.detail}")  # fmt: skip
    return lines + _checks(c.checks)


def render(report: AcceptanceReport, zone: tzinfo) -> list[str]:
    """Render a report as text lines, ending with the ``RESULT`` line.

    Args:
        report: The report.
        zone: The master time zone.

    Returns:
        list[str]: Lines.

    Raises:
        None
    """
    lines = [f"vakr acceptance {report.report} ({report.criterion}): "
             f"{shown(report.window_start, zone)} → {shown(report.window_end, zone)}"]  # fmt: skip
    for section in report.collectors:
        if isinstance(section, CollectorSchedule):
            lines += _schedule(section, zone)
        elif isinstance(section, CollectorGaps):
            lines += _gaps(section, zone)
        elif isinstance(section, CollectorCoverage):
            lines += _coverage(section, zone)
    if not report.collectors:
        lines.append("no collectors to judge")
    lines.append(f"RESULT {report.criterion}: {report.verdict.value.upper()}")
    return lines
