"""``KeywordService``: description keywords that admins keep, audited and applied at once (E.48).

Admins add, change and remove keywords on the Keywords page, by the API and by
``vakr keyword``. Every change runs in one metadata unit of work with its
audit record (DB-002, SEC-018), then ``apply_keywords`` works out the
interfaces again from their stored descriptions, so the change counts at once.
The list shows the database's keywords beside the configuration files' and
the packaged ones, each with its source and how many interfaces it matches.

Dependencies:
    vakr.keywords.apply: The change at once and the counts.
    vakr.keywords.drafts: The checks of what an admin types.
    vakr.policy.keywords: The one matcher and its checks.
    vakr.ports: The metadata unit of work and the clock.

Safety:
    A keyword is untrusted text: its length is bounded, a character that can't
    be seen is refused, and a pattern passes the ``re:`` safety checks.
    Audit summaries cut it to ``SHOWN`` characters.

Example:
    >>> KeywordRow.__slots__
    ('keyword', 'matches')
"""

from collections.abc import Callable
from dataclasses import dataclass, replace

from vakr.domain.control import AuditEvent
from vakr.domain.enums import AuditOutcome
from vakr.domain.errors import NotFoundError, ValidationError
from vakr.domain.ids import AuditEventId, KeywordId, new_id
from vakr.domain.interfaces import Interface
from vakr.domain.keywords import MAX_STORED_KEYWORDS, StoredKeyword
from vakr.inventory.tier_events import SHOWN
from vakr.keywords.apply import apply_keywords, deciding, match_counts
from vakr.keywords.drafts import KeywordDraft, blank, build
from vakr.policy.keywords import Keyword, KeywordSet
from vakr.ports.clock import Clock
from vakr.ports.metadata import MetadataUnitOfWork, MetadataUnitOfWorkFactory

__all__ = ["KeywordDraft", "KeywordRow", "KeywordService"]


@dataclass(frozen=True, slots=True)
class KeywordRow:
    """One keyword of the list, from any source, with its count.

    Attributes:
        keyword: The keyword.
        matches: How many interfaces that are not retired it matches now.
    """

    keyword: Keyword
    matches: int


def _audit(uow: MetadataUnitOfWork, action: str, k: StoredKeyword, actor: str,
           request_id: str | None) -> None:  # fmt: skip
    """Append the audit record of a keyword change (SEC-018).

    Args:
        uow: The unit of work making the change.
        action: ``keyword.create``, ``keyword.update`` or ``keyword.delete``.
        k: The keyword as stored (or as removed).
        actor: Who made the change.
        request_id: The API request, if any.

    Returns:
        None

    Raises:
        ValidationError: If the actor is not a valid audit actor.
    """
    gives = ", ".join(x for x in (k.interest and k.interest.value, k.tag and f"tag {k.tag}",
                                  "WAN page" if k.wan_circuit else None) if x)  # fmt: skip
    summary = f"{k.match.value} {k.text[:SHOWN]!r}: {gives}, version {k.version}"
    uow.audit.append(AuditEvent(new_id(AuditEventId), k.updated_at, actor, action, "keyword",
                                k.id, AuditOutcome.SUCCESS, summary, request_id))  # fmt: skip


class KeywordService:
    """Admin writes, and the list with counts."""

    def __init__(self, metadata: MetadataUnitOfWorkFactory, clock: Clock,
                 configured_keywords: Callable[[], KeywordSet]) -> None:  # fmt: skip
        """Bind the service.

        Args:
            metadata: Opens metadata units of work.
            clock: Time source for the records and the audit.
            configured_keywords: Gives the packaged and the configuration files' keywords as
                they are now (``FileKeywords`` in ``vakr-api``, E.50).

        Returns:
            None

        Raises:
            None
        """
        self._metadata = metadata
        self._clock = clock
        self._configured = configured_keywords

    def stored(self) -> tuple[StoredKeyword, ...]:
        """Return the database's keywords by match and text.

        Args:
            None

        Returns:
            tuple[StoredKeyword, ...]: At most ``MAX_STORED_KEYWORDS``.

        Raises:
            StorageError: If the store cannot be read.
        """
        with self._metadata() as uow:
            return uow.keywords.list_all(limit=MAX_STORED_KEYWORDS)

    def in_force(self, uow: MetadataUnitOfWork) -> KeywordSet:
        """Return every keyword in force, read through an open unit of work.

        Args:
            uow: The open unit of work.

        Returns:
            KeywordSet: Packaged, the files', then the database's (at most
            ``MAX_STORED_KEYWORDS``): the list that discovery uses.

        Raises:
            StorageError: If the store cannot be read.
        """
        return self._configured().in_force(uow)

    def effective(self) -> KeywordSet:
        """Return every keyword in force: packaged, the files', then the database's.

        Args:
            None

        Returns:
            KeywordSet: The list that discovery uses.

        Raises:
            StorageError: If the store cannot be read.
        """
        with self._metadata() as uow:
            return self.in_force(uow)

    def rows(self) -> tuple[KeywordRow, ...]:
        """Return every keyword in force with how many interfaces it matches now.

        Args:
            None

        Returns:
            tuple[KeywordRow, ...]: In the order they apply; the database's last.

        Raises:
            StorageError: If the store cannot be read.
        """
        keywords = self.effective()
        counts = match_counts(self._metadata, keywords)
        return tuple(KeywordRow(k, counts[n]) for n, k in enumerate(keywords.keywords))

    def create(self, draft: KeywordDraft, *, actor: str, request_id: str | None = None
               ) -> tuple[StoredKeyword, int]:  # fmt: skip
        """Store a new keyword and apply it at once.

        Args:
            draft: What the admin asked for.
            actor: Who adds it.
            request_id: The API request, if any.

        Returns:
            tuple[StoredKeyword, int]: The keyword and how many interfaces changed.

        Raises:
            ValidationError: A bad field, or the limit of keywords (422).
            DuplicateError: The match kind and text are taken (409).
            StorageError: If the store fails.
        """
        record, _ = build(draft, blank(draft, self._clock.now_utc()))
        with self._metadata() as uow:
            if uow.keywords.count() >= MAX_STORED_KEYWORDS:
                raise ValidationError(f"at most {MAX_STORED_KEYWORDS} keywords can exist; "
                                      "remove one first", field="text")  # fmt: skip
            stored = uow.keywords.add(record)
            _audit(uow, "keyword.create", stored, actor, request_id)
            uow.commit()
        return stored, self._apply(actor)

    def update(self, keyword_id: KeywordId, draft: KeywordDraft, *, version: int, actor: str,
               request_id: str | None = None) -> tuple[StoredKeyword, int]:  # fmt: skip
        """Change a keyword, if it is still at ``version`` (DB-003), and apply it at once.

        Args:
            keyword_id: The keyword.
            draft: The new content.
            version: The version the admin's copy was based on.
            actor: Who changes it.
            request_id: The API request, if any.

        Returns:
            tuple[StoredKeyword, int]: The keyword, one version later, and how many
            interfaces changed.

        Raises:
            NotFoundError: No such keyword (404).
            ConflictError: Someone changed it since ``version`` (409).
            ValidationError, DuplicateError, StorageError: As for ``create``.
        """
        with self._metadata() as uow:
            stored = uow.keywords.get(keyword_id)
            if stored is None:
                raise NotFoundError("keyword", keyword_id)
            base = replace(stored, updated_at=max(self._clock.now_utc(), stored.updated_at),
                           version=version)  # fmt: skip
            record, _ = build(draft, base)
            new = uow.keywords.update(record)
            _audit(uow, "keyword.update", new, actor, request_id)
            uow.commit()
        return new, self._apply(actor)

    def delete(self, keyword_id: KeywordId, *, actor: str, request_id: str | None = None
               ) -> tuple[StoredKeyword, int]:  # fmt: skip
        """Remove a keyword and apply the rest at once.

        Args:
            keyword_id: The keyword.
            actor: Who removes it.
            request_id: The API request, if any.

        Returns:
            tuple[StoredKeyword, int]: What was removed and how many interfaces changed.

        Raises:
            NotFoundError: No such keyword (404).
            StorageError: If the store fails.
        """
        with self._metadata() as uow:
            gone = uow.keywords.delete(keyword_id)
            if gone is None:
                raise NotFoundError("keyword", keyword_id)
            dated = replace(gone, updated_at=max(self._clock.now_utc(), gone.updated_at))
            _audit(uow, "keyword.delete", dated, actor, request_id)
            uow.commit()
        return gone, self._apply(actor)

    def deciding(self, interface: Interface) -> str | None:
        """Name the keyword that gives an interface its tier, when no mark does (E.48).

        The device page says why: "by keyword shutdown".

        Args:
            interface: The interface.

        Returns:
            str | None: The keyword's text, cut to ``SHOWN`` characters, or ``None``.

        Raises:
            StorageError: If the store cannot be read.
        """
        return deciding(interface, self.effective())

    def _apply(self, actor: str) -> int:
        """Apply the keywords in force to every stored description.

        Args:
            actor: Who changed the keywords.

        Returns:
            int: How many interfaces changed.

        Raises:
            ConflictError, DuplicateError, StorageError: From ``apply_keywords``.
        """
        return apply_keywords(self._metadata, self.in_force, actor=actor,
                              at=self._clock.now_utc())  # fmt: skip
