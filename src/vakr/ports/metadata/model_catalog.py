"""Where vakr keeps its copy of the model catalog: the repository port (ADR-038 phase 1b, E.47).

One catalog, from hirdir's bundle or from ``catalog.toml`` where there is no
hirdir. It lives in ``metadata.db``, so the peer copies it with every other
record from hirdir (MPOS-003).

Dependencies:
    typing: The protocol.
    vakr.domain.model_catalog: The records.

Safety:
    A catalog names makers and models; never a credential.

Example:
    >>> sorted(n for n in dir(ModelCatalogRepository) if not n.startswith("_"))
    ['load', 'replace']
"""

from typing import Protocol

from vakr.domain.model_catalog import ModelCatalog


class ModelCatalogRepository(Protocol):
    """The model catalog in one unit of work."""

    def load(self) -> ModelCatalog:
        """Return the whole catalog.

        Args:
            None

        Returns:
            ModelCatalog: The vendors and the models, each by key; empty before the first copy.

        Raises:
            StorageError: If the store cannot be read.
        """
        ...

    def replace(self, catalog: ModelCatalog) -> bool:
        """Replace the whole catalog, unless it is the same. The caller commits.

        Args:
            catalog: The new catalog; each model's vendor is in it.

        Returns:
            bool: Whether anything changed.

        Raises:
            ValidationError: If a model names a vendor that the catalog lacks.
            StorageError: If the store cannot be written.
        """
        ...


class ModelCatalogRepositories(Protocol):
    """The part of the metadata unit of work that holds the model catalog."""

    @property
    def model_catalog(self) -> ModelCatalogRepository:
        """The model catalog in this unit of work.

        Args:
            None

        Returns:
            ModelCatalogRepository: The repository.

        Raises:
            None
        """
        ...
