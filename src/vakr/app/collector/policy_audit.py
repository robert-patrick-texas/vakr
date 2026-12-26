"""Audit a change of ``policies.toml`` when the collector loads it (SEC-018, E.52).

The collector reads its collection rules at its start and at each reload.
Each time, it compares the file's SHA-256 with the one that the newest
``policy.change`` event of that file names. When they differ (a new file, a
changed one, or one that is gone), it appends an event. So each version that
the collector takes up has one record, and a restart without a change adds
none. The file is the actor: a person may change it with any editor.

Dependencies:
    vakr.auth.audit: The list of actions and ``record``.
    vakr.ports.metadata: The audit log, read and written in one unit of work.

Safety:
    The record holds the file's path, its count of rules and a digest, never a
    rule. A failed write is logged and tried again at the next load: it never
    stops the collector.

Example:
    >>> version_id("0" * 64)
    UUID('00000000-0000-0000-0000-000000000000')
"""

import logging
from collections.abc import Callable
from pathlib import Path
from uuid import UUID

from vakr.auth.audit import record
from vakr.domain.errors import DomainError
from vakr.domain.paging import PageRequest
from vakr.domain.plurals import counted
from vakr.policy.files import POLICIES_FILE
from vakr.policy.rules import Policy
from vakr.ports.clock import Clock
from vakr.ports.metadata import AuditFilter, MetadataUnitOfWorkFactory

_LOG = logging.getLogger(__name__)
ACTION = "policy.change"

type PolicyAudit = Callable[[Policy, str | None], None]
"""Audits the rules just loaded and the SHA-256 of their file, ``None`` for no file."""


def version_id(digest: str | None) -> UUID | None:
    """Name one version of the file by its content.

    Args:
        digest: The file's SHA-256 in hex, or ``None`` when there is no file.

    Returns:
        UUID | None: The first 16 bytes of the digest, the event's object.

    Raises:
        ValueError: If ``digest`` is not hex.
    """
    return None if digest is None else UUID(bytes=bytes.fromhex(digest)[:16])


def audit_policy(
    factory: MetadataUnitOfWorkFactory, clock: Clock, config_dir: Path, policy: Policy,
    digest: str | None,
) -> None:  # fmt: skip
    """Append a ``policy.change`` event when the file differs from the one audited last.

    Args:
        factory: Units of work on the metadata database.
        clock: Time source.
        config_dir: The configuration directory, which holds ``policies.toml``.
        policy: The rules just loaded.
        digest: The SHA-256 of the file they came from, or ``None`` for no file.

    Returns:
        None

    Raises:
        None
    """
    path = config_dir / POLICIES_FILE
    actor, version = f"file:{path}", version_id(digest)
    try:
        with factory() as uow:
            last = uow.audit.list_page(PageRequest(limit=1), AuditFilter(actor=actor)).items
            if (last[0].object_id if last else None) == version:
                return
            record(uow, ACTION, version, _summary(policy, digest), at=clock.now_utc(), actor=actor)
            uow.commit()
    except DomainError as exc:
        _LOG.warning(
            "the change of %s is not audited (%s); the next load tries again",
            path,
            type(exc).__name__,
            extra={"event_id": "collector.policy_audit_unsaved"},
        )


def _summary(policy: Policy, digest: str | None) -> str:
    """Word the event.

    Args:
        policy: The rules just loaded.
        digest: The file's SHA-256, or ``None`` for no file.

    Returns:
        str: Such as ``policies.toml: 3 rules now, SHA-256 0123456789ab``; one is "1 rule".

    Raises:
        None
    """
    if digest is None:
        return f"{POLICIES_FILE} removed: no rules now"
    rules = counted(len(policy.rules), "rule")
    return f"{POLICIES_FILE}: {rules} now, SHA-256 {digest[:12]}"
