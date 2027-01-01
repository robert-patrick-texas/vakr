"""The replication token of one collector: a new one for the old one, and its end (MPOS-013, E.90).

``vakr collector add`` makes the token under the collector's name, so the label says whose it is.
A token with another label is never touched: nobody can say which node uses it.

The token of a retired collector ends. Its record stays, under the name of the retired collector, so
that this node can tell the old one why it is refused. That node then retires its own copy of the
record and polls nothing (E.89 #7), although it gets no metadata any more. A collector in use must
never hear it, because it would stop all its polling. So two things must fit: the token is the ended
one of a retired collector, and the caller says that it is that collector. Else the answer is the
one for every other token that is not in force.

Dependencies:
    vakr.auth.replication_tokens: The service that makes a token.
    vakr.domain.collector_retirement: The name that a retired collector had.

Safety:
    The changes work in the caller's unit of work, which commits: a token and its collector change
    together. The holder of a token that has ended learns that alone, and gets no metadata.
    Bounded: ``KEPT`` ended records, so they leave room for new tokens.

Example:
    >>> RETIRED_CODE
    'collector_retired'
"""

from dataclasses import replace
from datetime import datetime, timedelta

from vakr.auth.audit import record
from vakr.auth.replication_tokens import (
    IssuedReplicationToken,
    ReplicationTokenService,
    all_tokens,
)
from vakr.auth.tokens import token_digest, token_kind
from vakr.credentials.secret import Secret
from vakr.domain.catalog import Collector
from vakr.domain.collector_retirement import is_retired_name, name_before
from vakr.domain.ids import CollectorId
from vakr.domain.replication import ReplicationToken
from vakr.ports.metadata import MetadataUnitOfWork, MetadataUnitOfWorkFactory

RETIRED_CODE = "collector_retired"
"""The code of the refusal that says so; the other node acts on it."""
KEPT = 3
"""Ended tokens that stay, the newest ones; they count among the 10 that may exist (E.13)."""


def renew(
    uow: MetadataUnitOfWork, tokens: ReplicationTokenService, name: str, *, actor: str,
    now: datetime, lifetime: timedelta | None = None,
) -> tuple[IssuedReplicationToken, ReplicationToken | None]:  # fmt: skip
    """Make a collector's token, and revoke the one that it had.

    Args:
        uow: The unit of work of the caller, which commits both or neither.
        tokens: The service.
        name: The collector's name, which is the label.
        actor: The administrator.
        now: The time (UTC).
        lifetime: How long the token lives; the default when ``None``.

    Returns:
        tuple[IssuedReplicationToken, ReplicationToken | None]: The new one, shown once, and the
        old one if it was still in force.

    Raises:
        ValidationError: If the lifetime is out of range, or too many tokens exist.
        StorageError: If the store fails.
    """
    old = token_of(uow, name)
    if old is not None:
        uow.replication_tokens.delete(old.id)
        if old.is_live(now):
            _revoked(uow, old, actor, now)
    issued = tokens.issue(uow, name, actor=actor, lifetime=lifetime)
    return issued, old if old is not None and old.is_live(now) else None


def end(uow: MetadataUnitOfWork, gone: Collector, *, actor: str, now: datetime) -> bool:
    """End the token of a collector that is retired, at once; its record takes the new name.

    Args:
        uow: The unit of work that retires the collector.
        gone: The retired collector; the token has the name that it had before.
        actor: The administrator.
        now: The time (UTC).

    Returns:
        bool: Whether there was a token in force with that label.

    Raises:
        StorageError: If the store fails.
    """
    found = token_of(uow, name_before(gone))
    if found is None:
        return False
    live = found.is_live(now)
    uow.replication_tokens.delete(found.id)
    ends = max(now, found.created_at + timedelta(microseconds=1)) if live else found.expires_at
    uow.replication_tokens.add(replace(found, label=gone.name, expires_at=ends))
    if live:
        _revoked(uow, found, actor, now)
    for old in sorted(_ended(uow, now), key=lambda t: t.expires_at, reverse=True)[KEPT:]:
        uow.replication_tokens.delete(old.id)
    return live


def forget(uow: MetadataUnitOfWork, gone: Collector, now: datetime) -> bool:
    """Take the record of an ended token away, as its collector is restored.

    Args:
        uow: The unit of work that restores the collector.
        gone: The collector as it was while it was retired.
        now: The time (UTC).

    Returns:
        bool: Whether there was one, so that its node needs a new token.

    Raises:
        StorageError: If the store fails.
    """
    found = token_of(uow, gone.name)
    if found is None or found.is_live(now):
        return False
    return uow.replication_tokens.delete(found.id)


def retired_holder(
    uow_factory: MetadataUnitOfWorkFactory, token: Secret, caller: CollectorId | None
) -> str | None:
    """Name the retired collector that presents its ended token, if the caller is one (blocking).

    Args:
        uow_factory: Opens metadata units of work.
        token: A token that this node does not admit.
        caller: The collector that the caller says it is, if it says so.

    Returns:
        str | None: The name that it had; ``None`` where that is not sure.

    Raises:
        StorageError: If the store cannot be read.
    """
    digest = token_digest(token) if token_kind(token) == "replication" else None
    if digest is None or caller is None:
        return None
    with uow_factory() as uow:
        found = uow.replication_tokens.get_by_token_hash(digest)
        gone = uow.collectors.get(caller)
    sure = found is not None and gone is not None and gone.retired_at is not None \
        and found.label == gone.name  # fmt: skip
    return name_before(gone) if sure and gone is not None else None


def _ended(uow: MetadataUnitOfWork, now: datetime) -> list[ReplicationToken]:
    """Return the ended tokens of retired collectors.

    Args:
        uow: The open unit of work.
        now: The time (UTC).

    Returns:
        list[ReplicationToken]: Them; a name of this form is no label that a person can give.

    Raises:
        StorageError: If the store cannot be read.
    """
    return [t for t in all_tokens(uow) if not t.is_live(now) and is_retired_name(t.label)]


def token_of(uow: MetadataUnitOfWork, name: str) -> ReplicationToken | None:
    """Return the token with a label.

    Args:
        uow: The open unit of work.
        name: The label.

    Returns:
        ReplicationToken | None: The token, if any.

    Raises:
        StorageError: If the store cannot be read.
    """
    return next((t for t in all_tokens(uow) if t.label == name), None)


def _revoked(uow: MetadataUnitOfWork, token: ReplicationToken, actor: str, now: datetime) -> None:
    """Audit the end of a token (SEC-018).

    Args:
        uow: The open unit of work.
        token: The token.
        actor: Who ended it.
        now: The time (UTC).

    Returns:
        None

    Raises:
        DuplicateError: Never in practice; IDs are new.
    """
    record(uow, "replication.token_revoke", token.id, f"revoked replication token {token.label}",
           at=now, actor=actor)  # fmt: skip
