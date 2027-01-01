"""Two collectors in use at most, and who may hear that it is retired (MPOS-012, MPOS-013, E.90).

The rule that matters most: a collector in use never hears ``collector_retired``, whatever happens
to its token, because it would stop all its polling.

Dependencies:
    pytest; tests.unit.inventory.test_collector_add, test_collector_retire: The fleets.

Safety:
    In-memory stores. Tokens are random and made in the test.

Example:
    $ uv run pytest tests/unit/inventory/test_collector_bounds.py
"""

from collections.abc import Callable
from datetime import timedelta

import pytest

from tests.contract import contract_samples as s
from tests.unit.inventory.test_collector_add import CHECKS, added, adder, alone, modes, tokens, toml
from tests.unit.inventory.test_collector_retire import OFF, ON, editor, living, network
from tests.unit.query.query_testkit import NOW, Fleet
from vakr.app.collector.identity import retire_here
from vakr.app.collector.observation_loop import register_partner
from vakr.auth.collector_tokens import KEPT, ended_of, retired_holder
from vakr.credentials.secret import Secret
from vakr.domain.collector_choice import chosen
from vakr.domain.errors import ValidationError
from vakr.domain.ids import CollectorId, new_id
from vakr.inventory.apply import apply_inventory
from vakr.inventory.collector_list import CollectorStanding
from vakr.inventory.edits.collector_add import NewCollector
from vakr.inventory.edits.collector_rules import CollectorRefusedError
from vakr.inventory.errors import InventoryError
from vakr.inventory.model import FILE_OWNER
from vakr.query.acceptance import AcceptanceQueries, AcceptanceRequest


def expired(fleet: Fleet) -> tuple[Secret, CollectorId]:
    """Retire West, add it again, and let the new token expire.

    Args:
        fleet: The fleet.

    Returns:
        tuple[Secret, CollectorId]: The token, and the collector in use that has it.

    Raises:
        None
    """
    editor(fleet).retire(fleet.collectors["west"].id, version=1, actor="olga")
    done = added(fleet, lifetime=timedelta(days=1))
    fleet.clock.advance(timedelta(days=2))
    return done.token.token, done.collector.id


def revoked(fleet: Fleet) -> tuple[Secret, CollectorId]:
    """Retire West, add it again, and revoke the new token.

    Args:
        fleet: The fleet.

    Returns:
        tuple[Secret, CollectorId]: As ``expired``.

    Raises:
        None
    """
    editor(fleet).retire(fleet.collectors["west"].id, version=1, actor="olga")
    done = added(fleet)
    tokens(fleet).revoke(done.token.record.id, actor="root")
    return done.token.token, done.collector.id


def rebuilt(fleet: Fleet) -> tuple[Secret, CollectorId]:
    """Build West's node again under a new ID, with the old token, and retire the old collector.

    Args:
        fleet: The fleet.

    Returns:
        tuple[Secret, CollectorId]: As ``expired``.

    Raises:
        None
    """
    token = tokens(fleet).create("west", actor="root").token
    fleet.clock.advance(timedelta(seconds=1))
    editor(fleet).retire(fleet.collectors["west"].id, version=1, actor="olga")
    new = new_id(CollectorId)
    register_partner(fleet.uow, {"id": new, "name": "west", "position": "west"})
    return token, new


def restored_again(fleet: Fleet) -> tuple[Secret, CollectorId]:
    """Retire West and restore it: its token stays ended.

    Args:
        fleet: The fleet.

    Returns:
        tuple[Secret, CollectorId]: As ``expired``.

    Raises:
        None
    """
    west, edit = fleet.collectors["west"].id, editor(fleet)
    token = tokens(fleet).create("west", actor="root").token
    fleet.clock.advance(timedelta(seconds=1))
    edit.retire(west, version=1, actor="olga")
    edit.restore(west, version=2, actor="olga")
    return token, west


def second(fleet: Fleet) -> tuple[Secret, CollectorId]:
    """Give West a second token, which then expires, as in a rotation.

    Args:
        fleet: The fleet.

    Returns:
        tuple[Secret, CollectorId]: As ``expired``.

    Raises:
        None
    """
    tokens(fleet).create("west", actor="root")
    token = tokens(fleet).create("west-2026", actor="root", lifetime=timedelta(days=1)).token
    fleet.clock.advance(timedelta(days=2))
    return token, fleet.collectors["west"].id


@pytest.mark.parametrize("happened", [expired, revoked, rebuilt, restored_again, second])
def test_mpos013_a_collector_in_use_never_hears_that_it_is_retired(
    happened: Callable[[Fleet], tuple[Secret, CollectorId]],
) -> None:
    """MPOS-012, MPOS-013, E.90 #8: it would stop polling. It hears 401, and polls on.

    Args:
        happened: What happened to its token.

    Returns:
        None

    Raises:
        None
    """
    fleet = network()
    token, collector = happened(fleet)
    with fleet.uow() as uow:
        found = uow.collectors.get(collector)
    assert found is not None
    assert found.enabled
    assert tokens(fleet).validate(token) is None
    assert retired_holder(fleet.uow, token, collector) is None
    assert retired_holder(fleet.uow, token, None) is None  # a caller that does not say who it is


def test_mpos013_the_old_node_hears_it_also_after_its_name_was_given_again() -> None:
    """MPOS-012, E.90 #8: its site has power again after somebody retired it and added a new one.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    fleet = network()
    old, seen = fleet.collectors["west"], list[tuple[Secret, CollectorId]]()
    for _ in range(KEPT + 1):
        token = added(fleet).token.token
        west = fleet.collectors["west"]
        seen.append((token, west.id))
        fleet.clock.advance(timedelta(seconds=1))
        editor(fleet).retire(west.id, version=west.version, actor="olga")
        fleet.clock.advance(timedelta(seconds=1))
        new = added(fleet)
        assert retired_holder(fleet.uow, token, west.id) == "west"
        assert retired_holder(fleet.uow, token, new.collector.id) is None
        assert retired_holder(fleet.uow, new.token.token, west.id) is None
    assert seen[0][1] == old.id
    told = [retired_holder(fleet.uow, *one) for one in seen]
    assert told == [None, *["west"] * KEPT]  # the records are bounded, and leave room for tokens
    assert len(tokens(fleet).tokens()) == KEPT + 1


def test_mpos012_a_promoted_node_restores_its_own_collector() -> None:
    """MPOS-012, E.89 #6: West heard by the refusal that it is retired, and then lost East.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    fleet = network()
    west = fleet.collectors["west"]
    retire_here(fleet.uow, west.id, fleet.clock.now_utc())
    with fleet.uow() as uow:
        found = uow.collectors.get(west.id)
    assert found is not None
    assert (found.name, found.enabled) == ("west", False)
    done = editor(fleet, own="west").restore(west.id, version=found.version, actor="root")
    assert (done.collector.name, done.collector.enabled) == ("west", True)
    assert living(fleet) == ["east", "west"]


def test_mpos013_every_way_in_refuses_a_third_collector() -> None:
    """MPOS-013, E.90 #6: added, restored, and registered by its own node; nothing is stored.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    fleet = network()
    west, edit = fleet.collectors["west"], editor(fleet)
    edit.retire(west.id, version=1, actor="olga")
    north = added(fleet, "north").collector
    why = "two positions, and north has the second; first run `sudo vakr collector retire north`"
    with pytest.raises(CollectorRefusedError, match=why):
        edit.restore(west.id, version=2, actor="olga")
    with pytest.raises(CollectorRefusedError, match=why):
        adder(fleet).add(NewCollector("south"), actor="root")
    source = {"id": new_id(CollectorId), "name": "vakr-west", "position": "west"}
    with pytest.raises(ValidationError, match=why) as refused:
        register_partner(fleet.uow, source, fleet.collectors["east"].id)
    assert "the `vakr setup` step that it prints on that node" in str(refused.value)
    assert living(fleet) == ["east", "north"]
    edit.retire(north.id, version=north.version, actor="olga")
    edit.restore(west.id, version=2, actor="olga")
    assert living(fleet) == ["east", "west"]


def test_mpos013_a_restored_node_that_runs_gets_its_token_at_once() -> None:
    """MPOS-012, MPOS-013, E.90 #6: a site came back after somebody retired its collector.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    fleet = network()
    west, edit = fleet.collectors["west"], editor(fleet)
    tokens(fleet).create("west", actor="root")
    fleet.clock.advance(timedelta(seconds=1))
    edit.retire(west.id, version=1, actor="olga")
    assert "collector add west" in edit.restore(west.id, version=2, actor="olga").notes[0]
    fleet.health(position="west", ago=5)
    done = added(fleet)
    assert (done.collector.id, done.devices, done.revoked) == (west.id, None, None)
    with pytest.raises(CollectorRefusedError, match="west reported in the last 10 minutes"):
        added(fleet)  # now it has one, which its node may use


def test_mpos013_the_refusal_of_a_start_mode_names_the_other_collector() -> None:
    """MPOS-013, E.90 #2: the printed command helps; alone, a collector can't start Off.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    fleet = network()
    east, west, edit = fleet.collectors["east"].id, fleet.collectors["west"].id, editor(fleet)
    edit.start(west, OFF, version=1, actor="olga")
    with pytest.raises(CollectorRefusedError, match="sudo vakr collector start west on"):
        edit.start(east, OFF, version=1, actor="olga")
    edit.start(west, ON, version=2, actor="olga")
    edit.start(east, OFF, version=1, actor="olga")
    with pytest.raises(
        CollectorRefusedError, match="first run `sudo vakr collector start east on`"
    ):
        edit.retire(west, version=3, actor="olga")
    single = alone()
    with pytest.raises(CollectorRefusedError, match="east is the only collector, so it can't"):
        editor(single).start(single.collectors["east"].id, OFF, version=1, actor="olga")


def test_mpos013_a_start_mode_never_makes_the_file_unusable() -> None:
    """MPOS-013, META-010, E.90 #3: a device that East reads alone; the words say what to write.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    fleet = network()
    east = fleet.collectors["east"].id
    text = ['collectors_off = ["west"]\n']
    apply_inventory(fleet.uow, toml(text[0]), CHECKS, "root", fleet.clock)
    usable = [True]
    edit = editor(fleet, filed=lambda: toml(text[0]).devices if usable[0] else None)
    with pytest.raises(CollectorRefusedError) as refused:
        edit.start(east, OFF, version=1, actor="olga")
    assert str(refused.value) == ("nobody would poll 1 device of inventory.toml: b; first name "
                                  "east in `collectors_on` of each")  # fmt: skip
    usable[0] = False  # it has another mistake, so nobody can tell what it says of East
    done = edit.start(east, OFF, version=1, actor="olga")
    assert "inventory.toml can't be used now, so vakr did not check it" in done.notes[1]
    edit.start(east, ON, version=2, actor="olga")
    usable[0], text[0] = True, text[0] + 'collectors_on = ["east"]\n'
    done = edit.start(east, OFF, version=3, actor="olga")
    assert "can't be used" not in " ".join(done.notes)
    apply_inventory(fleet.uow, toml(text[0]), CHECKS, "root", fleet.clock)
    assert modes(fleet, "east") == {"r1": ON, "a": OFF, "b": ON}
    with pytest.raises(InventoryError) as stopped:
        apply_inventory(fleet.uow, toml('collectors_off = ["west"]\n'), CHECKS, "root", fleet.clock)
    (issue,) = stopped.value.issues
    assert issue.path.endswith(".collectors_on")
    assert issue.reason.startswith("east starts Off, so nobody would poll it; `collectors_on`")


def test_mpos013_a_collector_that_died_long_ago_does_not_wait_for_its_first_report() -> None:
    """MPOS-013, MVP-ACC-01, RET-001, E.90 #7: retention took its reports, and it is judged on.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    fleet = Fleet(("east", "west"))
    day, device = 86_400, fleet.device("r1")
    fleet.device("r2", poll_address="192.0.2.2", managed_by=FILE_OWNER,
                 collector_choices=chosen((), fleet.collectors["east"].id, OFF, NOW))  # fmt: skip
    fleet.poll(device, position="west", ago=31 * day)
    fleet.health(position="west", ago=31 * day)
    fleet.poll(device)
    fleet.health()
    reports = AcceptanceQueries(fleet.uow, fleet.telemetry, clock=fleet.clock.now_utc)

    def seen() -> tuple[list[str], list[str], list[CollectorStanding]]:
        """Look at the device, its neighbour, the reports and the list.

        Args:
            None

        Returns:
            tuple[list[str], list[str], list[CollectorStanding]]: The states, the judged
            collectors, and what the list says.

        Raises:
            None
        """
        rows = fleet.queries().device_list().rows
        states = [p.status.label for r in rows for p in r.positions]
        judged = [
            getattr(x, "collector", "") for x in reports.schedule(AcceptanceRequest()).collectors
        ]
        return states, judged, [r.standing for r in editor(fleet).rows()]

    before = seen()
    assert before[1] == ["east", "west"]
    assert before[2] == [CollectorStanding.POLLS, CollectorStanding.SILENT]
    s.expire(fleet.telemetry(), NOW)
    assert fleet.telemetry().collector_health.latest(fleet.collectors["west"].id) is None
    states, *others = seen()
    assert tuple(others) == before[1:]
    assert "Waits for its first report" not in states


def test_mpos013_one_that_never_reports_is_named_after_a_day() -> None:
    """MPOS-013, E.90 #7: it waits for a day; then the list says since when it is there.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    fleet = alone()
    made = NOW - timedelta(hours=23)
    west = fleet.add("collectors", s.collector("west", id=s.collector_id_of(made)))
    (row,) = [r for r in editor(fleet).rows() if r.collector.id == west.id]
    assert (row.standing, row.since) == (CollectorStanding.WAITS, made)
    fleet.clock.advance(timedelta(hours=2))
    (row,) = [r for r in editor(fleet).rows() if r.collector.id == west.id]
    assert (row.standing, row.since) == (CollectorStanding.LATE, made)


@pytest.mark.parametrize("name", ["w" * 43, "w" * 44, "w" * 63])
def test_mpos012_a_collector_with_a_long_name_is_retired_twice_on_a_day(name: str) -> None:
    """MPOS-012, E.90 #8: its token's label holds the ID, and not the longer name.

    Args:
        name: The name.

    Returns:
        None

    Raises:
        None
    """
    fleet, held = alone(), list[tuple[Secret, CollectorId]]()
    for _ in range(2):
        done = added(fleet, name, position="west")
        fleet.clock.advance(timedelta(seconds=1))
        editor(fleet).retire(done.collector.id, version=1, actor="olga")
        held.append((done.token.token, done.collector.id))
    assert [retired_holder(fleet.uow, *one) for one in held] == [name, name]
    assert all(ended_of(t) for t in tokens(fleet).tokens())


def test_mpos012_retired_again_without_a_new_token_the_node_still_hears_it() -> None:
    """MPOS-012, E.90 #8: retired, restored and retired; also with a new token between.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    fleet = network()
    done, edit = added(fleet), editor(fleet)
    west, version = done.collector.id, done.collector.version
    fleet.clock.advance(timedelta(seconds=1))
    for _ in range(2):
        gone = edit.retire(west, version=version, actor="olga").collector
        assert retired_holder(fleet.uow, done.token.token, west) == "west"
        back = edit.restore(west, version=gone.version, actor="olga")
        assert "`sudo vakr collector add west` on this node makes a new one" in back.notes[0]
        assert retired_holder(fleet.uow, done.token.token, west) is None
        version = back.collector.version
    newer = added(fleet)
    fleet.clock.advance(timedelta(seconds=1))
    gone = edit.retire(west, version=version, actor="olga").collector
    assert retired_holder(fleet.uow, newer.token.token, west) == "west"
    assert len(tokens(fleet).tokens()) == 1
    tokens(fleet).create("west", actor="root")
    assert edit.restore(west, version=gone.version, actor="olga").notes == ()  # it has one in force
