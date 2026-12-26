"""Run the shared telemetry contract suites against the SQLite adapter (DB-004..007).

The suites are used unchanged; the fixture comes from this directory's conftest.

Dependencies:
    tests.contract.contract_telemetry_series, contract_telemetry_state, contract_telemetry_write,
        contract_telemetry_history.

Example:
    $ uv run pytest tests/contract/sqlite_telemetry/test_sqlite_telemetry_contracts.py
"""

from tests.contract.contract_acceptance import AcceptanceContract
from tests.contract.contract_changes import ChangesContract
from tests.contract.contract_interface_status import InterfaceStatusContract
from tests.contract.contract_quarters import QuarterAveragesContract
from tests.contract.contract_ranking_projection import RankingProjectionContract
from tests.contract.contract_rollup_source import RollupSourceContract
from tests.contract.contract_telemetry_history import TelemetryHistoryContract
from tests.contract.contract_telemetry_series import TelemetrySeriesContract
from tests.contract.contract_telemetry_state import TelemetryStateContract
from tests.contract.contract_telemetry_write import TelemetryWriteContract
from tests.contract.contract_usual import UsualContract, VolumesContract


class TestSqliteTelemetryWrite(TelemetryWriteContract):
    """DB-004, STORE-009/010/013 on a SQLite telemetry file."""


class TestSqliteTelemetrySeries(TelemetrySeriesContract):
    """STORE-012, API-006, STATE-004/005, DB-006, RET-007/009 on a SQLite telemetry file."""


class TestSqliteTelemetryState(TelemetryStateContract):
    """DB-005, STATE-003, OBS-001, DB-007 on a SQLite telemetry file."""


class TestSqliteRollupSource(RollupSourceContract):
    """RET-004, RET-009, DB-004 rollup reads on the SQLite telemetry store."""


class TestSqliteTelemetryHistory(TelemetryHistoryContract):
    """10.6 downsampling, E.17 #13 ranking summaries, MPOS-008 on a SQLite telemetry file."""


class TestSqliteQuarterAverages(QuarterAveragesContract):
    """E.72, MPOS-008: the averages of the quarter-hours in a SQLite telemetry file."""


class TestSqliteRankingProjection(RankingProjectionContract):
    """E.28, DASH-T01, DASH-T02, MPOS-008: exact rankings from stored partials in SQLite."""


class TestSqliteAcceptance(AcceptanceContract):
    """E.35, MVP-ACC-01/02/10 lean reads on a SQLite telemetry file."""


class TestSqliteInterfaceStatus(InterfaceStatusContract):
    """E.6, E.35 interface status records on a SQLite telemetry file (schema 4)."""


class TestSqliteChanges(ChangesContract):
    """E.56: what changed, on a SQLite telemetry file."""


class TestSqliteUsual(UsualContract):
    """E.60: the usual latency, on SQLite."""


class TestSqliteVolumes(VolumesContract):
    """E.60: the volume of interfaces, on SQLite."""
