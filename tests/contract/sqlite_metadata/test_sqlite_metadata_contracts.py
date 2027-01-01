"""Run the shared metadata contract suites against the SQLite adapter (DB-001..003, DB-007).

The suites are used unchanged; the fixture comes from this directory's conftest.

Dependencies:
    tests.contract.contract_metadata_crud, contract_metadata_rules, contract_metadata_identity,
    contract_metadata_lifecycle, contract_auth_users, contract_auth_sessions,
    contract_metadata_operations.

Example:
    $ uv run pytest tests/contract/sqlite_metadata/test_sqlite_metadata_contracts.py
"""

from tests.contract.contract_arrangement import ArrangementContract
from tests.contract.contract_auth_sessions import AuthSessionsContract
from tests.contract.contract_auth_users import AuthUsersContract
from tests.contract.contract_collector_choice import CollectorChoiceContract
from tests.contract.contract_collector_retirement import CollectorRetirementContract
from tests.contract.contract_dashboards import DashboardsContract
from tests.contract.contract_inventory_copy import InventoryCopyContract
from tests.contract.contract_inventory_drop import InventoryDropContract
from tests.contract.contract_inventory_values import InventoryValuesContract
from tests.contract.contract_keywords import KeywordsContract
from tests.contract.contract_metadata_crud import MetadataCrudContract
from tests.contract.contract_metadata_identity import MetadataIdentityContract
from tests.contract.contract_metadata_lifecycle import MetadataLifecycleContract
from tests.contract.contract_metadata_operations import OperationsContract
from tests.contract.contract_metadata_regions import MetadataRegionsContract
from tests.contract.contract_metadata_rules import MetadataRulesContract
from tests.contract.contract_metadata_source import MetadataSourceContract
from tests.contract.contract_metadata_transitions import MetadataTransitionsContract
from tests.contract.contract_model_catalog import ModelCatalogContract


class TestSqliteMetadataCrud(MetadataCrudContract):
    """DB-001 and DB-007 on a SQLite metadata file."""


class TestSqliteMetadataRules(MetadataRulesContract):
    """DB-002, DB-003, DB-008 (reader beside writer), META-008/009, IFID-005, SEC-018 on SQLite."""


class TestSqliteMetadataSource(MetadataSourceContract):
    """META-016, META-020, META-021, CFG-020: an inventory source, on SQLite."""


class TestSqliteMetadataIdentity(MetadataIdentityContract):
    """IFID-007, META-008 transfer, and the change counter on a SQLite metadata file."""


class TestSqliteMetadataLifecycle(MetadataLifecycleContract):
    """LIFE-003 and E.6: the stale clock's start in a SQLite metadata file (schema 7)."""


class TestSqliteMetadataTransitions(MetadataTransitionsContract):
    """LIFE-006 and TUI-002: the lifecycle record in a SQLite metadata file (schema 22)."""


class TestSqliteAuthUsers(AuthUsersContract):
    """SEC-005, SEC-009, AUTH-004: users and login failures on a SQLite metadata file."""


class TestSqliteAuthSessions(AuthSessionsContract):
    """SEC-010, AUTH-002: sessions and kiosk tokens on a SQLite metadata file."""


class TestSqliteDashboards(DashboardsContract):
    """UI-004, DASH-007, DB-003: custom dashboards on a SQLite metadata file."""


class TestSqliteOperations(OperationsContract):
    """API-011, DISC-T03, API-T06: admin operations on a SQLite metadata file."""


class TestSqliteMetadataRegions(MetadataRegionsContract):
    """META-014, E.41: regions on SQLite."""


class TestSqliteInventoryValues(InventoryValuesContract):
    """ADR-038, META-001, DISC-008: object-set values on SQLite."""


class TestSqliteInventoryCopy(InventoryCopyContract):
    """E.29, E.61: what keeps a process's copy of the inventory true, on SQLite."""


class TestSqliteInventoryDrop(InventoryDropContract):
    """ADR-038, E.46: dropping a set a device no longer takes, on SQLite."""


class TestSqliteModelCatalog(ModelCatalogContract):
    """ADR-038 phase 1b, E.47: the copy of the model catalog, on SQLite."""


class TestSqliteKeywords(KeywordsContract):
    """META-012, E.48: description keywords on SQLite."""


class TestSqliteArrangement(ArrangementContract):
    """UI-005, E.60: a site's order of devices and the display settings, on SQLite."""


class TestSqliteCollectorChoice(CollectorChoiceContract):
    """MPOS-009, MPOS-T09: the choice of a collector on a SQLite metadata file (schema 25)."""


class TestSqliteCollectorRetirement(CollectorRetirementContract):
    """MPOS-012: a retired collector on a SQLite metadata file (schema 25)."""
