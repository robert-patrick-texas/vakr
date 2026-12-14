"""What a node keeps of its inventory source: the last good bundle, and how it went (E.43).

``/var/lib/vakr/inventory/hirdir.json`` is the bundle that ``vakr inventory
plan`` and ``apply`` work on, so that what a person read is what is applied,
also while hirdir is down. ``source.json`` beside it says when the last pull
and the last apply were, why the last pull failed, and why the timer applied
nothing. Both are the node's own: a peer that is promoted starts without them.

Dependencies:
    json, os: Files replaced whole: a temporary file, fsync, rename.

Safety:
    The files hold names and addresses, never a token. They are 0640, for the
    ``vakr`` user and group.

Example:
    >>> read_record(Path("/nonexistent"))
    SourceRecord(tried_at=None, pulled_at=None, error=None, applied_at=None, applied_by=None, \
applied_from=None, planned_from=None, held=None, waiting=0, fresh=())
"""

import fcntl
import json
import os
from collections.abc import Callable, Generator
from contextlib import ExitStack, contextmanager
from dataclasses import asdict, dataclass, replace
from datetime import UTC, datetime
from pathlib import Path
from typing import TypeGuard

from vakr.inventory.source.bundle import MAX_BUNDLE_BYTES

FOLDER = "inventory"
"""Under the state directory, ``/var/lib/vakr``."""
BUNDLE_FILE = "hirdir.json"
RECORD_FILE = "source.json"
LOCK_FILE = ".lock"
APPLY_LOCK_FILE = ".apply.lock"
_MAX_RECORD_BYTES = 64 * 1024
_MAX_ERROR = 500  # characters
MAX_FRESH = 1_000
"""Records that a person called new and that no apply has added yet (E.43)."""


@dataclass(frozen=True, slots=True)
class SourceRecord:
    """How the last pull and the last apply went.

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
    texts = {name: value for name in ("error", "applied_by", "held")
             if isinstance(value := found.get(name), str)}  # fmt: skip
    texts |= {name: value for name in ("tried_at", "pulled_at", "applied_at", "applied_from",
                                       "planned_from")
              if _is_moment(value := found.get(name))}  # fmt: skip
    waiting, fresh = found.get("waiting"), found.get("fresh")
    keys = [key for key in fresh if isinstance(key, str)] if isinstance(fresh, list) else []
    return SourceRecord(**texts, waiting=waiting if isinstance(waiting, int) else 0,
                        fresh=tuple(keys[:MAX_FRESH]))  # fmt: skip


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


def keep_record(state_dir: Path, **changes: str | int | None) -> SourceRecord:
    """Change some fields of the record.

    Args:
        state_dir: The state directory.
        **changes: The fields and their new values.

    Returns:
        SourceRecord: The record as it is now.

    Raises:
        OSError: If the file can't be written.
    """
    for name in ("error", "held"):
        if isinstance(why := changes.get(name), str):
            changes[name] = why[:_MAX_ERROR]
    with _locked(state_dir):  # a pull and an apply may both change it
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
    with _locked(state_dir):  # two commands at a time would lose an answer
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
    _write(state_dir / FOLDER / RECORD_FILE, json.dumps(asdict(record), sort_keys=True).encode())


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
    with _locked(state_dir):
        _write(state_dir / FOLDER / BUNDLE_FILE, data)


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


@contextmanager
def applying(state_dir: Path) -> Generator[None]:
    """Let one command at a time apply a bundle and remember it.

    Args:
        state_dir: The state directory.

    Yields:
        None: No other apply runs until the end. The files can still be changed.

    Raises:
        ValueError: If the lock can't be made, so that nothing could be remembered either.
    """
    with ExitStack() as held:
        try:
            held.enter_context(_locked(state_dir, APPLY_LOCK_FILE))
        except OSError as exc:
            raise ValueError(f"this node can't remember an apply: {exc.strerror or exc}") from None
        yield


@contextmanager
def _locked(state_dir: Path, name: str = LOCK_FILE) -> Generator[None]:
    """Let one command at a time change the files.

    Args:
        state_dir: The state directory.
        name: The lock's file.

    Yields:
        None: The folder is there, and the lock is held until the end.

    Raises:
        OSError: If the folder or the lock can't be made.
    """
    folder = state_dir / FOLDER
    folder.mkdir(mode=0o750, parents=True, exist_ok=True)
    with (folder / name).open("ab") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        yield


def _write(path: Path, data: bytes) -> None:
    """Replace a file whole, so that a reader never sees half of it.

    Args:
        path: The file, in the folder that ``_locked`` made.
        data: Its new content.

    Returns:
        None

    Raises:
        OSError: If it can't be written.
    """
    part = path.with_name(path.name + ".part")
    with part.open("wb") as handle:
        handle.write(data)
        handle.flush()
        os.fsync(handle.fileno())
    part.chmod(0o640)
    part.replace(path)
