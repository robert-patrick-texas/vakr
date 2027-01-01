"""Metadata persistence ports: inventory repositories and their unit of work (5.2).

Import everything an adapter or a use case needs from here.

Dependencies:
    vakr.ports.metadata.filters, repository, reviews, users, sessions, auth,
    operations, unit_of_work: The definitions.

Safety:
    See ``vakr.ports``: no driver types cross these interfaces.

Example:
    >>> from vakr.ports.metadata import MetadataUnitOfWork, DeviceFilter
    >>> DeviceFilter().include_retired
    False
"""

from vakr.ports.metadata.arrangement import DisplayRepository, PlaceRepository
from vakr.ports.metadata.dashboards import DashboardRepository
from vakr.ports.metadata.filters import (
    AuditFilter,
    CollectorFilter,
    DeviceFilter,
    InterfaceFilter,
    NoFilter,
)
from vakr.ports.metadata.inventory_copy import InventoryCopyReader, InventoryStamp
from vakr.ports.metadata.inventory_values import InventoryValueRepository
from vakr.ports.metadata.keywords import KeywordRepository
from vakr.ports.metadata.model_catalog import ModelCatalogRepository
from vakr.ports.metadata.operations import OperationFilter, OperationRepository
from vakr.ports.metadata.regions import RegionRepository
from vakr.ports.metadata.repository import (
    AuditRepository,
    CollectorRepository,
    DeviceRepository,
    EntityRepository,
    GroupRepository,
    InterfaceRepository,
    NamedRepository,
    PolicyRepository,
    SiteRepository,
    TagRepository,
)
from vakr.ports.metadata.reviews import IdentityReviewRepository, ReviewFilter
from vakr.ports.metadata.sessions import KioskTokenRepository, SessionRepository
from vakr.ports.metadata.unit_of_work import MetadataUnitOfWork, MetadataUnitOfWorkFactory
from vakr.ports.metadata.users import LoginFailureRepository, UserFilter, UserRepository

__all__ = [
    "AuditFilter",
    "AuditRepository",
    "CollectorFilter",
    "CollectorRepository",
    "DashboardRepository",
    "DeviceFilter",
    "DeviceRepository",
    "DisplayRepository",
    "EntityRepository",
    "GroupRepository",
    "IdentityReviewRepository",
    "InterfaceFilter",
    "InterfaceRepository",
    "InventoryCopyReader",
    "InventoryStamp",
    "InventoryValueRepository",
    "KeywordRepository",
    "KioskTokenRepository",
    "LoginFailureRepository",
    "MetadataUnitOfWork",
    "MetadataUnitOfWorkFactory",
    "ModelCatalogRepository",
    "NamedRepository",
    "NoFilter",
    "OperationFilter",
    "OperationRepository",
    "PlaceRepository",
    "PolicyRepository",
    "RegionRepository",
    "ReviewFilter",
    "SessionRepository",
    "SiteRepository",
    "TagRepository",
    "UserFilter",
    "UserRepository",
]
