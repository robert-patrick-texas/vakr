"""The gaps report's three parts after the 0.12.0 join: device, interface, collector (MVP-ACC-10).

The states, interfaces and health work each changed one part of the gaps
report: a device's Maintenance mark from either layer (E.45 #10), an Ignored
interface that the report expects nothing from (E.45 #25), and a stop across a
new kernel boot (E.45 #40). This test puts all three in one fleet, so the
parts must agree on one window: every slot is explained, none twice.

Dependencies:
    pytest; tests.unit.query.acceptance_testkit; the memory adapters.

Example:
    $ uv run pytest tests/unit/query/test_acceptance_joined.py
"""

from datetime import timedelta
from uuid import UUID

from tests.unit.query.acceptance_testkit import MINUTE, T0, Fleet, SlotPlan
from vakr.domain.enums import AdminState, InterestClass
from vakr.domain.ids import WorkerId, new_id
from vakr.domain.interfaces import InterfaceAnnotation
from vakr.domain.source import FromSource
from vakr.query.acceptance_request import AcceptanceRequest
from vakr.query.acceptance_views import CollectorGaps

BOOTS = (UUID("01929b4a-0000-7000-8000-0000000000c1"), UUID("01929b4a-0000-7000-8000-0000000000c2"))
GI1 = frozenset({"Gi1"})


def test_mvp_acc10_the_three_parts_agree_in_one_report() -> None:
    """MVP-ACC-10, E.45 #10, #25, #40, invariants 1 and 2: each gap once, with its own cause.

    A Ping device that hirdir puts in Maintenance carries the mark, so its
    slots with no poll are ``admin_state``. An Ignored interface is never
    sampled and is in no row. The one silent minute across a new boot is
    ``host_restarted``, never the device being down.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    f = Fleet(rollups=False)
    marked = f.device("a-marked", own_admin_state=AdminState.PING,
                      from_source=FromSource(admin_state=AdminState.MAINTENANCE),
                      updated_at=T0 + timedelta(hours=1))  # fmt: skip
    assert (marked.admin_state, marked.in_maintenance) == (AdminState.PING, True)
    f.run(marked, T0, 60)
    core = f.device("b-core")
    f.interface(core, "Gi1")
    f.interface(core, "Gi2", annotation=InterfaceAnnotation(interest=InterestClass.IGNORED))
    f.run(core, T0, 360, lambda k: None if k == 200 else SlotPlan(sampled=GI1))
    f.health(T0, 200, worker=new_id(WorkerId), boot=BOOTS[0])
    f.health(T0 + 201 * MINUTE, 159, worker=new_id(WorkerId), boot=BOOTS[1])

    (section,) = f.queries(T0 + timedelta(hours=6, minutes=5)).gaps(
        AcceptanceRequest(timedelta(hours=6))).collectors  # fmt: skip

    assert isinstance(section, CollectorGaps)
    rows = {(r.kind, r.device, r.subjects, r.cause, r.slots) for r in section.rows}
    assert rows == {("device", "a-marked", (), "admin_state", 300),
                    ("device", "b-core", (), "host_restarted", 1)}  # fmt: skip
    assert section.unexplained == 0
