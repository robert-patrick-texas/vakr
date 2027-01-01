"""The primary takes the peer's discoveries of devices that it does not read (MPOS-010, E.84).

Dependencies:
    tests.unit.replication.walk_testkit: Two nodes and one device.

Example:
    $ uv run pytest tests/unit/replication/test_handover.py
"""

import logging
from datetime import timedelta
from pathlib import Path
from typing import Any

import pytest

from tests.contract import contract_samples as s
from tests.unit.replication.walk_testkit import DOWN, UP, TwoNodes, unreachable
from vakr.domain.collector_choice import CollectorMode, chosen
from vakr.domain.enums import InterfaceLifecycle
from vakr.domain.errors import StorageError
from vakr.domain.object_sets import ENTITY_SET, STACKWISE_SET, SYSTEM_SET

MINUTE = timedelta(minutes=1)
ACTIVE, INACTIVE = InterfaceLifecycle.ACTIVE, InterfaceLifecycle.INACTIVE


@pytest.mark.parametrize("mode", [CollectorMode.OFF, CollectorMode.PING])
def test_mpos010_the_primary_takes_the_walk_of_the_peer(
    tmp_path: Path, mode: CollectorMode
) -> None:
    """MPOS-010, DISC-002: interfaces, status and hardware cross; West's own store stays as it was.

    Args:
        tmp_path: West's state directory.
        mode: What East asks of the device.

    Returns:
        None

    Raises:
        None
    """
    nodes = TwoNodes(tmp_path, mode)
    nodes.walk(Gi1=UP, Gi2=DOWN)
    with nodes.at_west() as uow:
        assert uow.inventory_values.sets([nodes.device.id]) == {}
    assert nodes.ports() == {}
    nodes.pull()
    ports = nodes.ports()
    assert {n: (i.if_index, i.lifecycle) for n, i in ports.items()} == {
        "Gi1": (1, ACTIVE), "Gi2": (2, INACTIVE)}  # fmt: skip
    assert set(nodes.sets()) == {SYSTEM_SET, ENTITY_SET, STACKWISE_SET}
    nodes.pull()  # the same list again: nothing to take
    assert nodes.partner.asked == [f"walks/{nodes.device.id}"]
    nodes.clock.advance(timedelta(seconds=3600))
    nodes.walk(Gi1=UP, Gi2=UP)
    nodes.pull()
    again = nodes.ports()
    assert {n: i.id for n, i in again.items()} == {n: i.id for n, i in ports.items()}
    assert again["Gi2"].lifecycle is ACTIVE


def test_mpos010_a_device_that_the_primary_reads_is_its_own(tmp_path: Path) -> None:
    """MPOS-010, ADR-024: after On at East, a walk that West still has is not taken.

    Args:
        tmp_path: West's state directory.

    Returns:
        None

    Raises:
        None
    """
    nodes = TwoNodes(tmp_path)
    nodes.walk(Gi1=UP)
    on = chosen(nodes.device.collector_choices, nodes.east.id, CollectorMode.ON, s.T0)
    nodes.change(nodes.at_east, collector_choices=on)
    nodes.pull([[s.status(nodes.device.id, s.interface(nodes.device.id).id, nodes.west.id,
                          nodes.clock.now_utc())]])  # fmt: skip
    assert nodes.partner.asked == []
    assert nodes.ports() == {}
    nodes.change(nodes.at_west, collector_choices=on)  # the copy of the metadata
    nodes.peer.devices()
    assert nodes.store.newest() == {}  # and West forgets the walk


def test_mpos010_a_walk_at_another_address_says_nothing(tmp_path: Path) -> None:
    """E.46 #39, MPOS-010: East has a new address; West's walk of the old one is not applied.

    Args:
        tmp_path: West's state directory.

    Returns:
        None

    Raises:
        None
    """
    nodes = TwoNodes(tmp_path)
    nodes.walk(Gi1=UP)
    nodes.change(nodes.at_east, poll_address="192.0.2.77")
    nodes.pull()
    nodes.pull()
    assert nodes.ports() == {}
    assert len(nodes.partner.asked) == 1  # asked for once, not at each pull


def _bad_checksum(doc: dict[str, Any]) -> None:
    """Change a value behind the checksum's back.

    Args:
        doc: The answer.

    Returns:
        None

    Raises:
        None
    """
    doc["walk"]["found"]["interfaces"][0]["if_name"] = "Gi9"


@pytest.mark.parametrize(("spoil", "asked"), [(_bad_checksum, 1), (unreachable, 2)],
                         ids=["checksum", "busy"])  # fmt: skip
def test_mpos010_a_walk_that_fails_ends_no_pull(
    tmp_path: Path, caplog: pytest.LogCaptureFixture, spoil: Any, asked: int
) -> None:
    """MPOS-006, MPOS-010: a bad walk is refused once, and a busy partner is asked again.

    Args:
        tmp_path: West's state directory.
        caplog: Captures the warning.
        spoil: What goes wrong.
        asked: How often two pulls ask for the walk.

    Returns:
        None

    Raises:
        None
    """
    nodes = TwoNodes(tmp_path)
    nodes.walk(Gi1=UP)
    nodes.partner.spoil = spoil
    with caplog.at_level(logging.WARNING):
        nodes.pull()
        nodes.pull()
    assert nodes.ports() == {}
    assert len(nodes.partner.asked) == asked
    assert "cannot take the discovery of device" in caplog.text
    nodes.partner.spoil = None
    nodes.clock.advance(timedelta(seconds=60))
    nodes.walk(Gi1=UP)
    nodes.pull()
    assert set(nodes.ports()) == {"Gi1"}


def test_mpos010_a_walk_taken_by_half_is_taken_again(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """MPOS-010: the store fails after the interfaces; the next pull takes the whole walk.

    Args:
        tmp_path: West's state directory.
        monkeypatch: Fails the write of the sets once.

    Returns:
        None

    Raises:
        None
    """
    nodes = TwoNodes(tmp_path)
    nodes.walk(Gi1=UP)

    def locked(*_args: object) -> None:
        """Fail as a locked database.

        Args:
            *_args: Unused.

        Returns:
            None

        Raises:
            StorageError: Always.
        """
        raise StorageError("metadata.db is locked", retryable=True)

    with monkeypatch.context() as once:
        once.setattr(nodes.primary, "record_sets", locked)
        nodes.pull()
    assert nodes.sets() == {}
    nodes.pull()
    assert SYSTEM_SET in nodes.sets()
    assert set(nodes.ports()) == {"Gi1"}


def test_e84_up_and_down_follow_the_polls_of_the_peer(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """E.6, E.84: West's status records move the lifecycle; a store that fails loses none.

    Args:
        tmp_path: West's state directory.
        monkeypatch: Fails one write.

    Returns:
        None

    Raises:
        None
    """
    nodes = TwoNodes(tmp_path)
    nodes.walk(Gi1=UP)
    nodes.pull()
    port = nodes.ports()["Gi1"]
    nodes.clock.advance(timedelta(seconds=300))
    fell = s.status(nodes.device.id, port.id, nodes.west.id, nodes.clock.now_utc())

    def locked(*_args: object) -> None:
        """Fail as a locked database.

        Args:
            *_args: Unused.

        Returns:
            None

        Raises:
            StorageError: Always.
        """
        raise StorageError("metadata.db is locked", retryable=True)

    with monkeypatch.context() as once:
        once.setattr(nodes.primary, "record_stage1_status", locked)
        nodes.pull([[fell]])
    assert nodes.ports()["Gi1"].lifecycle is ACTIVE
    nodes.pull()  # no new record: the noted one counts
    found = nodes.ports()["Gi1"]
    assert (found.lifecycle, found.inactive_since) == (INACTIVE, fell.timestamp)


def test_e84_a_status_newer_than_the_walk_counts_after_it(tmp_path: Path) -> None:
    """E.6, E.84: the port fell after West walked it, and East takes the walk last: it is down.

    Args:
        tmp_path: West's state directory.

    Returns:
        None

    Raises:
        None
    """
    nodes = TwoNodes(tmp_path)
    nodes.walk(Gi1=UP)
    nodes.pull()
    port = nodes.ports()["Gi1"]
    nodes.clock.advance(timedelta(seconds=3600))
    nodes.walk(Gi1=UP)
    nodes.partner.spoil = unreachable  # this pull gets the observations, and not the walk
    at = nodes.clock.now_utc() + MINUTE
    nodes.clock.advance(timedelta(seconds=90))
    nodes.pull([[s.status(nodes.device.id, port.id, nodes.west.id, at)]])
    assert nodes.ports()["Gi1"].lifecycle is INACTIVE
    nodes.partner.spoil = None
    nodes.pull()
    assert nodes.ports()["Gi1"].lifecycle is INACTIVE
