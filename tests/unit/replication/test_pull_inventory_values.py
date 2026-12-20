"""The object-set store reaches the peer, and its pruned history leaves it (MPOS-003, ADR-038).

Each read reaches it with the address and hirdir key that it was made with (E.46 #59).

Dependencies:
    pytest; tests.unit.replication.repl_testkit; the SQLite metadata adapter.

Example:
    $ uv run pytest tests/unit/replication/test_pull_inventory_values.py
"""

from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import UUID

import pytest

from tests.contract.contract_model_catalog import C9300, CATALOG, CISCO
from tests.unit.replication.repl_testkit import FakePrimary, open_store, puller, seed
from vakr.domain.model_catalog import ModelCatalog, ordered
from vakr.domain.object_sets import MAX_CHANGES_PER_DEVICE, SYSTEM_SET
from vakr.domain.set_values import ReadOutcome, SetRead, SetValue
from vakr.ports.clock import ManualClock

NOW = datetime(2026, 12, 1, 12, tzinfo=UTC)


@pytest.fixture
def pair(tmp_path: Path):
    """A seeded primary and an empty peer.

    Args:
        tmp_path: Where the databases live.

    Returns:
        tuple: Primary factory, peer factory, seeded IDs, and the pull record path.

    Raises:
        None
    """
    primary, pf = open_store(tmp_path / "east.db")
    peer, qf = open_store(tmp_path / "west.db")
    ids = seed(pf, ManualClock(NOW))
    yield pf, qf, ids, tmp_path / "pull.json"
    primary.close()
    peer.close()


def _read_name(factory, device, n: int) -> None:
    """Store a read of the system group with the name ``sw<n>``.

    Args:
        factory: The primary's factory.
        device: The device's ID.
        n: The read's number; also minutes after ``NOW``.

    Returns:
        None

    Raises:
        None
    """
    at = NOW + timedelta(minutes=n)
    with factory() as uow:
        read = SetRead(device, SYSTEM_SET, at, ReadOutcome.COMPLETE, poll_address="192.0.2.1",
                       hid=UUID(int=n + 1))  # fmt: skip
        uow.inventory_values.replace_set(
            read, [SetValue(device, SYSTEM_SET, "sys_name", "0", f"sw{n}", at)], source="discovery"
        )
        uow.commit()


def test_mpos003_the_store_and_its_history_reach_the_peer(pair) -> None:
    """MPOS-003, ADR-038: values, reads and history copy; what the primary pruned goes.

    Args:
        pair: The stores.

    Returns:
        None

    Raises:
        None
    """
    pf, qf, ids, record = pair
    device = ids["device"]
    for n in range(3):
        _read_name(pf, device, n)
    assert puller(FakePrimary(pf), qf, record).pull_once() == "applied"
    with pf() as a, qf() as b:
        assert b.inventory_values.sets([device]) == a.inventory_values.sets([device])
        assert b.inventory_values.history(device) == a.inventory_values.history(device)
        assert len(b.inventory_values.history(device)) == 2
        read = b.inventory_values.sets([device])[device][SYSTEM_SET].read
        assert (read.poll_address, read.hid) == ("192.0.2.1", UUID(int=3))  # E.46 #59
    for n in range(3, MAX_CHANGES_PER_DEVICE + 6):
        _read_name(pf, device, n)
    assert puller(FakePrimary(pf), qf, record).pull_once() == "applied"
    with pf() as a, qf() as b:
        kept = b.inventory_values.history(device)
        assert kept == a.inventory_values.history(device)
        assert len(kept) == MAX_CHANGES_PER_DEVICE


def test_mpos003_the_model_catalog_reaches_the_peer(pair) -> None:
    """MPOS-003, E.47 #1: the catalog copies to the peer, and a smaller one replaces it there.

    Args:
        pair: The stores.

    Returns:
        None

    Raises:
        None
    """
    pf, qf, _, record = pair
    for catalog in (CATALOG, ModelCatalog((CISCO,), (C9300,))):
        with pf() as uow:
            uow.model_catalog.replace(catalog)
            uow.commit()
        assert puller(FakePrimary(pf), qf, record).pull_once() == "applied"
        with qf() as peer:
            assert peer.model_catalog.load() == ordered(catalog)
