"""What ``vakr node status`` shows: role, primary, newest pull, conflicts, and resync (E.39).

One place reads every record a role change touches: the metadata pull
record (a peer), the partner's role as the newest observation pull saw it
(a primary), the role changes, a pending resync, and the newest resync
report. Nothing here contacts the partner. Times are in the master time
zone (ADR-039); the JSON document keeps the records' UTC times.

Dependencies:
    vakr.replication: The records and the two-primaries rule.
    vakr.query.text: Times in the master time zone.

Safety:
    Read-only. The output names URLs, positions, keys, and audit summaries,
    never a token or a column value.

Example:
    >>> from pathlib import Path
    >>> from datetime import UTC, datetime
    >>> lines, _ = node_status(InstallPaths.under(Path("/nonexistent")), NodeSettings(),
    ...                        datetime(2026, 10, 27, tzinfo=UTC), UTC)
    >>> lines[0]
    'role primary, position (none)'
"""

from dataclasses import asdict
from datetime import datetime, tzinfo
from typing import Any

from vakr.config.node import NodeSettings
from vakr.domain.plurals import counted
from vakr.paths import InstallPaths
from vakr.query.text import age_text, shown
from vakr.replication import role_record, status
from vakr.replication.conflict import conflict_at


def node_status(
    paths: InstallPaths, node: NodeSettings, now: datetime, zone: tzinfo
) -> tuple[list[str], dict]:
    """Describe this node's role and its records.

    Args:
        paths: The layout.
        node: This node's settings.
        now: Current time (UTC).
        zone: The master time zone, for the text.

    Returns:
        tuple: Text lines and the JSON document.

    Raises:
        None
    """
    state = paths.state_dir
    pull = status.read_status(state / status.FILE) if node.is_peer else None
    partner = role_record.read_json(state / role_record.PARTNER_FILE)
    changes = role_record.read_changes(state / role_record.ROLE_FILE)
    conflict = conflict_at(state, node, now, zone)
    critical = conflict.text if conflict and conflict.critical else None
    stale = conflict.text if conflict and not conflict.critical else None
    resync = role_record.read_json(state / role_record.RESYNC_FILE)
    report = role_record.read_json(state / role_record.REPORT_FILE)
    lines = [f"role {node.role}, position {node.position or '(none)'}"]
    lines += _primary_lines(node, pull, partner, now, zone)
    lines += [f"CRITICAL {critical}"] if critical else [f"WARNING {stale}"] if stale else []
    if changes:
        newest = changes[-1]
        forced = " (forced)" if newest.get("forced") else ""
        when, actor = shown(newest.get("at"), zone), newest.get("actor")
        lines.append(f"newest role change: {newest.get('action')} at {when} by {actor}{forced}")
    if resync:
        lines.append(f"resync pending since {shown(resync.get('at'), zone)}: the next successful "
                     f"pull from {resync.get('primary_url')} replaces this node's "
                     "metadata")  # fmt: skip
    lines += _report_lines(report, zone) if report else []
    data = {"role": node.role, "position": node.position, "primary_url": node.primary_url or None,
            "peer_url": node.peer_url or None,
            "metadata_pull": None if pull is None else asdict(pull),
            "partner": partner, "two_primaries": critical, "stale_primary": stale,
            "role_changes": changes,
            "resync_pending": resync, "resync_report": report}  # fmt: skip
    return lines, data


def _primary_lines(node: NodeSettings, pull: status.PullStatus | None,
                   partner: dict[str, Any] | None, now: datetime,
                   zone: tzinfo) -> list[str]:  # fmt: skip
    """Name the primary and the newest pull, or the partner of a primary.

    Args:
        node: This node's settings.
        pull: The metadata pull record (a peer).
        partner: What the partner's observation state said last.
        now: Current time.
        zone: The master time zone.

    Returns:
        list[str]: The lines.

    Raises:
        None
    """
    if node.is_peer:
        where = f" ({pull.primary_position})" if pull and pull.primary_position else ""
        age = None if pull is None else pull.success_age_s(now)
        newest = "none has succeeded" if age is None or pull is None else \
            f"{shown(pull.last_success_at, zone)} ({age_text(age)} ago)"  # fmt: skip
        failed = f"; newest attempt failed: {pull.last_error}" if pull and pull.last_error else ""
        return [f"primary {node.primary_url}{where}", f"newest metadata pull: {newest}{failed}"]
    lines = ["primary: this node"]
    if node.peer_url:
        role = partner.get("role") if partner else None
        seen = (
            f", as of {shown(partner.get('seen_at'), zone)}"
            if partner and partner.get("seen_at")
            else ""
        )
        lines.append(f"partner {node.peer_url}: {role or 'role not seen yet'}{seen}")
    return lines


def _report_lines(report: dict[str, Any], zone: tzinfo) -> list[str]:
    """Summarise the newest resync report.

    Args:
        report: ``resync-report.json``.
        zone: The master time zone.

    Returns:
        list[str]: The lines: totals, the backup, and the first discarded rows and edits.

    Raises:
        None
    """
    lines = [f"resynced at {shown(report.get('at'), zone)} from {report.get('primary_url')}: "
             f"{counted(report.get('discarded_total', 0), 'local row')} discarded, "
             f"{counted(report.get('edits_total', 0), 'metadata edit')} here since "
             f"{shown(report.get('fork_at'), zone, 'an unknown fork point')}; backup "
             f"{report.get('backup') or 'not needed'}"]  # fmt: skip
    rows, edits = _list(report, "discarded"), _list(report, "edits")
    lines += [f"  discarded {r.get('change')} {r.get('table')} {r.get('label') or r.get('key')}"
              for r in rows[:20] if isinstance(r, dict)]  # fmt: skip
    lines += [f"  edit {shown(e.get('at'), zone)} {e.get('actor')} {e.get('action')}: "
              f"{e.get('summary')}" for e in edits[:20] if isinstance(e, dict)]  # fmt: skip
    if len(rows) > 20 or len(edits) > 20:
        lines.append("  ... the whole list: vakr node status --json")
    return lines


def _list(report: dict[str, Any], key: str) -> list[Any]:
    """Return one list of the report, or an empty one.

    Args:
        report: The report.
        key: ``discarded`` or ``edits``.

    Returns:
        list: The entries.

    Raises:
        None
    """
    found = report.get(key)
    return found if isinstance(found, list) else []
