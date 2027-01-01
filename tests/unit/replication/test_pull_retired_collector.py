"""The peer copies a retired collector, and the new one of its name (MPOS-003, MPOS-012, E.89).

Dependencies:
    pytest, the replication test kit.

Example:
    $ uv run pytest tests/unit/replication/test_pull_retired_collector.py
"""

from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest

from tests.contract import contract_samples as s
from tests.unit.replication.repl_testkit import FakePrimary, open_store, puller, seed
from vakr.app.collector.observation_loop import register_partner
from vakr.domain.catalog import Collector
from vakr.domain.collector_choice import CollectorMode, chosen
from vakr.domain.collector_retirement import restored, retired
from vakr.domain.errors import ValidationError
from vakr.inventory.reads import all_collectors, expected_collectors
from vakr.ports.clock import ManualClock
from vakr.replication.metadata_pull import PullError

NOW = datetime(2026, 1, 5, 12, tzinfo=UTC)
OLD_NAME = "west (retired 2026-01-05)"


def names(factory: Callable[[], Any], read: Callable[[Any], tuple[Collector, ...]]) -> list[str]:
    """Return the names of a store's collectors.

    Args:
        factory: Opens units of work.
        read: ``expected_collectors`` or ``all_collectors``.

    Returns:
        list[str]: The names.

    Raises:
        None
    """
    with factory() as uow:
        return [c.name for c in read(uow)]


def change(factory: Callable[[], Any], record: Collector) -> Collector:
    """Store a changed collector on the primary.

    Args:
        factory: Opens units of work.
        record: The collector.

    Returns:
        Collector: The stored record.

    Raises:
        None
    """
    with factory() as uow:
        stored = uow.collectors.update(record, writer=record.managed_by)
        uow.commit()
    return stored


def test_mpos012_a_renamed_record_and_a_new_one_of_its_name_in_one_pull(
    tmp_path: Path,
) -> None:
    """MPOS-012, MPOS-003: whatever the order of their IDs, and back again after a restore.

    Args:
        tmp_path: Directory for the databases.

    Returns:
        None

    Raises:
        None
    """
    primary, pf = open_store(tmp_path / "east.db")
    peer, qf = open_store(tmp_path / "west.db")
    record = tmp_path / "pull.json"
    seed(pf, ManualClock(NOW))
    later = s.collector("west", starts=CollectorMode.OFF)  # the new one's ID sorts first
    west = s.collector("west")
    device = s.device("branch1", tags=frozenset(), groups=frozenset(),
                      collector_choices=chosen((), west.id, CollectorMode.PING, NOW))  # fmt: skip
    with pf() as uow:
        uow.collectors.add(west)
        uow.devices.add(device)
        uow.commit()
    assert puller(FakePrimary(pf), qf, record).pull_once() == "applied"
    gone = change(pf, retired(west, NOW, NOW.date(), ()))
    with pf() as uow:
        uow.collectors.add(later)
        uow.commit()
    with qf() as there:
        before = there.change_counter()
    assert puller(FakePrimary(pf), qf, record).pull_once() == "applied"
    with qf() as there:
        assert there.collectors.get(west.id) == gone
        assert there.collectors.get_by_name("west") == later
        assert there.devices.get(device.id).mode_at(west.id) is CollectorMode.PING  # it waits
        assert there.change_counter() > before  # so the collector of the peer plans anew
    assert OLD_NAME not in names(qf, expected_collectors)

    other = change(pf, retired(later, NOW, NOW.date(), {OLD_NAME}))
    change(pf, restored(gone))
    assert puller(FakePrimary(pf), qf, record).pull_once() == "applied"
    with qf() as there:
        assert there.collectors.get_by_name("west").id == west.id
        assert there.collectors.get(later.id) == other
    primary.close()
    peer.close()


def test_mpos012_a_node_built_again_gets_in_once_the_old_one_is_retired(tmp_path: Path) -> None:
    """MPOS-012, E.89: it registered itself under the old name, and both ways open at the retiring.

    Args:
        tmp_path: Directory for the databases.

    Returns:
        None

    Raises:
        None
    """
    primary, pf = open_store(tmp_path / "east.db")
    peer, qf = open_store(tmp_path / "west.db")
    record = tmp_path / "pull.json"
    seed(pf, ManualClock(NOW))
    old, new = s.collector("west"), s.collector("west")
    for factory, collector in ((pf, old), (qf, new)):
        with factory() as uow:
            uow.collectors.add(collector)
            uow.commit()
    source = {"id": new.id, "name": "west", "position": "west"}
    with pytest.raises(PullError, match="west"):
        puller(FakePrimary(pf), qf, record).pull_once()
    with pytest.raises(ValidationError, match="vakr collector retire west"):
        register_partner(pf, source)
    change(pf, retired(old, NOW, NOW.date(), ()))
    assert puller(FakePrimary(pf), qf, record).pull_once() == "applied"  # before it registers
    register_partner(pf, source)
    assert puller(FakePrimary(pf), qf, record).pull_once() == "applied"
    for factory in (pf, qf):
        assert "west" in names(factory, expected_collectors)
        assert OLD_NAME in names(factory, all_collectors)
        with factory() as uow:
            assert uow.collectors.get_by_name("west").id == new.id
    register_partner(pf, {"id": old.id, "name": "west", "position": "west"})  # known: no change
    assert len(names(pf, all_collectors)) == len(names(qf, all_collectors))
    primary.close()
    peer.close()
