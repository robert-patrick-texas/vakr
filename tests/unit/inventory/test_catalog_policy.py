"""Policy rules and object sets match on the model that vakr recognizes (E.46 #14, E.49 #3, #4).

Requirement IDs: POLICY-003, POLICY-005, POLICY-006, META-001, META-016, SCHED-010; E.49 #3
and #4.

Dependencies:
    pytest; tests.unit.domain.test_observed_hardware (the stored sets); the example catalog.

Example:
    $ uv run pytest tests/unit/inventory/test_catalog_policy.py
"""

from pathlib import Path
from uuid import UUID

import pytest

from tests.simulators.snmp.hardware_dataset import ROUTER_PID
from tests.unit.domain.test_observed_hardware import sets
from tests.unit.inventory.inventory_fixtures import add_device
from tests.unit.inventory.source_bundles import CATALOG
from vakr.adapters.memory import memory_uow_factory
from vakr.adapters.memory.metadata_model_catalog import MemoryModelCatalogRepository
from vakr.cli.main import main
from vakr.domain.errors import StorageError
from vakr.domain.hardware import DeclaredHardware
from vakr.domain.ids import CollectorId, new_id
from vakr.domain.model_catalog import ModelCatalog, ModelIndex
from vakr.domain.source import FromSource
from vakr.inventory import catalog_watch
from vakr.inventory import service as service_module
from vakr.inventory.catalog_watch import CATALOG_RECHECK_S, CatalogWatch
from vakr.inventory.service import InventoryService
from vakr.inventory.source.bundle import read_bundle
from vakr.policy.facts import InterfaceFacts
from vakr.policy.facts_hardware import hardware_facts
from vakr.policy.object_sets_file import load_sets
from vakr.policy.object_sets_match import choose_sets
from vakr.policy.rules import Policy
from vakr.ports.clock import SystemClock


def _catalog() -> ModelCatalog:
    """Return the contract's example catalog.

    Args:
        None

    Returns:
        ModelCatalog: The catalog.

    Raises:
        None
    """
    found = read_bundle(CATALOG.read_bytes()).catalog
    assert found is not None
    return found


def _router(catalog: ModelCatalog) -> UUID:
    """Return the example router's catalog entry.

    Args:
        catalog: The catalog.

    Returns:
        UUID: Its key.

    Raises:
        None
    """
    return next(e.hid for e in catalog.entries if e.pid == ROUTER_PID)


def test_e49_the_fact_is_the_recognized_model_never_hirdirs() -> None:
    """E.49 #3, E.46 #14: filled by E.47 #3's rule from what the device reports, else unknown.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    catalog = _catalog()
    index, other = ModelIndex(catalog), UUID(int=7)
    said = FromSource("r1", hardware=DeclaredHardware(catalog_entry_hid=other))
    facts = hardware_facts(said, sets("router"), index)
    assert facts.observed_catalog_entry_hid == str(_router(catalog))
    assert facts.catalog_entry_hid == str(other)  # each fact keeps its one meaning
    assert hardware_facts(said, sets("router")).observed_catalog_entry_hid is None
    assert hardware_facts(said, {}, index).observed_catalog_entry_hid is None  # never read
    seen = index.recognize(ROUTER_PID, None).entry
    assert seen is not None
    assert seen.hid == _router(catalog)  # the same rule as the hardware view's


def test_e49_an_object_set_matches_the_recognized_model() -> None:
    """E.49 #3, POLICY-005: a set's ``match`` takes the fact; an unknown model matches nothing.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    hid = str(_router(_catalog()))
    rules = load_sets({"r.toml": (
        '[[object_sets]]\nname = "routers"\nclass = "inventory"\n'
        f'match = {{ observed_catalog_entry_hid = ["{hid}"] }}\n'
        'objects = [{ name = "o", oid = "1.3.6.1.2.1.47.1.1.1.1.11", table = true }]\n'
    )})  # fmt: skip
    known = hardware_facts(FromSource("r1"), sets("router"), ModelIndex(_catalog()))
    unknown = hardware_facts(FromSource("r1"), sets("router"))
    taken = [choose_sets(InterfaceFacts("r1", hardware=h), rules, Policy())[0].taken
             for h in (known, unknown)]  # fmt: skip
    assert taken == [True, False]


def test_e49_explain_shows_the_recognized_model(capsys: pytest.CaptureFixture[str],
                                                tmp_path: Path) -> None:  # fmt: skip
    """POLICY-006, E.49 #3: a rule on the fact, and ``explain`` names the fact's value.

    Args:
        capsys: Pytest output capture.
        tmp_path: Configuration directory and scratch files.

    Returns:
        None

    Raises:
        None
    """
    facts, rules = tmp_path / "facts.toml", tmp_path / "rules.toml"
    facts.write_text('[[interfaces]]\ndevice = { name = "core-1.example.net", '
                     'observed_catalog_entry_hid = "m-1" }\n'
                     'interface = { ifname = "Te1/1/1" }\n')  # fmt: skip
    rules.write_text('[[interface_policy.rules]]\nname = "model"\naction = "exclude"\n'
                     'match = { observed_catalog_entry_hid = ["m-1"] }\n')  # fmt: skip
    common = ["--config-dir", str(tmp_path)]
    assert (
        main(["policy", "explain", "--facts", str(facts), "--policies", str(rules), *common]) == 0
    )
    out = capsys.readouterr().out
    assert 'match observed_catalog_entry_hid: "m-1" matches m-1' in out
    assert "decision: suppressed" in out


def test_e49_the_collector_reads_the_catalog_again_when_due() -> None:
    """E.49 #4: read once, then at most every CATALOG_RECHECK_S; a new index only on a change.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    factory, now = memory_uow_factory(), [0.0]
    watch = CatalogWatch(lambda: now[0])
    with factory() as uow:
        assert watch.changed(uow) is not None  # the first read
        assert watch.changed(uow) is None
        uow.model_catalog.replace(_catalog())
        uow.commit()
    with factory() as uow:
        now[0] = CATALOG_RECHECK_S - 1
        assert watch.changed(uow) is None  # not due yet
        now[0] = CATALOG_RECHECK_S
        found = watch.changed(uow)
        assert found is not None
        assert found.catalog == uow.model_catalog.load()
        now[0] = 2 * CATALOG_RECHECK_S
        assert watch.changed(uow) is None  # due, and the same


def test_e49_a_new_catalog_moves_the_change_counter_once(monkeypatch: pytest.MonkeyPatch) -> None:
    """E.49 #4, SCHED-010: one re-plan for a new catalog, and plans carry the recognized model.

    Args:
        monkeypatch: Reads the catalog at every check.

    Returns:
        None

    Raises:
        None
    """
    monkeypatch.setattr(catalog_watch, "CATALOG_RECHECK_S", 0.0)
    factory = memory_uow_factory()
    service = InventoryService(factory, new_id(CollectorId), Policy(), SystemClock())
    first = service.change_counter()
    assert service.change_counter() == first
    with factory() as uow:
        uow.model_catalog.replace(_catalog())
        uow.commit()
    assert service.change_counter() == first + 1
    assert service.change_counter() == first + 1
    service.replace_policy(Policy())
    models = service._inputs.models  # a reload keeps the catalog
    assert models is not None
    assert models.catalog == _catalog()


def test_e49_a_plan_before_the_change_counter_uses_the_catalog(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """E.49 #4: ``vakr collector once`` plans before any change_counter, with the catalog.

    Args:
        monkeypatch: Catches the inputs that the plan is built from.

    Returns:
        None

    Raises:
        None
    """
    factory = memory_uow_factory()
    with factory() as uow:
        uow.model_catalog.replace(_catalog())
        uow.commit()
    device, seen = add_device(factory), []
    monkeypatch.setattr(service_module, "build_plan",
                        lambda _u, _d, inputs, _c, _m: seen.append(inputs.models))  # fmt: skip
    service = InventoryService(factory, new_id(CollectorId), Policy(), SystemClock())
    service.poll_plan(device.id)
    assert seen[0] is not None
    assert seen[0].catalog == _catalog()


def test_e49_a_catalog_that_cant_be_read_keeps_the_last_copy(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    """E.49 #4: a failed read keeps the last copy, warns once, and planning goes on.

    Args:
        monkeypatch: Makes the catalog's read fail.
        caplog: Catches the warning.

    Returns:
        None

    Raises:
        None
    """

    def fail(_self: MemoryModelCatalogRepository) -> ModelCatalog:
        """Fail as a stored record that is not valid does.

        Args:
            _self: The repository.

        Returns:
            ModelCatalog: Never.

        Raises:
            StorageError: Always.
        """
        raise StorageError("a stored catalog record is not valid", retryable=False)

    factory, now = memory_uow_factory(), [0.0]
    watch = CatalogWatch(lambda: now[0])
    with factory() as uow:
        last = watch.index(uow)
        monkeypatch.setattr(MemoryModelCatalogRepository, "load", fail)
        now[0] = CATALOG_RECHECK_S
        assert watch.index(uow) is last  # the last copy stays
        assert CatalogWatch().changed(uow) is None  # nothing read yet: no catalog
    service = InventoryService(factory, new_id(CollectorId), Policy(), SystemClock())
    service.change_counter()
    service.change_counter()  # no StorageError: the collector still plans
    unread = [r for r in caplog.records if getattr(r, "event_id", "") == "inventory.catalog_unread"]
    assert len(unread) == 3  # once for each of the three watches, not once a call
