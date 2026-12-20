"""The description-keyword repository every metadata unit of work exposes (META-012, E.48).

Rules every backend follows (the contract suite in
``tests/contract/contract_keywords.py`` checks them):

- ``add`` takes ``version == 1`` and raises ``DuplicateError`` for a reused
  ID, or for a match kind and text that another keyword has, as typed;
- ``update`` raises ``NotFoundError`` for an unknown keyword,
  ``ConflictError`` when the stored version is not the one the change was
  based on (DB-003), ``DuplicateError`` as ``add`` does, and
  ``ValidationError`` when ``id`` or ``created_at`` would change; it stores
  ``version + 1``;
- ``delete`` removes the row and returns what was removed; a keyword is
  configuration, not inventory, so META-009's soft lifecycle does not apply,
  and the audit record keeps its text;
- lists are ordered by ``(match, text, id)`` and bounded by ``limit``.

A keyword's change moves no collection counter by itself: the interfaces it
changes do, when the change is applied to them (E.48).

Dependencies:
    vakr.domain: The keyword record and its ID.

Safety:
    Implementations return domain records, never driver rows (rule 2).

Example:
    >>> sorted(n for n in dir(KeywordRepository) if not n.startswith("_"))
    ['add', 'count', 'delete', 'get', 'list_all', 'update']
"""

from typing import Protocol

from vakr.domain.ids import KeywordId
from vakr.domain.keywords import StoredKeyword


class KeywordRepository(Protocol):
    """Description keywords, listed by ``(match, text, id)``."""

    def add(self, keyword: StoredKeyword) -> StoredKeyword:
        """Store a new keyword.

        Args:
            keyword: The record, ``version == 1``.

        Returns:
            StoredKeyword: The stored record.

        Raises:
            DuplicateError: If the ID, or the match kind and text, are taken.
            ValidationError: If ``version`` is not 1.
            StorageError: If the write fails.
        """
        ...

    def get(self, keyword_id: KeywordId) -> StoredKeyword | None:
        """Return one keyword.

        Args:
            keyword_id: The UUID.

        Returns:
            StoredKeyword | None: The record, or ``None``.

        Raises:
            StorageError: If the row cannot be read or decoded.
        """
        ...

    def list_all(self, *, limit: int) -> tuple[StoredKeyword, ...]:
        """List keywords by ``(match, text, id)``.

        Args:
            limit: Most records to return.

        Returns:
            tuple[StoredKeyword, ...]: The records.

        Raises:
            StorageError: If the rows cannot be read or decoded.
        """
        ...

    def update(self, keyword: StoredKeyword) -> StoredKeyword:
        """Replace a keyword, checking the optimistic version.

        Args:
            keyword: New content; ``version`` is the version it was based on.

        Returns:
            StoredKeyword: The stored record, with ``version + 1``.

        Raises:
            NotFoundError, ConflictError, DuplicateError, ValidationError: As
                the module docstring says.
            StorageError: If the write fails.
        """
        ...

    def delete(self, keyword_id: KeywordId) -> StoredKeyword | None:
        """Remove a keyword.

        Args:
            keyword_id: The UUID.

        Returns:
            StoredKeyword | None: What was removed, or ``None`` when it did not exist.

        Raises:
            StorageError: If the write fails.
        """
        ...

    def count(self) -> int:
        """Return how many keywords exist.

        Args:
            None

        Returns:
            int: Count.

        Raises:
            StorageError: If the table cannot be read.
        """
        ...


class KeywordRepositories(Protocol):
    """The keyword part of a metadata unit of work."""

    @property
    def keywords(self) -> KeywordRepository:
        """Description keywords in this unit of work.

        Args:
            None

        Returns:
            KeywordRepository: The repository.

        Raises:
            None
        """
        ...
