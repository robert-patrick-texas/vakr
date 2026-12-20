"""The model catalog in memory (ADR-038 phase 1b, E.47).

The reference implementation of ``ModelCatalogRepository``. The whole catalog
is one staged row, under a fixed key, so the shared ``Transaction`` commits or
drops it with the rest of the unit of work.

Dependencies:
    uuid: The fixed key.
    vakr.adapters.memory.metadata_store: The transaction.
    vakr.domain.model_catalog: The catalog, the order of its lists, and their check.

Safety:
    A catalog names makers and models; never a credential.

Example:
    >>> from vakr.adapters.memory.metadata_store import MemoryMetadataStore, Transaction
    >>> MemoryModelCatalogRepository(Transaction(MemoryMetadataStore())).load()
    ModelCatalog(vendors=(), entries=())
"""

from dataclasses import dataclass
from uuid import UUID

from vakr.adapters.memory.metadata_store import Transaction
from vakr.domain.model_catalog import ModelCatalog, ordered

_KEY = UUID(int=1)
_TABLE = "model_catalog"


@dataclass(frozen=True, slots=True)
class _Row:
    """The catalog, wrapped with the key the shared transaction stages by.

    Attributes:
        id: The fixed key.
        catalog: The catalog.
    """

    id: UUID
    catalog: ModelCatalog


class MemoryModelCatalogRepository:
    """The model catalog of one in-memory unit of work."""

    def __init__(self, tx: Transaction) -> None:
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
            ModelCatalog: The catalog; empty before the first copy.

        Raises:
            None
        """
        row = self._tx.get(_TABLE, _KEY)
        return ModelCatalog() if row is None else row.catalog

    def replace(self, catalog: ModelCatalog) -> bool:
        """Replace the whole catalog, unless it is the same. The caller commits.

        Args:
            catalog: The new catalog.

        Returns:
            bool: Whether anything changed.

        Raises:
            ValidationError: If a model names a vendor that the catalog lacks.
        """
        catalog = ordered(catalog)
        if catalog == self.load():
            return False
        self._tx.put(_TABLE, _Row(_KEY, catalog), None)
        return True
