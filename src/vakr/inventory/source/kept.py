"""What a node keeps of its inventory source: the last good bundle, and how it went (E.43).

``/var/lib/vakr/inventory/hirdir.json`` is the bundle that ``vakr inventory
plan`` and ``apply`` work on, so that what a person read is what is applied,
also while hirdir is down. ``source.json`` beside it says when the last pull,
the last apply and the last report were, why one failed, why the timer applied
nothing, and which devices hirdir did not take from the report. Both are the
node's own: a peer that is promoted starts without them.

Dependencies:
    vakr.inventory.source.files: Files replaced whole, by one command at a time.

Safety:
    The files hold names and addresses, never a token. They are 0640, for the
    ``vakr`` user and group.

Example:
    >>> read_record(Path("/nonexistent"))
    SourceRecord(tried_at=None, pulled_at=None, error=None, applied_at=None, applied_by=None, \
applied_from=None, planned_from=None, held=None, waiting=0, fresh=(), \
reported_at=None, report_error=None, reported=0, refused=0, refused_first=(), \
run=None)
"""

import json
from collections.abc import Callable
from dataclasses import asdict, dataclass, replace
from datetime import UTC, datetime
from pathlib import Path
from typing import TypeGuard

from vakr.inventory.source.bundle import MAX_BUNDLE_BYTES
from vakr.inventory.source.files import FOLDER, locked, write_whole

BUNDLE_FILE = "hirdir.json"
RECORD_FILE = "source.json"
_MAX_RECORD_BYTES = 64 * 1024
_MAX_ERROR = 500  # characters
MAX_FRESH = 1_000
"""Records that a person called new and that no apply has added yet (E.43)."""
MAX_REFUSED = 5
"""Rows of a report that hirdir did not take and that are named (E.43 #32)."""


@dataclass(frozen=True, slots=True)
class SourceRecord:
    """How the last pull, the last apply and the last report went.

    Attributes:
        tried_at: When the last pull was (UTC, ISO 8601).
        pulled_at: When the last good one was.
        error: Why the last pull failed; ``None`` after a good one.
        applied_at: When a person, or the timer, applied a bundle last.
        applied_by: Who.
        applied_from: When hirdir wrote the bundle that was applied last.
        planned_from: When hirdir wrote the bundle that a person planned last.
        held: Why the timer left its plan to a person; ``None`` when it did not (E.43 #14).
        waiting: How many records waited then.
        fresh: The keys in hirdir of the records that a person called new (E.43 #10).
        reported_at: When the last good report was, also one that had no device.
        report_error: Why the last report failed; ``None`` after a good one.
        reported: How many devices the last good report had.
        refused: How many rows of the last report hirdir did not take (E.43 #32).
        refused_first: The first of those, each with hirdir's reason.
        run: systemd's ID of the last hourly run that failed and could put its reason here.
    """

    tried_at: str | None = None
    pulled_at: str | None = None
    error: str | None = None
    applied_at: str | None = None
    applied_by: str | None = None
    applied_from: str | None = None
    planned_from: str | None = None
    held: str | None = None
    waiting: int = 0
    fresh: tuple[str, ...] = ()
    reported_at: str | None = None
    report_error: str | None = None
    reported: int = 0
    refused: int = 0
    refused_first: tuple[str, ...] = ()
    run: str | None = None


def stamp(moment: datetime) -> str:
    """Write a moment for the record.

    Args:
        moment: The moment, aware.

    Returns:
        str: ISO 8601 in UTC, with every digit it has, so that two bundles can be compared.

    Raises:
        None
    """
    return moment.astimezone(UTC).isoformat()


def read_record(state_dir: Path) -> SourceRecord:
    """Read the record.

    Args:
        state_dir: The state directory.

    Returns:
        SourceRecord: The record; an empty one when there is none or it is damaged.

    Raises:
        None
    """
    try:
        with (state_dir / FOLDER / RECORD_FILE).open("rb") as handle:
            found = json.loads(handle.read(_MAX_RECORD_BYTES))
    except OSError, ValueError, RecursionError:
        return SourceRecord()
    if not isinstance(found, dict):
        return SourceRecord()
    texts = {name: value for name in ("error", "applied_by", "held", "report_error", "run")
             if isinstance(value := found.get(name), str)}  # fmt: skip
    texts |= {name: value for name in ("tried_at", "pulled_at", "applied_at", "applied_from",
                                       "planned_from", "reported_at")
              if _is_moment(value := found.get(name))}  # fmt: skip
    counts = {name: value for name in ("waiting", "reported", "refused")
              if isinstance(value := found.get(name), int) and value >= 0}  # fmt: skip
    return SourceRecord(**texts, **counts, fresh=_texts(found.get("fresh"), MAX_FRESH),
                        refused_first=_texts(found.get("refused_first"), MAX_REFUSED))  # fmt: skip


def _texts(value: object, most: int) -> tuple[str, ...]:
    """Read a list of texts of the record.

    Args:
        value: The value.
        most: Most texts kept.

    Returns:
        tuple[str, ...]: The texts; none when it is no list.

    Raises:
        None
    """
    texts = [text for text in value if isinstance(text, str)] if isinstance(value, list) else []
    return tuple(texts[:most])


def _is_moment(value: object) -> TypeGuard[str]:
    """Tell whether a value of the record is a moment that can be compared.

    Args:
        value: The value.

    Returns:
        TypeGuard[str]: Whether it is ISO 8601 text with an offset.

    Raises:
        None
    """
    try:
        return isinstance(value, str) and datetime.fromisoformat(value).tzinfo is not None
    except ValueError:
        return False


def keep_record(state_dir: Path, **changes: str | int | tuple[str, ...] | None) -> SourceRecord:
    """Change some fields of the record.

    Args:
        state_dir: The state directory.
        **changes: The fields and their new values.

    Returns:
        SourceRecord: The record as it is now.

    Raises:
        OSError: If the file can't be written.
    """
    for name in ("error", "held", "report_error"):
        if isinstance(why := changes.get(name), str):
            changes[name] = " ".join(why.split())[:_MAX_ERROR]  # a health check is one line
    with locked(state_dir):  # a pull and an apply may both change it
        record = replace(read_record(state_dir), **changes)
        _write_record(state_dir, record)
    return record


def keep_fresh(state_dir: Path, change: Callable[[frozenset[str]], frozenset[str]]) -> None:
    """Change which records of hirdir's a person called new (E.43 #10).

    Args:
        state_dir: The state directory.
        change: Takes the keys that are kept, and returns those to keep from now on.

    Returns:
        None

    Raises:
        ValueError: If there are too many.
        OSError: If the file can't be written.
    """
    with locked(state_dir):  # two commands at a time would lose an answer
        record = read_record(state_dir)
        fresh = change(frozenset(record.fresh))
        if len(fresh) > MAX_FRESH:
            raise ValueError(f"{MAX_FRESH} new records wait already; run `vakr inventory apply` "
                             "first")  # fmt: skip
        _write_record(state_dir, replace(record, fresh=tuple(sorted(fresh))))


def _write_record(state_dir: Path, record: SourceRecord) -> None:
    """Write the record, under the lock.

    Args:
        state_dir: The state directory.
        record: The record.

    Returns:
        None

    Raises:
        OSError: If the file can't be written.
    """
    write_whole(state_dir / FOLDER / RECORD_FILE,
                json.dumps(asdict(record), sort_keys=True).encode())  # fmt: skip


def keep_bundle(state_dir: Path, data: bytes) -> None:
    """Keep a good bundle in place of the one before.

    Args:
        state_dir: The state directory.
        data: The bundle, checked.

    Returns:
        None

    Raises:
        OSError: If the file can't be written.
    """
    with locked(state_dir):
        write_whole(state_dir / FOLDER / BUNDLE_FILE, data)


def kept_bundle(state_dir: Path) -> bytes | None:
    """Return the last good bundle.

    Args:
        state_dir: The state directory.

    Returns:
        bytes | None: Its text; ``None`` before the first good pull.

    Raises:
        OSError: If the file is there and can't be read.
    """
    try:
        with (state_dir / FOLDER / BUNDLE_FILE).open("rb") as handle:
            return handle.read(MAX_BUNDLE_BYTES + 1)
    except FileNotFoundError:
        return None
