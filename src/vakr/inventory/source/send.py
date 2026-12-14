"""Send a report to hirdir, as imports of what a system reports (META-023, blueprint E.43 #30, #32).

hirdir first previews a file, then applies it, both as work of its own that vakr
waits for. A row that hirdir refuses is left out, and the others are applied.
What hirdir did not take is read back, so that a person can put it right.

Dependencies:
    vakr.inventory.source.exchange: The requests, their time limit and their errors.

Safety:
    hirdir changes nothing but what it has of vakr: the mode ``update`` makes no record.

Example:
    >>> send_file(Exchange(address, token, egress), file, "vakr").refused  # doctest: +SKIP
    0
"""

import json
from dataclasses import dataclass
from typing import Any
from urllib.parse import urlencode
from uuid import UUID

from vakr.inventory.source.exchange import Exchange, ReportError, strange
from vakr.inventory.source.kept import MAX_REFUSED
from vakr.inventory.source.report import GROUPS, ITEMS, ReportFile

_ENDED_BADLY = frozenset({"failed", "stopped"})
_NAMES = {ITEMS: "items", GROUPS: "stacks and clusters"}


@dataclass(frozen=True, slots=True)
class Taken:
    """What hirdir did with one file.

    Attributes:
        rows: How many rows the file had.
        refused: How many of them hirdir refused, or found no record for.
        first: The first of those, each with its name in vakr and the reason.
        later: How many it left out because their records were being changed; the next report
            has them again.
        gone: How many devices it marked as no longer reported.
    """

    rows: int
    refused: int = 0
    first: tuple[str, ...] = ()
    later: int = 0
    gone: int = 0


@dataclass(frozen=True, slots=True)
class Delivered:
    """How a report went.

    Attributes:
        files: What was to be sent.
        taken: What hirdir did with each file that it took.
        error: Why a file was not taken, or nothing was sent; ``None`` when all went well.
        unread: Why vakr can't read what it saw, so that no row has a status.
    """

    files: tuple[ReportFile, ...] = ()
    taken: tuple[Taken, ...] = ()
    error: str | None = None
    unread: str | None = None

    @property
    def rows(self) -> int:
        """How many rows hirdir was given, also those that it refused.

        Args:
            None

        Returns:
            int: The rows of every file that it took.

        Raises:
            None
        """
        return sum(one.rows for one in self.taken)

    @property
    def refused(self) -> int:
        """How many rows hirdir refused, or found no record for.

        Args:
            None

        Returns:
            int: The rows of every file.

        Raises:
            None
        """
        return sum(one.refused for one in self.taken)

    @property
    def first(self) -> tuple[str, ...]:
        """The first of the refused rows, each with its name in vakr and the reason.

        Args:
            None

        Returns:
            tuple[str, ...]: At most ``MAX_REFUSED``.

        Raises:
            None
        """
        return tuple(text for one in self.taken for text in one.first)[:MAX_REFUSED]


@dataclass(frozen=True, slots=True)
class _Job:
    """hirdir's work on one file.

    Attributes:
        hid: Its key.
        status: Such as ``previewed`` or ``applied``.
        stale: Rows whose record changed between the preview and the apply.
        not_reported: Devices that the file does not name any more.
        failure: Why it ended badly, if it did.
    """

    hid: str
    status: str
    stale: int
    not_reported: int
    failure: str


def send_report(hirdir: Exchange, files: tuple[ReportFile, ...], system: str) -> Delivered:
    """Send every file. One that fails doesn't hold the other back.

    Args:
        hirdir: The exchange with it.
        files: The files.
        system: The short name that vakr has in hirdir.

    Returns:
        Delivered: What hirdir took, and why it did not take the rest.

    Raises:
        None
    """
    taken, failed = [], {}
    for file in files:
        try:
            taken.append(send_file(hirdir, file, system))
        except ReportError as exc:
            failed[_NAMES[file.entity]] = str(exc)
    if len(failed) == len(files) and len(set(failed.values())) == 1:
        error = next(iter(failed.values()))
    else:
        error = "; ".join(f"{name}: {why}" for name, why in failed.items())
    return Delivered(files, tuple(taken), error or None)


def send_file(hirdir: Exchange, file: ReportFile, system: str) -> Taken:
    """Have hirdir take one file.

    Args:
        hirdir: The exchange with it.
        file: The file.
        system: The short name that vakr has in hirdir.

    Returns:
        Taken: What hirdir did with it.

    Raises:
        ReportError: If hirdir can't be reached, refuses the file, or takes too long.
    """
    hirdir.begin()
    query = urlencode({"system": system, "complete": "true"})
    answer = hirdir.ask("POST", f"/preview?{query}", json.dumps(file.envelope).encode())
    job = _job(answer.get("job") if isinstance(answer, dict) else None)
    job = _wait(hirdir, job, "previewed")
    job = _job(hirdir.ask("POST", f"/{job.hid}/apply?skip_rejected=true"))
    job = _wait(hirdir, job, "applied")
    refused, first = 0, []
    for outcome in ("rejected", "unmatched"):
        count, named = _left_out(hirdir, job.hid, outcome, file)
        refused, first = refused + count, first + named
    return Taken(len(file.rows), refused, tuple(first[:MAX_REFUSED]), job.stale, job.not_reported)


def _wait(hirdir: Exchange, job: _Job, status: str) -> _Job:
    """Wait until hirdir's work has come to a status.

    Args:
        hirdir: The exchange.
        job: The work as hirdir said last.
        status: ``previewed`` or ``applied``.

    Returns:
        _Job: The work at that status.

    Raises:
        ReportError: If it ended badly, or takes too long.
    """
    while job.status != status:
        if job.status in _ENDED_BADLY:
            raise ReportError(f"hirdir gave up on the report: {hirdir.safe(job.failure)}")
        hirdir.pause()
        job = _job(hirdir.ask("GET", f"/{job.hid}"))
    return job


def _left_out(hirdir: Exchange, hid: str, outcome: str, file: ReportFile) -> tuple[int, list[str]]:
    """Read the rows that hirdir did not take.

    Args:
        hirdir: The exchange.
        hid: The key of its work.
        outcome: ``rejected``, or ``unmatched`` where it found no record.
        file: The file, for the names.

    Returns:
        tuple[int, list[str]]: How many, and the first of them as texts.

    Raises:
        ReportError: If the answer can't be had or read.
    """
    query = urlencode({"applied_outcome": outcome, "limit": MAX_REFUSED})
    page = hirdir.ask("GET", f"/{hid}/rows?{query}")
    try:
        return _count(page["total"]), [hirdir.safe(_row_text(row, file)) for row in page["items"]]
    except KeyError, IndexError, TypeError, ValueError:
        raise strange() from None


def _row_text(row: dict[str, Any], file: ReportFile) -> str:
    """Name a row that hirdir did not take, and say why.

    Args:
        row: The row, as hirdir says it.
        file: The file, for the names.

    Returns:
        str: Such as ``edge1: the item is retired``.

    Raises:
        KeyError, IndexError, TypeError: If the answer is not as hirdir writes it.
    """
    said = [reason["message"] for reason in row["applied_reasons"] or row["reasons"]]
    why = "; ".join(said or row["notes"]) or "hirdir has no such record"
    return f"{file.rows[row['row'] - 1].name}: {why}"


def _count(value: Any) -> int:
    """Read a number of rows.

    Args:
        value: The value.

    Returns:
        int: The number.

    Raises:
        ValueError: If it is none.
    """
    if not isinstance(value, int) or value < 0:
        raise ValueError("no number of rows")
    return value


def _job(found: Any) -> _Job:
    """Read what hirdir says of its work.

    Args:
        found: The JSON object.

    Returns:
        _Job: The parts that vakr needs.

    Raises:
        ReportError: If it is not as hirdir writes it.
    """
    try:
        return _Job(str(UUID(found["hid"])), str(found["status"]), _count(found["stale"]),
                    _count(found["not_reported"]), str(found.get("failure") or "no reason given"),
                    )  # fmt: skip
    except AttributeError, KeyError, TypeError, ValueError:
        raise strange() from None
