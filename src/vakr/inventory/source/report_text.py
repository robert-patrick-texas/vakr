"""A report to hirdir as text and as JSON (META-023, blueprint E.43).

Dependencies:
    vakr.inventory.source.report, send: The rows, and what hirdir did with them.

Safety:
    Pure. The texts of hirdir's were made safe for a terminal when they were read.

Example:
    >>> report_lines(Delivered())
    ['nothing to report: vakr has no device that the last bundle gives it']
"""

from collections import Counter
from collections.abc import Callable, Mapping, Sequence
from datetime import datetime
from typing import Any

from vakr.domain.plurals import counted
from vakr.inventory.source.render import plain
from vakr.inventory.source.report import DEGRADED, ONLINE, UNREACHABLE, ReportFile
from vakr.inventory.source.send import Delivered

NOTHING = "nothing to report: vakr has no device that the last bundle gives it"
NO_STATUS = "no status"
"""A device that is stopped, in maintenance, or has no fresh reading."""
NO_OWN_STATE = "vakr's own states are left out: hirdir takes them from format 1.1.0"
"""Why no row gives vakr's own state (E.45 #13)."""


def _counts(files: tuple[ReportFile, ...]) -> dict[str, int]:
    """Count the devices of a report by what vakr says of them.

    Args:
        files: The files.

    Returns:
        dict[str, int]: By hirdir's word, the good ones first; those without any last.

    Raises:
        None
    """
    found = Counter(row.status or NO_STATUS for file in files for row in file.rows)
    return {name: found[name] for name in (ONLINE, DEGRADED, UNREACHABLE, NO_STATUS)
            if found[name]}  # fmt: skip


def report_lines(done: Delivered) -> list[str]:
    """Say what hirdir took.

    Args:
        done: The report.

    Returns:
        list[str]: The counts, then what is out of the ordinary.

    Raises:
        None
    """
    if not done.files:
        return [NOTHING]
    said = ", ".join(f"{n} {status}" for status, n in _counts(done.files).items())
    lines = [f"reported {counted(done.rows, 'device')} to hirdir: {said}" if done.error is None else
             f"reported {counted(done.rows, 'device')} to hirdir, and not the others"]  # fmt: skip
    lines += unread_lines(done.unread)
    if done.refused:
        lines.append(f"hirdir did not take {done.refused} of them:")
        lines += [f"  {text}" for text in done.first]
        if (more := done.refused - len(done.first)) > 0:
            lines.append(f"  and {more} more")
    if later := sum(one.later for one in done.taken):
        lines.append(f"{later} changed in hirdir meanwhile; the next report has them again")
    if gone := sum(one.gone for one in done.taken):
        lines.append(f"hirdir marks {counted(gone, 'device')} as no longer reported by vakr")
    return lines


def unread_lines(why: str | None) -> list[str]:
    """Say why no device has a status, where vakr can't read what it saw.

    Args:
        why: The reason, if there is one.

    Returns:
        list[str]: One line, or none.

    Raises:
        None
    """
    return [f"no device has a status, because of vakr's own storage: {why}"] if why else []


def row_lines(files: tuple[ReportFile, ...], unread: str | None,
              when: Callable[[datetime], str]) -> list[str]:  # fmt: skip
    """Show a report that is not sent.

    Args:
        files: The files.
        unread: Why vakr can't read what it saw, if so.
        when: Writes a time in the master time zone (TIME-002).

    Returns:
        list[str]: A line for each device, then why no state is shown, if none is.

    Raises:
        None
    """
    rows = [row for file in files for row in file.rows]
    if not rows:
        return [NOTHING]
    lines = [f"the report would have {counted(len(rows), 'device')}; nothing was sent",
             *unread_lines(unread)]  # fmt: skip
    for row in rows:
        seen = f", seen {when(row.observed_at)}" if row.status and row.observed_at else ""
        own = f"; state {row.own.value}" if row.own else ""
        lines.append(plain(f"  {row.name}: {row.status or NO_STATUS}{seen}{own}"
                           f"{_hardware(row.seen)}"))  # fmt: skip
    return lines + ([NO_OWN_STATE] if all(row.own is None for row in rows) else [])


def _hardware(seen: Mapping[str, Any]) -> str:
    """Say in short what a row gives of the hardware that vakr saw (P-336).

    Args:
        seen: The row's columns of what was seen.

    Returns:
        str: Such as ``; seen C9300-48P FOC0000A101`` or ``; seen 3 members``; empty for none.

    Raises:
        None
    """
    if members := seen.get("observed_members"):
        return f"; seen {counted(len(members), 'member')}"
    found = [seen[name] for name in ("observed_pid", "observed_serial_number") if name in seen]
    return f"; seen {' '.join(found)}" if found else ""


def difference_lines(notes: Sequence[Mapping[str, str]]) -> list[str]:
    """Show where hirdir's model or vendor is not the one that vakr recognizes (E.49 #6).

    Args:
        notes: The differences (``report_hardware.model_notes``).

    Returns:
        list[str]: A line for each, such as ``core1: model differs: hirdir A (A-1), vakr B (B-1)``.

    Raises:
        None
    """
    return [plain(f"  {n['device']}: {n['field']} differs: hirdir {n['declared']}, "
                  f"vakr {n['observed']}") for n in notes]  # fmt: skip


def report_dict(done: Delivered) -> dict[str, Any]:
    """Say how a report went as JSON.

    Args:
        done: The report.

    Returns:
        dict[str, Any]: The counts, the refused rows, and the error, if any.

    Raises:
        None
    """
    return {
        "sent": done.error is None, "error": done.error, "unread": done.unread,
        "devices": _counts(done.files),
        "refused": done.refused, "refused_first": list(done.first),
        "changed_meanwhile": sum(one.later for one in done.taken),
        "marked_not_reported": sum(one.gone for one in done.taken),
    }  # fmt: skip
