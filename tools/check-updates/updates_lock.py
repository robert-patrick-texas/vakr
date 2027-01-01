# Copyright 2026 Robert Patrick
# SPDX-License-Identifier: Apache-2.0
r"""Report what upgrading the whole ``uv.lock`` would change, without changing it.

``uv lock --upgrade --dry-run`` says what resolution would change now. That
covers the transitive packages, which have no row of their own in
``updates_pypi``, and respects the project's version constraints.

With ``--since``, the resolver runs a second time with that moment as its
``--exclude-newer``, so it sees only what was out then. What it would not
have changed then came out later. The resolver answers this better than the
publish times do: a transitive package may have been out for months, and be
pulled in only by a package that came out after the moment.

Dependencies:
    updates_checks: Shared task model.
    updates_pypi: Package name normalization.
    updates_versions: Version order.

Safety:
    Read-only for the repository. If a misconfigured command does rewrite
    ``uv.lock``, the original bytes are restored before returning.

Example:
    >>> parse_lock_changes("Resolved 3 packages\nUpdate tomlkit v0.10.2 -> v0.15.2")
    [LockChange(action='Update', name='tomlkit', old='0.10.2', new='0.15.2')]
"""

import datetime
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from updates_checks import Context
from updates_fetch import FetchError
from updates_pypi import normalize_name
from updates_report import Result
from updates_versions import CURRENT, LATER, UNKNOWN, UPDATE, parse_version, status

DEFAULT_LOCK_COMMAND = ["uv", "lock", "--upgrade", "--dry-run"]
_LOCK_LINE = re.compile(r"^(Update|Add|Remove)\s+(\S+)\s+v?(\S+)(?:\s+->\s+v?(\S+))?\s*$")
_ANSI = re.compile(r"\x1b\[[0-9;]*m")


@dataclass(frozen=True, slots=True)
class LockChange:
    """One package change reported by ``uv lock --upgrade --dry-run``.

    Attributes:
        action: ``Update``, ``Add``, or ``Remove``.
        name: Package name as uv prints it.
        old: Locked version (the new one for ``Add``).
        new: Version after the upgrade; empty for ``Add`` and ``Remove``.
    """

    action: str
    name: str
    old: str
    new: str


def parse_lock_changes(output: str) -> list[LockChange]:
    """Parse the change lines printed by ``uv lock --upgrade --dry-run``.

    Args:
        output: Combined stdout and stderr of the command.

    Returns:
        list[LockChange]: One entry per ``Update``, ``Add``, or ``Remove`` line.

    Raises:
        None
    """
    changes = []
    for line in _ANSI.sub("", output).splitlines():
        if match := _LOCK_LINE.match(line.strip()):
            changes.append(LockChange(match[1], match[2], match[3], match[4] or ""))
    return changes


def _lock_rows(
    changes: list[LockChange], reported: set[str], pending: set[str], why: str = ""
) -> list[Result]:
    """Turn lockfile changes into a summary row plus rows for unreported packages.

    Args:
        changes: Parsed dry-run output.
        reported: Packages already reported as direct dependencies.
        pending: Packages whose change stops a release: all of them, or with
            ``--since`` those that the resolver would have changed then.
        why: Why ``--since`` could not be asked, for the summary.

    Returns:
        list[Result]: Summary row first, then one row per other upgrade.

    Raises:
        None
    """
    summary = "; ".join(
        f"{c.action} {c.name} {c.old}" + (f" -> {c.new}" if c.new else "") for c in changes
    )
    summary = "; ".join(filter(None, (summary, why)))
    state = (UPDATE if pending else LATER) if changes else CURRENT
    rows = [Result("uv.lock (all packages)", "lockfile", "", "", state, "", summary)]
    for change in changes:
        if change.new and normalize_name(change.name) not in reported:
            notes = f"https://pypi.org/project/{change.name}/{change.new}/"
            state = UPDATE if change.name in pending else LATER
            rows.append(Result(change.name, "lockfile", change.old, change.new, state, notes))
    return rows


def _as_of(argv: Sequence[str], since: datetime.datetime) -> list[str]:
    """Rewrite the lockfile command so that the resolver sees what was out at ``since``.

    Args:
        argv: The command, with or without ``--exclude-newer``.
        since: The moment, in UTC.

    Returns:
        list[str]: The command with ``since`` as its ``--exclude-newer``.

    Raises:
        None
    """
    stamp, kept = since.strftime("%Y-%m-%dT%H:%M:%SZ"), list(argv)
    if "--exclude-newer" in kept[:-1]:
        kept[kept.index("--exclude-newer") + 1] = stamp
        return kept
    return [*kept, "--exclude-newer", stamp]


def _resolve(ctx: Context, argv: Sequence[str], lock: Path) -> list[LockChange]:
    """Run the lockfile command and read what it would change.

    Args:
        ctx: Task context.
        argv: The command.
        lock: The lockfile, which is put back if the command changes it.

    Returns:
        list[LockChange]: The changes.

    Raises:
        FetchError: If the command is missing, times out, or fails.
    """
    before = lock.read_bytes() if lock.is_file() else None
    try:
        result = ctx.fetcher.run(argv, cwd=ctx.root)
    finally:
        if before is not None and (not lock.is_file() or lock.read_bytes() != before):
            lock.write_bytes(before)  # checking must never change the repository
    if result.returncode != 0:
        reason = (result.stderr.strip().splitlines() or ["no output"])[-1]
        raise FetchError(f"{argv[0]} failed: {reason}")
    return parse_lock_changes(result.stdout + "\n" + result.stderr)


def _was_pending(change: LockChange) -> bool:
    """Say whether a change of the look back was an upgrade, and not the way back.

    Args:
        change: What the resolver would have changed at ``--since``.

    Returns:
        bool: False for a package that the lockfile has newer than that.

    Raises:
        None
    """
    pair = parse_version(change.old), parse_version(change.new)
    return change.action != "Update" or status(*pair) != CURRENT


def check_lockfile(ctx: Context, cfg: Mapping[str, Any], reported: set[str]) -> list[Result]:
    """Report what upgrading the whole lockfile would change, without changing it.

    Args:
        ctx: Task context.
        cfg: The ``[lockfile]`` table.
        reported: Packages already reported as direct dependencies.

    Returns:
        list[Result]: A summary row plus one row per changed package that
        is not already reported, or one unknown row if the command fails.

    Raises:
        None
    """
    item, lock = "uv.lock (all packages)", ctx.root / cfg.get("lockfile", "uv.lock")
    argv = cfg.get("command", DEFAULT_LOCK_COMMAND)
    try:
        changes = _resolve(ctx, argv, lock)
    except FetchError as exc:
        return [Result(item, "lockfile", "", "", UNKNOWN, "", str(exc))]
    pending, since = {c.name for c in changes}, ctx.upstream.since
    if since is None or not changes:
        return _lock_rows(changes, reported, pending)
    try:
        then = _resolve(ctx, _as_of(argv, since), lock)
    except FetchError as exc:
        why = f"what was pending at --since is unknown: {exc}"
        return _lock_rows(changes, reported, pending, why)
    return _lock_rows(changes, reported, {c.name for c in then if _was_pending(c)})
