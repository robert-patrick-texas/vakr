"""The replication token of one collector: a new one for the old one, and its end (MPOS-013, E.90).

``vakr collector add`` makes the token under the collector's name, so the label says whose it is.
A token with another label is never touched: nobody can say which node uses it.

The token of a retired collector ends. Its record stays until the next token of that name, so that
this node can tell the old one why it is refused. That node then retires its own copy of the record
and polls nothing (E.89 #7), although it gets no metadata any more.

Dependencies:
    vakr.auth.replication_tokens: The service that makes a token.
    vakr.domain.collector_retirement: The name that a retired collector had.

Safety:
    The changes work in the caller's unit of work, which commits: a token and its collector change
    together. The holder of a token that has ended learns that alone, and gets no metadata.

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
from vakr.domain.collector_retirement import name_before
from vakr.domain.paging import MAX_PAGE_LIMIT, PageRequest
from vakr.domain.replication import ReplicationToken
from vakr.ports.metadata import CollectorFilter, MetadataUnitOfWork, MetadataUnitOfWorkFactory

RETIRED_CODE = "collector_retired"
"""The code of the refusal that says so; the other node acts on it."""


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
    old = _labelled(uow, name)
    if old is not None:
        uow.replication_tokens.delete(old.id)
        if old.is_live(now):
            _revoked(uow, old, actor, now)
    issued = tokens.issue(uow, name, actor=actor, lifetime=lifetime)
    return issued, old if old is not None and old.is_live(now) else None


def end(uow: MetadataUnitOfWork, name: str, *, actor: str, now: datetime) -> bool:
    """End the token of a collector that is retired, at once; its record stays.

    Args:
        uow: The unit of work that retires the collector.
        name: The name that the collector had.
        actor: The administrator.
        now: The time (UTC).

    Returns:
        bool: Whether there was a token in force with that label.

    Raises:
        StorageError: If the store fails.
    """
    found = _labelled(uow, name)
    if found is None or not found.is_live(now):
        return False
    uow.replication_tokens.delete(found.id)
    ends = max(now, found.created_at + timedelta(microseconds=1))
    uow.replication_tokens.add(replace(found, expires_at=ends))
    _revoked(uow, found, actor, now)
    return True


def retired_holder(uow_factory: MetadataUnitOfWorkFactory, token: Secret) -> str | None:
    """Name the retired collector whose token is presented, if it is one (blocking).

    Args:
        uow_factory: Opens metadata units of work.
        token: A token that this node does not admit.

    Returns:
        str | None: The name; ``None`` for every other token.

    Raises:
        StorageError: If the store cannot be read.
    """
    digest = token_digest(token) if token_kind(token) == "replication" else None
    if digest is None:
        return None
    with uow_factory() as uow:
        found = uow.replication_tokens.get_by_token_hash(digest)
        if found is None:
            return None
        every = PageRequest(MAX_PAGE_LIMIT), CollectorFilter(include_retired=True)
        gone = {name_before(c) for c in uow.collectors.list_page(*every).items if c.retired_at}
    return found.label if found.label in gone else None


def _labelled(uow: MetadataUnitOfWork, name: str) -> ReplicationToken | None:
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
