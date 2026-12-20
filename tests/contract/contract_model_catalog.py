"""Contract test: the copy of the model catalog (ADR-038 phase 1b, E.47).

Subclass ``ModelCatalogContract`` in an adapter's test module; the
``metadata_uow_factory`` fixture there supplies units of work.

Dependencies:
    pytest: The fixture and raises.
    vakr.domain.model_catalog: The records.

Example:
    >>> ModelCatalogContract.__name__
    'ModelCatalogContract'
"""

from collections.abc import Callable
from uuid import UUID

import pytest

from vakr.domain.errors import ValidationError
from vakr.domain.model_catalog import CatalogEntry, CatalogVendor, ModelCatalog
from vakr.ports.metadata import MetadataUnitOfWork

type Factory = Callable[[], MetadataUnitOfWork]

CISCO = CatalogVendor(UUID(int=2), "Cisco", ("Cisco Systems Inc",), 9)
JUNIPER = CatalogVendor(UUID(int=1), "Juniper", (), None)
C9300 = CatalogEntry(UUID(int=4), CISCO.hid, "C9300-48P", ("C9300-48P-A",), "Catalyst 9300",
                     "hardware", "switch", "access", ("1.3.6.1.4.1.9.1.2494",))  # fmt: skip
MX = CatalogEntry(UUID(int=3), JUNIPER.hid, "MX204")
CATALOG = ModelCatalog((CISCO, JUNIPER), (C9300, MX))
"""Out of key order on purpose: ``load`` gives each list by key."""


def _replace(factory: Factory, catalog: ModelCatalog) -> bool:
    """Replace the catalog in one unit of work, and commit.

    Args:
        factory: The adapter's factory.
        catalog: The new catalog.

    Returns:
        bool: What ``replace`` said.

    Raises:
        ValidationError: From ``replace``.
    """
    with factory() as uow:
        changed = uow.model_catalog.replace(catalog)
        uow.commit()
    return changed


class ModelCatalogContract:
    """The model catalog on any metadata adapter."""

    def test_e47_catalog_kept_whole_and_by_key(self, metadata_uow_factory: Factory) -> None:
        """E.47 #1: the catalog is kept whole, each list by key; the same one changes nothing.

        Args:
            metadata_uow_factory: The adapter's factory.

        Returns:
            None

        Raises:
            None
        """
        with metadata_uow_factory() as uow:
            assert uow.model_catalog.load() == ModelCatalog()
        assert _replace(metadata_uow_factory, CATALOG) is True
        with metadata_uow_factory() as uow:
            assert uow.model_catalog.load() == ModelCatalog((JUNIPER, CISCO), (MX, C9300))
        assert _replace(metadata_uow_factory, CATALOG) is False

    def test_e47_new_catalog_replaces_old(self, metadata_uow_factory: Factory) -> None:
        """E.47 #1: a new catalog replaces the old one: what it lacks is gone.

        Args:
            metadata_uow_factory: The adapter's factory.

        Returns:
            None

        Raises:
            None
        """
        _replace(metadata_uow_factory, CATALOG)
        assert _replace(metadata_uow_factory, ModelCatalog((CISCO,), (C9300,))) is True
        with metadata_uow_factory() as uow:
            assert uow.model_catalog.load() == ModelCatalog((CISCO,), (C9300,))

    def test_e47_model_of_unknown_vendor_refused(self, metadata_uow_factory: Factory) -> None:
        """E.47 #1: a model whose vendor the catalog lacks is refused, and nothing changes.

        Args:
            metadata_uow_factory: The adapter's factory.

        Returns:
            None

        Raises:
            None
        """
        _replace(metadata_uow_factory, CATALOG)
        with pytest.raises(ValidationError):
            _replace(metadata_uow_factory, ModelCatalog((JUNIPER,), (MX, C9300)))
        with metadata_uow_factory() as uow:
            assert uow.model_catalog.load() == ModelCatalog((JUNIPER, CISCO), (MX, C9300))
