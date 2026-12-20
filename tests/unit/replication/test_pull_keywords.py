"""The peer copies the description keywords whole (MPOS-003, META-012, E.48 #18).

Dependencies:
    pytest; tests.unit.replication.repl_testkit; tests.contract keyword samples.

Example:
    $ uv run pytest tests/unit/replication/test_pull_keywords.py
"""

from datetime import UTC, datetime
from pathlib import Path

import pytest

from tests.contract.contract_keywords import keyword
from tests.unit.replication.repl_testkit import FakePrimary, open_store, puller, seed
from vakr.domain.enums import InterestClass
from vakr.domain.keywords import MatchKind
from vakr.ports.clock import ManualClock

NOW = datetime(2026, 1, 5, 12, tzinfo=UTC)


@pytest.fixture
def pair(tmp_path: Path):
    """A seeded primary and an empty peer.

    Args:
        tmp_path: Where the databases live.

    Returns:
        tuple: Primary factory, peer factory, and the pull record path.

    Raises:
        None
    """
    primary, pf = open_store(tmp_path / "east.db")
    peer, qf = open_store(tmp_path / "west.db")
    seed(pf, ManualClock(NOW))
    yield pf, qf, tmp_path / "pull.json"
    primary.close()
    peer.close()


def test_mpos003_keywords_reach_the_peer_and_a_removal_too(pair) -> None:
    """MPOS-003, E.48 #18: added keywords copy to the peer; a removed one goes there too.

    Args:
        pair: The stores.

    Returns:
        None

    Raises:
        None
    """
    pf, qf, record = pair
    shut = keyword(1, "shutdown", MatchKind.CONTAINS, interest=InterestClass.IGNORED)
    with pf() as uow:
        uow.keywords.add(shut)
        uow.keywords.add(keyword(2, "spare"))
        uow.commit()
    assert puller(FakePrimary(pf), qf, record).pull_once() == "applied"
    with qf() as peer:
        assert [k.text for k in peer.keywords.list_all(limit=10)] == ["shutdown", "spare"]
    with pf() as uow:
        uow.keywords.delete(shut.id)
        uow.commit()
    assert puller(FakePrimary(pf), qf, record).pull_once() == "applied"
    with qf() as peer:
        assert [k.text for k in peer.keywords.list_all(limit=10)] == ["spare"]
