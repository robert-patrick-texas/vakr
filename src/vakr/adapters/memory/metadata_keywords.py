"""In-memory description-keyword repository (META-012, DB-003, E.48).

The reference implementation of ``KeywordRepository``: versioned records
staged in the unit of work's transaction, unique by ID and by match kind and
text, checked for a moved version at commit (DB-003), and deleted with a
tombstone.

Dependencies:
    vakr.adapters.memory.metadata_store: The transaction.
    vakr.domain: The keyword record and errors.

Safety:
    Errors name the record kind, the ID or the text only.

Example:
    >>> from vakr.adapters.memory.metadata_store import MemoryMetadataStore, Transaction
    >>> MemoryKeywordRepository(Transaction(MemoryMetadataStore())).count()
    0
"""

from dataclasses import replace

from vakr.adapters.memory.metadata_store import Transaction
from vakr.domain.errors import ConflictError, DuplicateError, NotFoundError, ValidationError
from vakr.domain.ids import KeywordId
from vakr.domain.keywords import StoredKeyword

FIXED = ("id", "created_at")
"""Fields an update may not change."""


class MemoryKeywordRepository:
    """Description keywords, by ``(match, text, id)``."""

    def __init__(self, tx: Transaction) -> None:
        """Bind the repository to a transaction.

        Args:
            tx: The unit of work's transaction.

        Returns:
            None

        Raises:
            None
        """
        self._tx = tx

    def _refuse_taken(self, k: StoredKeyword) -> None:
        """Refuse a match kind and text that another keyword has.

        Args:
            k: The keyword.

        Returns:
            None

        Raises:
            DuplicateError: If another keyword has them.
        """
        for other in self._tx.records("keyword"):
            if other.id != k.id and (other.match, other.text) == (k.match, k.text):
                raise DuplicateError("keyword", "text", k.text)

    def add(self, keyword: StoredKeyword) -> StoredKeyword:
        """Stage a new keyword.

        Args:
            keyword: The record.

        Returns:
            StoredKeyword: The record.

        Raises:
            ValidationError, DuplicateError: As the port documents.
        """
        if keyword.version != 1:
            raise ValidationError("a new keyword must have version 1", field="version")
        if self._tx.get("keyword", keyword.id) is not None:
            raise DuplicateError("keyword", "id", keyword.id)
        self._refuse_taken(keyword)
        self._tx.put("keyword", keyword, None)
        return keyword

    def get(self, keyword_id: KeywordId) -> StoredKeyword | None:
        """Return one keyword.

        Args:
            keyword_id: The UUID.

        Returns:
            StoredKeyword | None: The record, or ``None``.

        Raises:
            None
        """
        return self._tx.get("keyword", keyword_id)

    def list_all(self, *, limit: int) -> tuple[StoredKeyword, ...]:
        """List keywords by ``(match, text, id)``.

        Args:
            limit: Most records to return.

        Returns:
            tuple[StoredKeyword, ...]: The records.

        Raises:
            None
        """
        found = self._tx.records("keyword")
        ordered = sorted(found, key=lambda k: (k.match.value, k.text, k.id.bytes))
        return tuple(ordered[: max(limit, 0)])

    def update(self, keyword: StoredKeyword) -> StoredKeyword:
        """Stage a changed keyword, checking the version.

        Args:
            keyword: The new content, based on ``keyword.version``.

        Returns:
            StoredKeyword: The stored record.

        Raises:
            NotFoundError, ConflictError, DuplicateError, ValidationError: As the port documents.
        """
        stored: StoredKeyword | None = self._tx.get("keyword", keyword.id)
        if stored is None:
            raise NotFoundError("keyword", keyword.id)
        if stored.version != keyword.version:
            raise ConflictError("keyword", keyword.id, expected_version=keyword.version,
                                actual_version=stored.version)  # fmt: skip
        for name in FIXED:
            if getattr(stored, name) != getattr(keyword, name):
                raise ValidationError(f"{name} cannot change", field=name)
        self._refuse_taken(keyword)
        new = replace(keyword, version=stored.version + 1)
        self._tx.put("keyword", new, stored.version)
        return new

    def delete(self, keyword_id: KeywordId) -> StoredKeyword | None:
        """Stage the removal of a keyword.

        Args:
            keyword_id: The UUID.

        Returns:
            StoredKeyword | None: What was removed, or ``None``.

        Raises:
            None
        """
        stored: StoredKeyword | None = self._tx.get("keyword", keyword_id)
        if stored is not None:
            self._tx.delete("keyword", keyword_id)
        return stored

    def count(self) -> int:
        """Return how many keywords exist.

        Args:
            None

        Returns:
            int: Count.

        Raises:
            None
        """
        return len(self._tx.records("keyword"))
