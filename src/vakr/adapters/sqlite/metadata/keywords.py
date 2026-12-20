"""SQLite description-keyword repository (META-012, DB-003, E.48).

Keywords live in ``description_keyword`` (migration 0020), unique by ID and
by match kind and text. Updates check the optimistic version under SQLite's
write lock (DB-003). The peer copies the table whole (MPOS-003).

Dependencies:
    vakr.adapters.sqlite.encoding, errors, metadata.transaction.
    vakr.domain: The keyword record and errors.

Safety:
    SQL is fixed text with bound values. Messages name the record kind and
    the ID or the text only.

Example:
    >>> SqliteKeywordRepository(tx).count()  # doctest: +SKIP
    0
"""

import sqlite3
from dataclasses import replace

from vakr.adapters.sqlite.encoding import blob_to_uuid, decode_time, encode_time
from vakr.adapters.sqlite.errors import ErrorContext
from vakr.adapters.sqlite.metadata.transaction import SqliteTransaction
from vakr.domain.enums import InterestClass
from vakr.domain.errors import (
    ConflictError,
    DuplicateError,
    NotFoundError,
    StorageError,
    ValidationError,
)
from vakr.domain.ids import KeywordId
from vakr.domain.keywords import MatchKind, StoredKeyword

_COLUMNS = (
    "id", "text", "match_kind", "match_case", "interest", "tag", "wan_circuit", "sticky",
    "created_at", "updated_at", "version",
)  # fmt: skip
_SELECT = f"SELECT {', '.join(_COLUMNS)} FROM description_keyword"  # noqa: S608  # constant
_INSERT = (
    f"INSERT INTO description_keyword ({', '.join(_COLUMNS)}) "  # noqa: S608  # constant columns
    f"VALUES ({', '.join('?' for _ in _COLUMNS)})"
)
_UPDATE = (
    "UPDATE description_keyword SET text = ?, match_kind = ?, match_case = ?, interest = ?, "
    "tag = ?, wan_circuit = ?, sticky = ?, updated_at = ?, version = ? WHERE id = ?"
)
_TAKEN = "SELECT 1 FROM description_keyword WHERE match_kind = ? AND text = ? AND id != ?"
FIXED = ("id", "created_at")
"""Fields an update may not change."""


def _values(k: StoredKeyword) -> tuple[object, ...]:
    """Encode the fields an update may change, in ``_UPDATE`` order up to ``updated_at``.

    Args:
        k: The keyword.

    Returns:
        tuple[object, ...]: The values.

    Raises:
        None
    """
    tier = None if k.interest is None else k.interest.value
    return (k.text, k.match.value, int(k.match_case), tier, k.tag, int(k.wan_circuit),
            int(k.sticky), encode_time(k.updated_at))  # fmt: skip


def _decode(r: sqlite3.Row) -> StoredKeyword:
    """Decode a keyword row.

    Args:
        r: The row.

    Returns:
        StoredKeyword: The record.

    Raises:
        StorageError: If the row no longer forms a valid keyword.
    """
    try:
        return StoredKeyword(
            KeywordId(blob_to_uuid(r["id"])), r["text"], MatchKind(r["match_kind"]),
            bool(r["match_case"]), None if r["interest"] is None else InterestClass(r["interest"]),
            r["tag"], bool(r["wan_circuit"]), bool(r["sticky"]), decode_time(r["created_at"]),
            decode_time(r["updated_at"]), r["version"],
        )  # fmt: skip
    except ValueError as exc:  # ValidationError is a ValueError
        raise StorageError(f"a stored keyword is not valid: {exc}", retryable=False) from None


class SqliteKeywordRepository:
    """Description keywords in one unit of work, by ``(match, text, id)``."""

    def __init__(self, tx: SqliteTransaction) -> None:
        """Bind to a unit of work's transaction.

        Args:
            tx: The transaction.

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
        if self._tx.query(_TAKEN, (k.match.value, k.text, k.id.bytes)):
            raise DuplicateError("keyword", "text", k.text)

    def add(self, keyword: StoredKeyword) -> StoredKeyword:
        """Insert a new keyword.

        Args:
            keyword: The record, ``version == 1``.

        Returns:
            StoredKeyword: The record.

        Raises:
            ValidationError, DuplicateError, StorageError: As the port documents.
        """
        if keyword.version != 1:
            raise ValidationError("a new keyword must have version 1", field="version")
        self._tx.begin_write()
        if self.get(keyword.id) is not None:
            raise DuplicateError("keyword", "id", keyword.id)
        self._refuse_taken(keyword)
        row = (keyword.id.bytes, *_values(keyword)[:7], encode_time(keyword.created_at),
               encode_time(keyword.updated_at), keyword.version)  # fmt: skip
        self._tx.execute(_INSERT, row, ErrorContext("keyword", keyword.id))
        return keyword

    def get(self, keyword_id: KeywordId) -> StoredKeyword | None:
        """Return one keyword.

        Args:
            keyword_id: The UUID.

        Returns:
            StoredKeyword | None: The record, or ``None``.

        Raises:
            StorageError: If the row cannot be read or decoded.
        """
        rows = self._tx.query(f"{_SELECT} WHERE id = ?", (keyword_id.bytes,))
        return _decode(rows[0]) if rows else None

    def list_all(self, *, limit: int) -> tuple[StoredKeyword, ...]:
        """List keywords by ``(match, text, id)``.

        Args:
            limit: Most records to return.

        Returns:
            tuple[StoredKeyword, ...]: The records.

        Raises:
            StorageError: If the rows cannot be read or decoded.
        """
        order = "ORDER BY match_kind, text, id LIMIT ?"
        return tuple(_decode(r) for r in self._tx.query(f"{_SELECT} {order}", (max(limit, 0),)))

    def update(self, keyword: StoredKeyword) -> StoredKeyword:
        """Replace a keyword, checking the version under the write lock.

        Args:
            keyword: New content based on ``keyword.version``.

        Returns:
            StoredKeyword: The stored record.

        Raises:
            NotFoundError, ConflictError, DuplicateError, ValidationError,
                StorageError: As the port documents.
        """
        self._tx.begin_write()
        stored = self.get(keyword.id)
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
        values = (*_values(new), new.version, new.id.bytes)
        self._tx.execute(_UPDATE, values, ErrorContext("keyword", new.id, keyword.version))
        return new

    def delete(self, keyword_id: KeywordId) -> StoredKeyword | None:
        """Delete a keyword.

        Args:
            keyword_id: The UUID.

        Returns:
            StoredKeyword | None: What was removed, or ``None``.

        Raises:
            StorageError: If the write fails.
        """
        self._tx.begin_write()
        stored = self.get(keyword_id)
        if stored is not None:
            self._tx.execute("DELETE FROM description_keyword WHERE id = ?", (keyword_id.bytes,))
        return stored

    def count(self) -> int:
        """Return how many keywords exist.

        Args:
            None

        Returns:
            int: Count.

        Raises:
            StorageError: If the table cannot be read.
        """
        return int(self._tx.query("SELECT count(*) FROM description_keyword")[0][0])
