"""What the collector gives the client and the puller of the other node (MPOS-013, E.90 #6, #8).

Each rule has a test of its own elsewhere. These hold that the running collector uses it: without
its ID no node would ever hear that it is retired, and without this node's own collector a refusal
would tell a person to retire that one.

Dependencies:
    pytest; tests.unit.query.query_testkit: The fleet.

Safety:
    In-memory stores and a partner that is a stub; no network.

Example:
    $ uv run pytest tests/unit/app/collector/test_col_partner_wiring.py
"""

from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from tests.unit.query.query_testkit import Fleet
from vakr.app.collector import observation_loop
from vakr.app.collector.replication_loop import partner_client
from vakr.cli import cmd_tls, node_support
from vakr.config.loader import EffectiveConfig
from vakr.domain.ids import CollectorId, new_id
from vakr.replication.observation_pull import ObservationPullError

URL = "https://vakr-west.example.net"


def parts_of(tmp_path: Path, fleet: Fleet, role: str) -> Any:
    """Return the parts of the collector East that the pulls read.

    Args:
        tmp_path: The state directory.
        fleet: Its metadata.
        role: The node's role.

    Returns:
        Any: The parts.

    Raises:
        None
    """
    key = "primary_url" if role == "peer" else "peer_url"
    (tmp_path / "replication").mkdir(exist_ok=True)
    return SimpleNamespace(
        paths=SimpleNamespace(state_dir=tmp_path, secrets_dir=tmp_path), uow_factory=fleet.uow,
        config=EffectiveConfig({"node": {"role": role, "position": "east", key: URL}}),
        collector=fleet.collectors["east"],
        telemetry=SimpleNamespace(writer=SimpleNamespace(write_replicated=None)))  # fmt: skip


def test_mpos013_the_collector_says_its_id_to_the_other_node(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """MPOS-012, MPOS-013, E.90 #8: on a peer and on a primary; both pulls use this client.

    Args:
        tmp_path: The state directory.
        monkeypatch: Takes note of what the client gets.

    Returns:
        None

    Raises:
        None
    """
    fleet, made = Fleet(("east",)), list[tuple[Any, ...]]()
    monkeypatch.setattr(node_support, "read_token", lambda _path: "t")
    monkeypatch.setattr(cmd_tls, "build_egress_settings", lambda *_: None)
    monkeypatch.setattr(node_support, "PartnerClient", lambda *given: made.append(given))
    for role in ("peer", "primary"):
        partner_client(parts_of(tmp_path, fleet, role))
    assert [(given[0], given[-1]) for given in made] == [(URL, fleet.collectors["east"].id)] * 2


def test_mpos013_the_refusal_of_a_third_collector_never_names_this_node(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """MPOS-013, E.90 #6: through the pull of the running collector of a primary.

    Args:
        tmp_path: The state directory.
        monkeypatch: Gives the pull a partner that serves a third collector.

    Returns:
        None

    Raises:
        None
    """
    fleet, third = Fleet(("east", "west")), str(new_id(CollectorId))
    north = {"id": third, "name": "north", "position": "north", "oldest_seq": 1, "newest_seq": 9}
    state = {"role": "peer", "position": "north", "collectors": [north]}
    partner = SimpleNamespace(base_url=URL, get_json=lambda _path, _query=None: state)
    monkeypatch.setattr(observation_loop, "partner_client", lambda _parts: partner)
    service: Any = SimpleNamespace(parts=parts_of(tmp_path, fleet, "primary"), clock=fleet.clock)
    pacer: Any = SimpleNamespace(budget=lambda _service: 100)
    with pytest.raises(ObservationPullError, match="first run `sudo vakr collector retire west`"):
        observation_loop._pull(service, pacer, None)
