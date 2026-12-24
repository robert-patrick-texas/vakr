"""The recognized model on the device list, its filter and the CSV export (E.49 #1 and #2).

Requirement IDs: META-001, META-010, META-016, DISC-008, UI-009, API-004; E.47 #3; E.49 #1 and
#2.

Dependencies:
    pytest; tests.unit.query.query_testkit, hardware_testkit; the contract's example catalog.

Example:
    $ uv run pytest tests/unit/query/test_query_model_list.py
"""

import csv
import io
from dataclasses import replace
from uuid import UUID

import pytest

from tests.simulators.snmp.hardware_dataset import PID, ROUTER_PID, STACK_SERIALS
from tests.unit.api.api_testkit import ApiKit
from tests.unit.inventory.bulk_fixtures import seeded
from tests.unit.inventory.source_bundles import CATALOG
from tests.unit.query.hardware_testkit import count_reads, declared_stack, store_hardware
from tests.unit.query.query_testkit import Fleet
from vakr.domain.enums import DeviceForm
from vakr.domain.errors import StorageError
from vakr.domain.hardware import DeclaredHardware
from vakr.domain.model_catalog import ModelCatalog
from vakr.domain.source import HIRDIR, FromSource
from vakr.domain.users import Role
from vakr.inventory.export_data import load_export
from vakr.inventory.export_render import export_csv
from vakr.inventory.source.bundle import read_bundle
from vakr.ports.metadata import MetadataUnitOfWorkFactory
from vakr.query import DeviceListRequest
from vakr.query.device_scope import DeviceScope
from vakr.query.overview import OverviewQueries
from vakr.query.settings import QuerySettings

C9300_24P = UUID("0193a8e2-6c1f-7a10-8b2c-3d4e5f000042")
"""The example catalog's C9300-24P: the model hirdir names, not the one the stack reports."""


def _keep_catalog(metadata: MetadataUnitOfWorkFactory) -> ModelCatalog:
    """Keep the contract's example catalog as the node's copy.

    Args:
        metadata: Opens a metadata unit of work.

    Returns:
        ModelCatalog: The catalog.

    Raises:
        None
    """
    found = read_bundle(CATALOG.read_bytes()).catalog
    assert found is not None
    with metadata() as uow:
        uow.model_catalog.replace(found)
        uow.commit()
    return found


def _fleet() -> tuple[Fleet, ModelCatalog]:
    """Return a fleet with the catalog: a stack that hirdir names otherwise, a router, a blank.

    Args:
        None

    Returns:
        tuple[Fleet, ModelCatalog]: The fleet and its catalog.

    Raises:
        None
    """
    fleet = Fleet()
    catalog = _keep_catalog(fleet.uow)
    said = replace(declared_stack(STACK_SERIALS, PID), catalog_entry_hid=C9300_24P)
    source = FromSource("st1", form=DeviceForm.STACK, hardware=said)
    stack = fleet.device("st1", managed_by=HIRDIR, from_source=source)
    store_hardware(fleet.uow, stack.id, "stack3")
    store_hardware(fleet.uow, fleet.device("rtr1").id, "router")
    store_hardware(fleet.uow, fleet.device("blank1").id, "none")
    fleet.device("new1")
    return fleet, catalog


def _hid(catalog: ModelCatalog, pid: str) -> UUID:
    """Return the catalog entry of a PID.

    Args:
        catalog: The catalog.
        pid: The PID.

    Returns:
        UUID: Its entry's key.

    Raises:
        None
    """
    return next(e.hid for e in catalog.entries if e.pid == pid)


def test_e49_the_list_shows_the_recognized_model_read_once(monkeypatch: pytest.MonkeyPatch) -> None:
    """E.49 #1, E.46 #14: the model vakr recognizes, never hirdir's; a dash with the reason.

    Args:
        monkeypatch: Counts the reads of the catalog.

    Returns:
        None

    Raises:
        None
    """
    fleet, catalog = _fleet()
    count_reads(monkeypatch)
    loads: list[int] = []
    real = type(fleet.uow().model_catalog).load
    monkeypatch.setattr(type(fleet.uow().model_catalog), "load",
                        lambda self: loads.append(1) or real(self))  # fmt: skip
    queries = fleet.queries()
    rows = {r.name: r for r in queries.device_list(DeviceListRequest()).rows}
    assert len(loads) == 1  # one read of the catalog for the page, not one a row
    queries.device_list(DeviceListRequest(limit=1))  # as the metrics and the dashboards ask
    assert len(loads) == 1  # the service keeps its copy for CATALOG_RECHECK_S
    stack, router = rows["st1"], rows["rtr1"]
    assert stack.observed_catalog_entry_hid == _hid(catalog, PID)  # not hirdir's C9300-24P
    assert stack.observed_model is not None
    assert stack.observed_model.text == f"Catalyst 9300 ({PID})"
    assert router.observed_catalog_entry_hid == _hid(catalog, ROUTER_PID)
    assert rows["blank1"].observed_catalog_entry_hid == _hid(catalog, PID)  # by its sysObjectID
    found = rows["new1"].observed_model
    assert found is not None
    assert (rows["new1"].observed_catalog_entry_hid, found.value, found.reason) == (
        None, None, "not read yet")  # fmt: skip


def test_e62_13_the_list_gives_the_kind_of_each_device() -> None:
    """E.62 #13, E.60 #17: the type that vakr recognizes, else hirdir's, else none; no guess.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    fleet, _ = _fleet()
    said = FromSource("fw1", hardware=DeclaredHardware(type="firewall"))
    fleet.device("fw1", managed_by=HIRDIR, from_source=said)
    rows = {r.name: r.kind for r in fleet.queries().device_list(DeviceListRequest()).rows}
    assert rows == {"st1": "switch", "rtr1": "router", "blank1": "switch", "fw1": "firewall",
                    "new1": None}  # fmt: skip


def test_e49_the_list_filters_by_the_recognized_model() -> None:
    """E.49 #2, UI-009: ``model`` keeps the devices whose recognized model is that entry.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    fleet, catalog = _fleet()
    overview = OverviewQueries(fleet.uow, fleet.telemetry, QuerySettings(timezone="UTC"),
                               fleet.clock)  # fmt: skip
    found = overview.browse(DeviceScope(model=_hid(catalog, PID)), DeviceListRequest())
    assert ([r.name for r in found.rows], found.total) == (["blank1", "st1"], 2)
    hirdirs = overview.browse(DeviceScope(model=C9300_24P), DeviceListRequest())
    assert hirdirs.total == 0  # hirdir's declared model is no recognized one (E.46 #14)
    mixed = overview.browse(DeviceScope(model=_hid(catalog, ROUTER_PID)),
                            DeviceListRequest(search="blank"))  # fmt: skip
    assert mixed.total == 0  # every filter holds at once


def test_e49_no_copy_of_the_catalog_is_storage_trouble(monkeypatch: pytest.MonkeyPatch) -> None:
    """E.49 #4, blueprint 4.3: with no copy read yet, no row says "not found", and the filter fails.

    Args:
        monkeypatch: Makes every read of the catalog fail.

    Returns:
        None

    Raises:
        None
    """
    fleet, catalog = _fleet()

    def broken(_self: object) -> ModelCatalog:
        """Fail as a catalog row that can't be decoded does.

        Args:
            _self: The repository.

        Returns:
            ModelCatalog: Never.

        Raises:
            StorageError: Always.
        """
        raise StorageError("a stored catalog record is not valid", retryable=False)

    monkeypatch.setattr(type(fleet.uow().model_catalog), "load", broken)
    rows = {r.name: r for r in fleet.queries().device_list(DeviceListRequest()).rows}
    found = rows["rtr1"].observed_model
    assert found is not None
    assert (rows["rtr1"].observed_catalog_entry_hid, found.value, found.reason) == (
        None, None, "catalog not read")  # fmt: skip
    pid = rows["rtr1"].observed_pid
    assert pid is not None
    assert pid.value == ROUTER_PID  # what the device reports still shows
    overview = OverviewQueries(fleet.uow, fleet.telemetry, QuerySettings(timezone="UTC"),
                               fleet.clock)  # fmt: skip
    with pytest.raises(StorageError):
        overview.browse(DeviceScope(model=_hid(catalog, PID)), DeviceListRequest())


def test_e49_the_csv_carries_the_recognized_model() -> None:
    """E.49 #1, META-010: two information columns; empty cells where none is recognized.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    store = seeded()
    catalog = _keep_catalog(store.factory)
    store_hardware(store.factory, store.edge.id, "router")
    with store.factory() as uow:
        text = export_csv(load_export(uow, "all"), "devices")
    rows = {r["name"]: r for r in csv.DictReader(io.StringIO(text))}
    edge = rows["edge1.example.net"]
    assert (edge["observed_catalog_entry_hid"], edge["observed_model"]) == (
        str(_hid(catalog, ROUTER_PID)), f"Catalyst 8300 ({ROUTER_PID})")  # fmt: skip
    assert (rows["core9"]["observed_catalog_entry_hid"], rows["core9"]["observed_model"]) == (
        "", "")  # fmt: skip


def test_e49_the_api_takes_the_model_filter() -> None:
    """E.49 #1, #2, API-004: each row gives the model; ``model=`` filters; a bad key is 422.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    kit = ApiKit.create()
    catalog = _keep_catalog(kit.fleet.uow)
    store_hardware(kit.fleet.uow, kit.fleet.device("rtr1").id, "router")
    kit.fleet.device("new1")
    client = kit.socket_client(Role.VIEWER)
    rows = {r["name"]: r for r in client.get("/api/v1/devices").json()["rows"]}
    router = str(_hid(catalog, ROUTER_PID))
    assert rows["rtr1"]["observed_catalog_entry_hid"] == router
    assert rows["rtr1"]["observed_model"]["text"] == f"Catalyst 8300 ({ROUTER_PID})"
    assert rows["new1"]["observed_catalog_entry_hid"] is None
    found = client.get("/api/v1/devices", params={"model": router}).json()
    assert [r["name"] for r in found["rows"]] == ["rtr1"]
    assert client.get("/api/v1/devices", params={"model": "C8300"}).status_code == 422
