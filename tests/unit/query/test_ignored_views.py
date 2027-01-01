"""Ignored interfaces in the rankings and the acceptance reports (META-011, MVP-ACC-10, E.45).

An Ignored interface leaves the rankings, even with samples from before it
was ignored, and the acceptance reports expect nothing from it (E.45 #18,
#25). Once its Ignore is cleared, the gaps report judges it from then on, as
a new interface: the time it was ignored is no gap.

Dependencies:
    pytest; tests.unit.query testkits; the memory adapters.

Example:
    $ uv run pytest tests/unit/query/test_ignored_views.py
"""

from datetime import timedelta

from tests.unit.query.history_testkit import minutes, physical_fleet, rankings
from tests.unit.query.query_testkit import NOW
from vakr.domain.enums import InterestClass, ReachabilityStrategy
from vakr.domain.interfaces import InterfaceAnnotation
from vakr.domain.timestamps import to_epoch_us
from vakr.inventory.edits.records import audit
from vakr.query.acceptance_inventory import read_inventory

IGNORED = InterfaceAnnotation(interest=InterestClass.IGNORED)


def test_dash003_an_ignored_interface_leaves_the_rankings() -> None:
    """DASH-003, DASH-004, E.45 #18: its samples from before stay out of both rankings.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    fleet, device, port = physical_fleet()
    quiet = fleet.interface(device, "Gi0/0/2", if_type=6, if_high_speed=1000, annotation=IGNORED)
    for iface in (port, quiet):
        minutes(fleet, iface, range(15, 0, -1), in_bps=5e8, out_bps=5e8, in_error_delta=1,
                out_error_delta=0)  # fmt: skip
    service = rankings(fleet)
    for view in (service.top_utilization(), service.top_errors()):
        assert [r.interface.name for r in view.rows] == ["Gi0/0/1"]
        assert [e.interface.name for e in view.excluded] == []
        assert view.candidates == 1


def test_mvp_acc_10_the_gaps_report_expects_nothing_of_an_ignored_interface() -> None:
    """MVP-ACC-10, E.45 #25: Ignored is left out; a cleared Ignore counts from its audit event.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    fleet, device, port = physical_fleet()
    fleet.interface(device, "Gi0/0/2", annotation=IGNORED)
    cleared = NOW - timedelta(hours=2)
    with fleet.uow() as uow:
        audit(uow, cleared, "adam", "interface.unignore", ("interface", port.id),
              "core1 Gi0/0/1: interest: ignored -> none", None)  # fmt: skip
        uow.commit()
    inv = read_inventory(fleet.uow, NOW - timedelta(days=1), audit=True)
    assert [i.if_name for i in inv.interfaces[device.id]] == ["Gi0/0/1"]
    found = inv.device_input(
        device, ReachabilityStrategy.ICMP_GATED, fleet.collectors["east"].id
    ).interfaces
    assert [(i, e.name, e.created_us) for i, e in found] == [
        (port.id, "Gi0/0/1", to_epoch_us(cleared))]  # fmt: skip
    quiet = read_inventory(fleet.uow, NOW - timedelta(days=1), audit=False)
    (only,) = quiet.device_input(
        device, ReachabilityStrategy.ICMP_GATED, fleet.collectors["east"].id
    ).interfaces
    assert only[1].created_us == to_epoch_us(port.created_at)
