"""The model catalog in SQLite: vendors and models (ADR-038 phase 1b, E.47).

Two tables of metadata schema 19, ``catalog_vendor`` and ``catalog_entry``.
Both replicate to the peer (``replica_set.TABLES``). A model's aliases and
identifiers are JSON lists: no query reads inside them.

Dependencies:
    json, sqlite3: The lists, and the rows.
    vakr.adapters.sqlite.encoding, metadata.transaction: Keys and the transaction.
    vakr.domain.model_catalog: The records.

Safety:
    Every value is bound; table and column names are constants.

Example:
    >>> uow.model_catalog.load()  # doctest: +SKIP
"""

import json
import sqlite3

from vakr.adapters.sqlite.encoding import blob_to_uuid, uuid_to_blob
from vakr.adapters.sqlite.metadata.transaction import SqliteTransaction
from vakr.domain.errors import StorageError
from vakr.domain.model_catalog import CatalogEntry, CatalogVendor, ModelCatalog, ordered

_VENDOR = "hid, name, aliases, enterprise_number"
_ENTRY = "hid, vendor_hid, pid, pid_aliases, model_name, kind, type, function, sys_object_ids"


def _vendor(r: sqlite3.Row) -> CatalogVendor:
    """Decode a vendor row.

    Args:
        r: The row.

    Returns:
        CatalogVendor: The vendor.

    Raises:
        StorageError: If a key is not valid.
    """
    aliases = tuple(json.loads(r["aliases"]))
    return CatalogVendor(blob_to_uuid(r["hid"]), r["name"], aliases, r["enterprise_number"])


def _entry(r: sqlite3.Row) -> CatalogEntry:
    """Decode a model row.

    Args:
        r: The row.

    Returns:
        CatalogEntry: The model.

    Raises:
        StorageError: If a key is not valid.
    """
    return CatalogEntry(blob_to_uuid(r["hid"]), blob_to_uuid(r["vendor_hid"]), r["pid"],
                        tuple(json.loads(r["pid_aliases"])), r["model_name"], r["kind"], r["type"],
                        r["function"], tuple(json.loads(r["sys_object_ids"])))  # fmt: skip


class SqliteModelCatalogRepository:
    """The model catalog of one unit of work."""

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

    def load(self) -> ModelCatalog:
        """Return the whole catalog.

        Args:
            None

        Returns:
            ModelCatalog: The vendors and the models, each by key.

        Raises:
            StorageError: If the store cannot be read.
        """
        vendors = self._tx.query(f"SELECT {_VENDOR} FROM catalog_vendor ORDER BY hid")  # noqa: S608
        entries = self._tx.query(f"SELECT {_ENTRY} FROM catalog_entry ORDER BY hid")  # noqa: S608
        try:
            return ModelCatalog(tuple(map(_vendor, vendors)), tuple(map(_entry, entries)))
        except ValueError:
            raise StorageError("a stored catalog record is not valid", retryable=False) from None

    def replace(self, catalog: ModelCatalog) -> bool:
        """Replace the whole catalog, unless it is the same. The caller commits.

        Args:
            catalog: The new catalog.

        Returns:
            bool: Whether anything changed.

        Raises:
            ValidationError: If a model names a vendor that the catalog lacks.
            StorageError: If the store cannot be written.
        """
        catalog = ordered(catalog)
        if catalog == self.load():
            return False
        self._tx.begin_write()
        self._tx.execute("DELETE FROM catalog_entry")
        self._tx.execute("DELETE FROM catalog_vendor")
        for v in catalog.vendors:
            self._tx.execute(f"INSERT INTO catalog_vendor ({_VENDOR}) VALUES (?, ?, ?, ?)",  # noqa: S608
                             (uuid_to_blob(v.hid), v.name, json.dumps(v.aliases),
                              v.enterprise_number))  # fmt: skip
        for e in catalog.entries:
            self._tx.execute(f"INSERT INTO catalog_entry ({_ENTRY}) VALUES ({', '.join('?' * 9)})",  # noqa: S608
                             (uuid_to_blob(e.hid), uuid_to_blob(e.vendor_hid), e.pid,
                              json.dumps(e.pid_aliases), e.model_name, e.kind, e.type, e.function,
                              json.dumps(e.sys_object_ids)))  # fmt: skip
        return True
