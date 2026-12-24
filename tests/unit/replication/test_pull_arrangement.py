"""The peer copies a site's order of devices and the display settings (MPOS-003, E.60 #19, #20).

Dependencies:
    pytest, the replication test kit.

Example:
    $ uv run pytest tests/unit/replication/test_pull_arrangement.py
"""

from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path

from tests.contract import contract_samples as s
from tests.unit.replication.repl_testkit import FakePrimary, open_store, puller, seed
from vakr.domain.display import Moves
from vakr.domain.site_order import DevicePlace
from vakr.ports.clock import ManualClock

NOW = datetime(2026, 1, 5, 12, tzinfo=UTC)


def test_mpos003_the_order_and_the_settings_reach_the_peer(tmp_path: Path) -> None:
    """MPOS-003, E.60: a place, its removal, and the settings are on the peer after a pull.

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
    site = s.site("Waco", code="WAC1", tags=frozenset())
    first, second = (s.device(n, tags=frozenset(), groups=frozenset(), site_id=site.id)
                     for n in ("waco1", "waco2"))  # fmt: skip
    with pf() as uow:
        uow.sites.add(site)
        uow.devices.add(first)
        uow.devices.add(second)
        uow.places.put([DevicePlace(first.id, site.id, 1, True),
                        DevicePlace(second.id, site.id, 2)])  # fmt: skip
        uow.display.save(replace(uow.display.get(), moves=Moves.MS_10, updated_at=NOW))
        uow.commit()
    assert puller(FakePrimary(pf), qf, record).pull_once() == "applied"
    with pf() as here, qf() as there:
        assert there.places.list_all(limit=9) == here.places.list_all(limit=9)
        assert len(there.places.list_all(limit=9)) == 2
        assert there.display.get() == here.display.get()
    with pf() as uow:
        uow.places.put([DevicePlace(first.id, site.id)])
        uow.commit()
    assert puller(FakePrimary(pf), qf, record).pull_once() == "applied"
    with qf() as there:
        assert [p.device_id for p in there.places.list_all(limit=9)] == [second.id]
    primary.close()
    peer.close()
