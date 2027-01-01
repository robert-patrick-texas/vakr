"""The primary takes the peer's discoveries of devices that it does not read (MPOS-010, E.84).

Dependencies:
    tests.unit.replication.walk_testkit: Two nodes and one device.

Example:
    $ uv run pytest tests/unit/replication/test_handover.py
"""

import logging
from dataclasses import replace
from datetime import timedelta
from pathlib import Path
from typing import Any

import pytest

from tests.contract import contract_samples as s
from tests.unit.replication.walk_testkit import DOWN, UP, TwoNodes, unreachable
from vakr.domain.collector_choice import CollectorMode, chosen
from vakr.domain.enums import InterfaceLifecycle
from vakr.domain.errors import StorageError, ValidationError
from vakr.domain.ids import CollectorId, DeviceId, InterfaceId, new_id
from vakr.domain.object_sets import ENTITY_SET, STACKWISE_SET, SYSTEM_SET
from vakr.lifecycle.egress.errors import EgressError, ResponseTooLargeError
from vakr.ports.clock import ManualClock
from vakr.replication.walk_store import FOLDER
from vakr.replication.walks import walk_from_json, walk_to_json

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


def _locked(*_args: object, **_kwargs: object) -> Any:
    """Fail as a locked database.

    Args:
        *_args: Unused.
        **_kwargs: Unused.

    Returns:
        Any: Never.

    Raises:
        StorageError: Always.
    """
    raise StorageError("the database is locked", retryable=True)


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
    with monkeypatch.context() as once:
        once.setattr(nodes.primary, "record_sets", _locked)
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
    with monkeypatch.context() as once:
        once.setattr(nodes.primary, "record_stage1_status", _locked)
        nodes.pull([[fell]])
    assert nodes.ports()["Gi1"].lifecycle is ACTIVE
    nodes.pull()  # no new record: the noted one counts
    found = nodes.ports()["Gi1"]
    assert (found.lifecycle, found.inactive_since) == (INACTIVE, fell.timestamp)


@pytest.mark.parametrize("busy", [False, True])
def test_e84_a_status_newer_than_the_walk_counts_after_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, busy: bool
) -> None:
    """E.6, E.84: the port fell after West walked it, and East takes the walk last: it is down.

    Args:
        tmp_path: West's state directory.
        monkeypatch: Fails the read of the stored status once.
        busy: Whether the telemetry store is busy at the first try of the walk.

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
    if busy:
        with monkeypatch.context() as once:
            once.setattr(nodes.telemetry.changes, "status_log", _locked)
            nodes.pull()
    nodes.pull()
    assert nodes.ports()["Gi1"].lifecycle is INACTIVE


def test_e84_a_status_older_than_the_walk_does_not_count(tmp_path: Path) -> None:
    """E.84 #6: after a long break the walk crosses first, then the old records page by page.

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
    fell = s.status(nodes.device.id, port.id, nodes.west.id, nodes.clock.now_utc() + MINUTE)
    nodes.clock.advance(timedelta(hours=5))
    nodes.walk(Gi1=UP)
    nodes.pull([[fell]])
    assert nodes.ports()["Gi1"].lifecycle is ACTIVE


@pytest.mark.parametrize(("late", "then"), [(1, INACTIVE), (6, ACTIVE)])
def test_e84_a_status_of_a_slow_clock_counts_after_a_walk_of_east(
    tmp_path: Path, late: int, then: InterfaceLifecycle
) -> None:
    """E.84 #6: the walk may be East's own, and West's clock a little behind: 5 minutes at most.

    Args:
        tmp_path: West's state directory.
        late: Minutes that the record is older than the walk.
        then: The port's lifecycle after the pull.

    Returns:
        None

    Raises:
        None
    """
    nodes = TwoNodes(tmp_path)
    nodes.walk(Gi1=UP)
    nodes.pull()
    nodes.clock.advance(timedelta(hours=5))
    nodes.primary.record_discovery(nodes.device.id, nodes.walk(Gi1=UP), nodes.clock.now_utc())
    nodes.pull()
    at = nodes.clock.now_utc() - late * MINUTE
    fell = s.status(nodes.device.id, nodes.ports()["Gi1"].id, nodes.west.id, at)
    nodes.pull([[fell]])
    assert nodes.ports()["Gi1"].lifecycle is then


def test_mpos010_the_peer_moves_no_port_that_the_primary_reads(tmp_path: Path) -> None:
    """ADR-024, E.84 #6: not after On at East, and not under the name of a device that is Off.

    Args:
        tmp_path: West's state directory.

    Returns:
        None

    Raises:
        None
    """
    nodes = TwoNodes(tmp_path)
    on = chosen((), nodes.east.id, CollectorMode.ON, s.T0)
    own = nodes.another("edge2", poll_address="192.0.2.2", collector_choices=on)
    held = s.interface(own.id)
    with nodes.at_east() as uow:
        uow.interfaces.add(held)
        uow.commit()
    nodes.walk(Gi1=UP)
    nodes.pull()
    port = nodes.ports()["Gi1"]
    nodes.clock.advance(5 * MINUTE)
    at = nodes.clock.now_utc()
    nodes.pull([[s.status(nodes.device.id, held.id, nodes.west.id, at)]])
    assert [i.lifecycle for i in nodes.ports(own).values()] == [ACTIVE]
    nodes.change(nodes.at_east, collector_choices=on)
    nodes.pull([[s.status(nodes.device.id, port.id, nodes.west.id, at)]])
    assert nodes.ports()["Gi1"].lifecycle is ACTIVE


def test_e84_without_a_choice_a_pull_reads_no_metadata(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """E.84, section "speed": a page with the status of many devices costs the primary no read.

    Args:
        tmp_path: West's state directory.
        monkeypatch: Fails each unit of work of the handover.

    Returns:
        None

    Raises:
        None
    """
    nodes = TwoNodes(tmp_path, CollectorMode.ON)
    page = [s.status(new_id(DeviceId), new_id(InterfaceId), nodes.west.id, s.T0) for _ in range(50)]
    monkeypatch.setattr(nodes.handover, "_uow", lambda: pytest.fail("read metadata"))
    nodes.pull([page])


def test_e84_the_status_of_all_ports_is_one_read(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """E.56, E.84: a walk asks the telemetry once, not once for each port.

    Args:
        tmp_path: West's state directory.
        monkeypatch: Counts the reads.

    Returns:
        None

    Raises:
        None
    """
    nodes, asked = TwoNodes(tmp_path), []
    real = nodes.telemetry.changes.status_log

    def counted(collector: Any, ports: Any, window: Any) -> Any:
        """Count a read.

        Args:
            collector: The collector.
            ports: The ports.
            window: The window.

        Returns:
            Any: The store's answer.

        Raises:
            None
        """
        asked.append(len(ports))
        return real(collector, ports, window)

    monkeypatch.setattr(nodes.telemetry.changes, "status_log", counted)
    nodes.walk(Gi1=UP, Gi2=UP, Gi3=DOWN)
    nodes.pull()
    assert asked == [3]


@pytest.mark.parametrize(("error", "asked"), [
    (ResponseTooLargeError("https://west.test/walk", 8), 1), (EgressError("http", "timed out"), 2),
], ids=["too large", "slow"])  # fmt: skip
def test_mpos010_one_walk_that_cannot_come_holds_up_no_other(
    tmp_path: Path, error: EgressError, asked: int
) -> None:
    """MPOS-006, E.84 #5: the oldest walk fails, and the next device gets its interfaces.

    Args:
        tmp_path: West's state directory.
        error: What the client raises for the first device.
        asked: How often two pulls ask for that walk.

    Returns:
        None

    Raises:
        None
    """
    nodes = TwoNodes(tmp_path)
    nodes.walk(Gi1=UP)
    nodes.clock.advance(MINUTE)
    other = nodes.another("edge2", poll_address="192.0.2.2")
    nodes.walk(other, Gi1=UP)

    def spoil(doc: dict[str, Any]) -> None:
        """Fail for the first device alone.

        Args:
            doc: The answer.

        Returns:
            None

        Raises:
            EgressError: For the first device.
        """
        if doc["walk"]["device_id"] == str(nodes.device.id):
            raise error

    nodes.partner.spoil = spoil
    nodes.pull()
    assert set(nodes.ports(other)) == {"Gi1"}
    nodes.pull()
    assert nodes.partner.asked.count(f"walks/{nodes.device.id}") == asked


def test_mpos010_a_partner_that_is_gone_is_asked_twice(tmp_path: Path) -> None:
    """E.84 #5: the second walk without an answer ends the pass, whatever else is listed.

    Args:
        tmp_path: West's state directory.

    Returns:
        None

    Raises:
        None
    """
    nodes = TwoNodes(tmp_path)
    nodes.walk(Gi1=UP)
    for n in (2, 3):
        nodes.walk(nodes.another(f"edge{n}", poll_address=f"192.0.2.{n}"), Gi1=UP)

    def gone(_doc: object) -> None:
        """Fail as a partner that is out of reach.

        Args:
            _doc: The answer that is not sent.

        Returns:
            None

        Raises:
            EgressError: Always.
        """
        raise EgressError("tcp", "cannot connect")

    nodes.partner.spoil = gone
    nodes.pull()
    assert len(nodes.partner.asked) == 2


def test_mpos010_two_walks_that_never_come_hold_up_no_other(tmp_path: Path) -> None:
    """E.84 #5: the two oldest give no answer, and go behind the third one in the next pass.

    Args:
        tmp_path: West's state directory.

    Returns:
        None

    Raises:
        None
    """
    nodes = TwoNodes(tmp_path)
    nodes.walk(Gi1=UP)
    others = [nodes.another(f"edge{n}", poll_address=f"192.0.2.{n}") for n in (2, 3)]
    for other in others:
        nodes.clock.advance(MINUTE)
        nodes.walk(other, Gi1=UP)
    slow = {str(nodes.device.id), str(others[0].id)}

    def spoil(doc: dict[str, Any]) -> None:
        """Fail for the two devices that were walked first.

        Args:
            doc: The answer.

        Returns:
            None

        Raises:
            EgressError: For these two.
        """
        if doc["walk"]["device_id"] in slow:
            raise EgressError("http", "timed out")

    nodes.partner.spoil = spoil
    nodes.pull()
    assert nodes.ports(others[1]) == {}
    nodes.pull()
    assert set(nodes.ports(others[1])) == {"Gi1"}
    slow.clear()
    nodes.pull()
    assert set(nodes.ports()) == set(nodes.ports(others[0])) == {"Gi1"}


def test_mpos010_a_walk_from_the_future_is_refused(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    """E.84 #5: West's clock was ahead. Its walk would hide each later one until that time came.

    Args:
        tmp_path: West's state directory.
        caplog: Captures the warning.

    Returns:
        None

    Raises:
        None
    """
    nodes = TwoNodes(tmp_path)
    nodes.handover._clock = ManualClock(nodes.clock.now_utc())
    nodes.clock.advance(6 * MINUTE)
    nodes.walk(Gi1=UP)
    with caplog.at_level(logging.WARNING):
        nodes.pull()
        nodes.pull()
    assert nodes.ports() == {}
    assert caplog.text.count("the walk is from the future") == 1
    nodes.handover._clock = nodes.clock  # the time is right again, and West walks once more
    nodes.clock.advance(MINUTE)
    nodes.walk(Gi1=UP)
    nodes.pull()
    assert set(nodes.ports()) == {"Gi1"}


def test_mpos006_walks_that_cannot_be_read_stop_no_observation(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    """MPOS-006, E.84 #7: West's folder of walks is no folder; its state still has its collectors.

    Args:
        tmp_path: West's state directory.
        caplog: Captures the warning.

    Returns:
        None

    Raises:
        None
    """
    nodes = TwoNodes(tmp_path)
    (tmp_path / FOLDER).parent.mkdir()
    (tmp_path / FOLDER).write_text("")
    with caplog.at_level(logging.WARNING):
        state = nodes.partner.get_json("observations/state")
    assert [c["id"] for c in state["collectors"]] == [str(nodes.west.id)]
    assert state["walks"] == []
    assert "cannot read the walks" in caplog.text


def test_mpos010_a_walk_asked_for_by_hand_is_not_taken_where_the_primary_reads(
    tmp_path: Path,
) -> None:
    """MPOS-010, E.84 #5: Discover now takes a walk without the list, so the choice is looked at.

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
    with pytest.raises(ValidationError, match="the other node reads alone"):
        nodes.handover.take(nodes.partner, nodes.device.id)
    assert nodes.partner.asked == [f"walks/{nodes.device.id}"]  # West still has it
    assert nodes.ports() == {}


def test_mpos013_a_walk_of_a_collector_that_was_refused_is_not_taken(tmp_path: Path) -> None:
    """MPOS-013, MPOS-010, E.90 #6: Discover now takes nothing of a third node either.

    Args:
        tmp_path: West's state directory.

    Returns:
        None

    Raises:
        None
    """
    nodes = TwoNodes(tmp_path)
    nodes.walk(Gi1=UP)
    walk = walk_from_json(nodes.partner.get_json(f"walks/{nodes.device.id}"))
    third = walk_to_json(replace(walk, collector_id=new_id(CollectorId)))
    with pytest.MonkeyPatch.context() as patched:
        patched.setattr(nodes.partner, "get_json", lambda _path: third)
        with pytest.raises(ValidationError, match="a collector that this node does not know"):
            nodes.handover.take(nodes.partner, nodes.device.id)
    assert nodes.ports() == {}
