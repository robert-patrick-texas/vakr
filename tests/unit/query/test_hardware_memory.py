"""What is recognized of a device is derived once for each read of it (E.61 #23, E.49 #4).

Dependencies:
    pytest; tests.unit.query.query_testkit, hardware_testkit.

Example:
    $ uv run pytest tests/unit/query/test_hardware_memory.py
"""

from datetime import timedelta

import pytest

from tests.unit.inventory.source_bundles import CATALOG
from tests.unit.query.hardware_testkit import count_reads, store_hardware
from tests.unit.query.query_testkit import NOW, Fleet
from vakr.domain.ids import DeviceId
from vakr.domain.model_catalog import ModelCatalog
from vakr.inventory.catalog_watch import CATALOG_RECHECK_S, CatalogWatch
from vakr.inventory.source.bundle import read_bundle
from vakr.query.hardware_memory import HardwareMemory


def _fleet() -> Fleet:
    """Build a router, a stack, and a device that was never read, with a catalog.

    Args:
        None

    Returns:
        Fleet: The fleet.

    Raises:
        None
    """
    fleet = Fleet()
    store_hardware(fleet.uow, fleet.device("rtr1").id, "router")
    store_hardware(fleet.uow, fleet.device("st1").id, "stack3")
    fleet.device("new1")
    _keep(fleet, read_bundle(CATALOG.read_bytes()).catalog)
    return fleet


def _keep(fleet: Fleet, catalog: ModelCatalog | None) -> None:
    """Store a catalog in the place of the last one.

    Args:
        fleet: The fleet.
        catalog: The catalog; ``None`` for an empty one.

    Returns:
        None

    Raises:
        None
    """
    with fleet.uow() as uow:
        uow.model_catalog.replace(catalog or ModelCatalog((), ()))
        uow.commit()


def _seen(fleet: Fleet, memory: HardwareMemory) -> dict[str, tuple[str | None, str]]:
    """Return each device's type and what its row says of the model.

    Args:
        fleet: The fleet.
        memory: The memory.

    Returns:
        dict[str, tuple[str | None, str]]: By device name.

    Raises:
        None
    """
    with fleet.uow() as uow:
        devices = {d.id: d.name for d in fleet.meta.tables["device"].values()}
        found = memory.of(uow, list(devices))
    return {devices[key]: (s.type, s.cells["observed_model"].text) for key, s in found.items()}


def test_e61_23_a_device_is_read_again_only_after_a_new_read(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """E.61 #23: the second answer reads no value; a new read of one device reads that one.

    Args:
        monkeypatch: Counts the reads of object sets.

    Returns:
        None

    Raises:
        None
    """
    fleet, memory = _fleet(), HardwareMemory()
    calls = count_reads(monkeypatch)
    first = _seen(fleet, memory)
    assert first["rtr1"][0] is not None
    assert first["new1"] == (None, "—")
    assert (_seen(fleet, memory), calls) == (first, [3])
    router = next(d for d in fleet.meta.tables["device"].values() if d.name == "rtr1")
    store_hardware(fleet.uow, router.id, "stack3", at=NOW)
    calls.clear()
    second = _seen(fleet, memory)
    assert (second["rtr1"], second["st1"]) == (first["st1"], first["st1"])
    assert calls == [1]


def test_e49_4_a_new_catalog_is_used_as_soon_as_it_is_read() -> None:
    """E.49 #4, E.61 #23: what was recognized with the last catalog does not outlive it.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    fleet, clock = _fleet(), [0.0]
    memory = HardwareMemory(CatalogWatch(lambda: clock[0]))
    first = _seen(fleet, memory)
    _keep(fleet, None)
    assert _seen(fleet, memory) == first  # the catalog is read at most every 5 minutes
    clock[0] += CATALOG_RECHECK_S + 1
    assert {kind for kind, _ in _seen(fleet, memory).values()} == {None}


def test_e61_23_the_memory_is_bounded() -> None:
    """E.29, E.61 #23: it holds the devices of one inventory, and answers the same without one.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    fleet = _fleet()
    small, large = HardwareMemory(most=1), HardwareMemory()
    for minute in range(3):
        assert _seen(fleet, small) == _seen(fleet, large)
        assert (len(small._seen), len(large._seen)) == (1, 3)
        device = DeviceId(next(iter(fleet.meta.tables["device"])))
        shape = "router" if minute % 2 else "stack3"
        with fleet.uow():
            store_hardware(fleet.uow, device, shape, at=NOW + timedelta(minutes=minute))
