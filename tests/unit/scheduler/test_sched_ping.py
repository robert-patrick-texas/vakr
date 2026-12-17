"""The Ping state: ICMP polls go on, SNMP polling and discovery stop (META-025, ICMP-014, E.44).

A Ping device is vakr's own state, set by a person until a person changes
it. It sits between Maintenance and Disabled in the order of the stricter
state (META-021), is polled with the ``icmp_only`` path the scheduler already
has, carries the ``PING`` quality flag on every poll, and is never discovered.
hirdir never gives it.

Dependencies:
    pytest; tests.unit.app.collector.col_fakes.

Example:
    $ uv run pytest tests/unit/scheduler/test_sched_ping.py
"""

from dataclasses import replace

import pytest

from tests.unit.app.collector.col_fakes import CID, T0, make_device
from vakr.app.collector.discovery_due import discoverable
from vakr.domain.enums import AdminState, ReachabilityStrategy, strategy_in_force
from vakr.domain.errors import ValidationError
from vakr.domain.quality import Quality
from vakr.domain.source import POLLED, SNMP_POLLED, SOURCE_STATES, FromSource, stricter
from vakr.inventory.source.records import Registration, SourceDevice
from vakr.inventory.source.status import case_of
from vakr.operations.rules import refusal
from vakr.scheduler.admission import Miss, MissReason
from vakr.scheduler.machine import Event, Phase, icmp_event, transition
from vakr.scheduler.plan import Slot
from vakr.scheduler.records import missed_result
from vakr.scheduler.targets import PollDefaults, target_for

ORDER = (AdminState.ENABLED, AdminState.MAINTENANCE, AdminState.PING, AdminState.DISABLED,
         AdminState.RETIRED)  # fmt: skip


def test_meta021_ping_sits_between_maintenance_and_disabled() -> None:
    """META-021, E.44 #1: the stricter counts: enabled < maintenance < ping < disabled < retired.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    for i, own in enumerate(ORDER):
        for j, said in enumerate(ORDER):
            assert stricter(own, said) is ORDER[max(i, j)]
    assert stricter(AdminState.PING, None) is AdminState.PING


def test_meta025_the_sets_of_states_each_name_ping_once() -> None:
    """META-025, E.44 #2: Ping is polled, without SNMP; hirdir's four states leave it out.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    assert AdminState.PING in POLLED
    assert AdminState.PING not in SNMP_POLLED
    assert SNMP_POLLED < POLLED
    assert frozenset(AdminState) - POLLED == {AdminState.DISABLED, AdminState.RETIRED}
    assert AdminState.PING not in SOURCE_STATES
    assert len(SOURCE_STATES) == 4


@pytest.mark.parametrize("own", list(ReachabilityStrategy))
def test_icmp014_a_ping_device_is_polled_icmp_only(own: ReachabilityStrategy) -> None:
    """ICMP-014, E.44 #3: whatever its own strategy, a Ping device gets ICMP alone, never discovery.

    Args:
        own: The device's own strategy.

    Returns:
        None

    Raises:
        None
    """
    device = make_device(1, own_admin_state=AdminState.PING, reachability=own)
    target = target_for(device, PollDefaults())

    assert target is not None
    assert target.strategy is ReachabilityStrategy.ICMP_ONLY
    assert strategy_in_force(AdminState.PING, own) is ReachabilityStrategy.ICMP_ONLY
    assert (target.ping, target.maintenance) == (True, False)
    assert not discoverable(target)
    icmp = ReachabilityStrategy.ICMP_ONLY
    for replies in (0, 2, 5):
        assert transition(icmp, Phase.ICMP, icmp_event(icmp, replies=replies)) is Phase.DONE
    assert icmp_event(icmp, replies=5) is Event.GATE_SKIP


def test_icmp014_other_states_keep_their_strategy() -> None:
    """E.44 #3: Active and Maintenance keep theirs; Disabled and Retired get no target.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    for state in ORDER:
        device = make_device(2, own_admin_state=state,
                             reachability=ReachabilityStrategy.SNMP_FALLBACK)  # fmt: skip
        target = target_for(device, PollDefaults())
        if state in (AdminState.DISABLED, AdminState.RETIRED):
            assert target is None
        elif state is not AdminState.PING:
            assert target is not None
            assert target.strategy is ReachabilityStrategy.SNMP_FALLBACK


def test_meta025_every_poll_of_a_ping_device_carries_the_flag() -> None:
    """E.44 #5, SCHED-017: a missed poll of a Ping device is marked Ping; SNMP is missing by intent.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    device = make_device(3, own_admin_state=AdminState.PING)
    target = target_for(device, PollDefaults())
    assert target is not None

    missed = missed_result(Miss(Slot(target, 0), MissReason.DRAINING), CID, T0)

    assert Quality.PING in missed.poll.quality
    assert Quality.MAINTENANCE not in missed.poll.quality
    assert missed.poll.reachability is ReachabilityStrategy.ICMP_ONLY


def test_disc003_a_ping_device_is_not_rediscovered() -> None:
    """DISC-003, E.44 #3: a manual rediscovery is refused with a plain reason.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    device = make_device(4, own_admin_state=AdminState.PING)

    why = refusal(device, ReachabilityStrategy.ICMP_GATED)

    assert why == "dev004 is in the Ping state: ICMP only, so there is nothing to discover"
    assert refusal(replace(device, own_admin_state=AdminState.MAINTENANCE),
                   ReachabilityStrategy.ICMP_GATED) is None  # fmt: skip


def test_meta021_hirdir_never_gives_ping() -> None:
    """META-021, E.44 #4: a source's ping is refused; hirdir's word ping is one vakr doesn't know.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    with pytest.raises(ValidationError, match="vakr's own state"):
        FromSource(admin_state=AdminState.PING)
    one = SourceDevice("d1", None, "edge1", admin_state="ping",
                       registrations=(Registration("vakr", "registered"),))  # fmt: skip

    case = case_of(one, "vakr")

    assert case.state is None
    assert case.problem is not None
