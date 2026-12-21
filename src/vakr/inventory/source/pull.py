"""Pull a bundle: get it, check it, keep it (META-017, blueprint E.43).

A pull changes no inventory. It leaves the last good bundle on the node, for
``vakr inventory plan`` to show and ``apply`` to write. A bundle that can't be
had or may not be taken leaves the one before in place, and the record says
why, so that ``vakr check health`` can.

Dependencies:
    vakr.inventory.source.fetch, bundle, kept: The three steps.

Safety:
    A bundle older than the one applied last is refused: it would undo changes.

Example:
    >>> pull(settings, token, egress, state_dir, clock)  # doctest: +SKIP
"""

import logging
from contextlib import suppress
from datetime import datetime, timedelta
from pathlib import Path

from vakr.credentials.secret import Secret
from vakr.inventory.source.bundle import check_pull, read_bundle
from vakr.inventory.source.fetch import FetchError, fetch
from vakr.inventory.source.kept import (
    SourceRecord,
    keep_bundle,
    keep_record,
    kept_bundle,
    read_record,
    stamp,
)
from vakr.inventory.source.records import Bundle
from vakr.inventory.source.rows import MAX_UNKNOWN, BundleError
from vakr.inventory.source.settings import SourceSettings
from vakr.lifecycle.egress.client import EgressSettings
from vakr.ports.clock import Clock

_LOG = logging.getLogger(__name__)
MAX_AHEAD = timedelta(minutes=5)
"""How far hirdir's clock may be ahead of this node's (E.43)."""
_RECORD = {"event_id": "inventory.source.record_unsaved"}
MAX_LOGGED = 5
"""Unknown field names that the pull's log line names; a count stands for the rest (E.51)."""


class PullError(Exception):
    """The pull left everything as it was; the message says why."""


def pull(settings: SourceSettings, token: Secret | None, egress: EgressSettings | None,
         state_dir: Path, clock: Clock) -> Bundle:  # fmt: skip
    """Get a bundle and keep it, if vakr may take it.

    Args:
        settings: Where it is, and for whom it must be.
        token: hirdir's token, for an ``https://`` address.
        egress: The shared HTTPS settings, for an ``https://`` address.
        state_dir: The state directory.
        clock: Time source.

    Returns:
        Bundle: The bundle that the node keeps now.

    Raises:
        PullError: If it can't be had, may not be taken, or can't be kept. The record says so too.
    """
    tried = stamp(clock.now_utc())
    try:
        data = fetch(settings, token, egress)
        bundle = checked(data, settings.audience, read_record(state_dir), clock)
        if names := bundle.unknown:  # each cut and printable already (E.43 #3)
            more = "at least " if len(names) >= MAX_UNKNOWN else ""  # a reading keeps 20
            rest = f" and {more}{len(names) - MAX_LOGGED} more" if len(names) > MAX_LOGGED else ""
            shown = ", ".join(map(repr, names[:MAX_LOGGED]))
            _LOG.warning("the bundle has fields that this release of vakr doesn't know, and "
                         "ignores: %s%s", shown, rest,
                         extra={"event_id": "inventory.source.unknown_fields"})  # fmt: skip
        keep_bundle(state_dir, data)
        keep_record(state_dir, tried_at=tried, pulled_at=tried, error=None)
    except (FetchError, BundleError) as exc:
        raise failed(state_dir, clock, str(exc)) from None
    except OSError as exc:
        raise failed(state_dir, clock, f"this node can't keep the bundle: {_why(exc)}") from None
    return bundle


def failed(state_dir: Path, clock: Clock, why: str) -> PullError:
    """Put the reason of a failed pull in the record.

    Args:
        state_dir: The state directory.
        clock: Time source.
        why: The reason, without a secret.

    Returns:
        PullError: The error to raise. A record that can't be written is logged, and no more.

    Raises:
        None
    """
    try:
        keep_record(state_dir, tried_at=stamp(clock.now_utc()), error=why)
    except OSError as exc:
        _LOG.warning("the record of the pull can't be written: %s", _why(exc), extra=_RECORD)
    return PullError(why)


def applied(state_dir: Path, clock: Clock, actor: str, bundle: Bundle, waiting: int) -> None:
    """Put an apply in the record, so that an older bundle is refused from now on.

    Args:
        state_dir: The state directory.
        clock: Time source.
        actor: Who applied it.
        bundle: What was applied.
        waiting: How many records wait.

    Returns:
        None. A record that can't be written is logged: the inventory is written already.

    Raises:
        None
    """
    try:
        keep_record(state_dir, applied_at=stamp(clock.now_utc()), applied_by=actor,
                    applied_from=stamp(bundle.generated_at), waiting=waiting,
                    held=None)  # fmt: skip
    except OSError as exc:
        _LOG.warning("the record of the apply can't be written: %s", _why(exc), extra=_RECORD)


def hold(state_dir: Path, why: str | None) -> None:
    """Put in the record why the timer left its plan to a person (E.43 #14).

    Args:
        state_dir: The state directory.
        why: The reason, for ``vakr check health``; ``None`` when nothing is left to a person.

    Returns:
        None. A record that can't be written is logged.

    Raises:
        None
    """
    try:
        keep_record(state_dir, held=why)
    except OSError as exc:
        _LOG.warning("the reason why nothing was applied can't be kept: %s", _why(exc),
                     extra=_RECORD)  # fmt: skip


def explained(state_dir: Path, run: str | None) -> None:
    """Put in the record that it holds the reason why an hourly run failed.

    Where the record can't be written, the health check sees that it doesn't know that run,
    and sends a person to the journal.

    Args:
        state_dir: The state directory.
        run: systemd's ID of the run; ``None`` where systemd didn't start it.

    Returns:
        None. A record that can't be written is logged.

    Raises:
        None
    """
    if run is None:
        return
    try:
        keep_record(state_dir, run=run)
    except OSError as exc:
        _LOG.warning("the record of the hourly run can't be written: %s", _why(exc), extra=_RECORD)


def planned(state_dir: Path, bundle: Bundle) -> None:
    """Put in the record which bundle a person planned, for the apply that follows.

    Args:
        state_dir: The state directory.
        bundle: The bundle.

    Returns:
        None. Not every account that may plan may write there, so a failure says nothing.

    Raises:
        None
    """
    with suppress(OSError):
        keep_record(state_dir, planned_from=stamp(bundle.generated_at))


def left(state_dir: Path) -> None:
    """Forget that a person applied a plan, once vakr has left hirdir.

    After a return, the first plan sets back what admins changed meanwhile. So a person
    applies it, and not the timer (E.43 #14).

    Args:
        state_dir: The state directory.

    Returns:
        None. A record that can't be written is logged.

    Raises:
        None
    """
    if read_record(state_dir).applied_at is None:
        return
    try:
        keep_record(state_dir, applied_at=None, applied_by=None, held=None)
    except OSError as exc:
        _LOG.warning("the record of the last apply can't be cleared: %s", _why(exc), extra=_RECORD)


def _why(exc: OSError) -> str:
    """Say what went wrong with a file.

    Args:
        exc: The error.

    Returns:
        str: The path, if there is one, and the system's reason.

    Raises:
        None
    """
    return ": ".join(str(part) for part in (exc.filename, exc.strerror or type(exc).__name__)
                     if part)  # fmt: skip


def checked(data: bytes, audience: str, record: SourceRecord, clock: Clock) -> Bundle:
    """Read a bundle and refuse one that vakr may not take (E.43 #2).

    Args:
        data: The bundle's text.
        audience: The short name that vakr has in hirdir.
        record: What the node remembers of the last apply.
        clock: Time source.

    Returns:
        Bundle: The bundle.

    Raises:
        BundleError: If it is damaged, not for vakr, older than the last one applied, or
            from the future: once applied, that one would shut out every true bundle.
    """
    bundle = read_bundle(data)
    check_pull(bundle, audience)
    if bundle.generated_at > clock.now_utc() + MAX_AHEAD:
        raise BundleError("generated_at", "is in the future; compare the clocks of hirdir and of "
                                          "this node")  # fmt: skip
    not_older(bundle, record)
    return bundle


def not_older(bundle: Bundle, record: SourceRecord) -> None:
    """Refuse a bundle that is older than the one applied last (E.43 #2).

    Args:
        bundle: The bundle.
        record: What the node remembers of the last apply.

    Returns:
        None

    Raises:
        BundleError: If it is older: it would undo changes.
    """
    last = record.applied_from
    if last is not None and bundle.generated_at < datetime.fromisoformat(last):
        raise BundleError("generated_at", "is before the bundle that was applied last; it would "
                                          "undo changes")  # fmt: skip


def last_bundle(settings: SourceSettings, state_dir: Path, clock: Clock) -> Bundle | None:
    """Return the bundle that the node keeps, checked again.

    Args:
        settings: For whom it must be.
        state_dir: The state directory.
        clock: Time source.

    Returns:
        Bundle | None: The bundle; ``None`` before the first good pull.

    Raises:
        PullError: If the kept file is damaged or unreadable, or the audience has changed since.
    """
    try:
        data = kept_bundle(state_dir)
        if data is None:
            return None
        return checked(data, settings.audience, read_record(state_dir), clock)
    except OSError as exc:
        raise PullError(f"the bundle kept on this node can't be read: {_why(exc)}") from None
    except BundleError as exc:
        raise PullError(f"the bundle kept on this node: {exc}; run `vakr inventory pull`") from None
