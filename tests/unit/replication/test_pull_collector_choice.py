"""The peer copies what a person chose for each collector (MPOS-003, MPOS-009, E.83).

Dependencies:
    pytest, the replication test kit.

Example:
    $ uv run pytest tests/unit/replication/test_pull_collector_choice.py
"""

from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path

from tests.contract import contract_samples as s
from tests.unit.replication.repl_testkit import FakePrimary, open_store, puller, seed
from vakr.domain.collector_choice import CollectorMode, chosen
from vakr.domain.inventory import API_MANAGED
from vakr.ports.clock import ManualClock

NOW = datetime(2026, 1, 5, 12, tzinfo=UTC)


def test_mpos_t09_a_choice_reaches_the_peer(tmp_path: Path) -> None:
    """MPOS-T09: a choice, its change and the collector's ID are on the peer after a pull.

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
    west = s.collector("west-poller", position="west")
    picked = chosen((), west.id, CollectorMode.OFF, NOW)
    device = s.device("branch1", tags=frozenset(), groups=frozenset(), collector_choices=picked)
    with pf() as uow:
        uow.collectors.add(west)
        uow.devices.add(device)
        uow.commit()
    assert puller(FakePrimary(pf), qf, record).pull_once() == "applied"
    with qf() as there:
        before = there.change_counter()
        assert there.devices.get(device.id).collector_choices == picked
    again = chosen(picked, west.id, CollectorMode.ON, NOW + timedelta(hours=1))
    with pf() as uow:
        uow.devices.update(replace(device, collector_choices=again), writer=API_MANAGED)
        uow.commit()
    assert puller(FakePrimary(pf), qf, record).pull_once() == "applied"
    with qf() as there:
        found = there.devices.get(device.id)
        assert (found.mode_at(west.id), found.choice_at(west.id).since) == (
            CollectorMode.ON, NOW + timedelta(hours=1))  # fmt: skip
        assert there.change_counter() == before + 1  # so the collector of the peer plans anew
    primary.close()
    peer.close()
