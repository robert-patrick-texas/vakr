"""Change the display settings of the latency views, audited (E.60 #19, SEC-018, DB-003).

Dependencies:
    vakr.ports.metadata: The one record of settings.

Safety:
    Synchronous: the API calls it in a worker thread. The version is checked under the
    store's write lock, so nobody undoes another admin's change without a word.

Example:
    >>> from vakr.adapters.memory import memory_uow_factory
    >>> from vakr.ports.clock import SystemClock
    >>> change_display(memory_uow_factory(), SystemClock(), DisplaySettings(moves=Moves.MS_5),
    ...                actor="doc").version
    2
"""

from dataclasses import replace

from vakr.domain.control import AuditEvent
from vakr.domain.display import DisplaySettings, Moves, Shadows
from vakr.domain.enums import AuditOutcome
from vakr.domain.ids import AuditEventId, new_id
from vakr.ports.clock import Clock
from vakr.ports.metadata import MetadataUnitOfWorkFactory

__all__ = ["DisplaySettings", "Moves", "Shadows", "change_display", "read_display"]


def read_display(metadata: MetadataUnitOfWorkFactory) -> DisplaySettings:
    """Return the display settings in force.

    Args:
        metadata: Opens metadata units of work.

    Returns:
        DisplaySettings: The stored ones, else those that vakr came with.

    Raises:
        StorageError: If the store cannot be read.
    """
    with metadata() as uow:
        return uow.display.get()


def change_display(
    metadata: MetadataUnitOfWorkFactory, clock: Clock, wanted: DisplaySettings, *, actor: str,
    request_id: str | None = None,
) -> DisplaySettings:  # fmt: skip
    """Store new display settings, if nobody changed them since ``wanted.version``.

    Args:
        metadata: Opens metadata units of work.
        clock: Time source for the record and the audit event.
        wanted: The new values, with the version they are based on.
        actor: Who changes them.
        request_id: The API request, if any.

    Returns:
        DisplaySettings: As stored; the same record when nothing differs.

    Raises:
        ConflictError: A stale version (409).
    """
    now = clock.now_utc()
    with metadata() as uow:
        had = uow.display.get()
        if (had.moves, had.shadows, had.version) == (wanted.moves, wanted.shadows, wanted.version):
            return had
        new = uow.display.save(replace(wanted, updated_at=now))
        summary = (f"moves that count: {had.moves.value} -> {new.moves.value}; "
                   f"most shadows: {had.shadows.value} -> {new.shadows.value}")  # fmt: skip
        uow.audit.append(AuditEvent(new_id(AuditEventId), now, actor, "settings.display",
                                    "settings", None, AuditOutcome.SUCCESS, summary,
                                    request_id))  # fmt: skip
        uow.commit()
    return new
