"""A host restart apart from a service restart in the gaps report (MVP-ACC-10, E.45 #40).

Dependencies:
    pytest; tests.unit.query.acceptance_testkit; vakr.query.acceptance_collector.

Example:
    $ uv run pytest tests/unit/query/test_acceptance_host_restart.py
"""

from datetime import timedelta
from uuid import UUID

import pytest

from tests.unit.query.acceptance_testkit import MINUTE, OK, T0, Fleet
from vakr.domain.ids import WorkerId, new_id
from vakr.query.acceptance_collector import CollectorEvidence
from vakr.query.acceptance_evidence import SpoolEvidence
from vakr.query.acceptance_request import AcceptanceRequest
from vakr.query.acceptance_views import CollectorGaps

M = 1_000_000
BOOTS = (UUID("01929b4a-0000-7000-8000-0000000000b1"), UUID("01929b4a-0000-7000-8000-0000000000b2"))


def test_mvp_acc10_a_new_boot_reads_as_a_host_restart() -> None:
    """MVP-ACC-10, E.45 #40: a boot change marks the stop a host restart; a worker change alone not.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    times = [0, 60 * M, 120 * M, 180 * M, 400 * M]
    ev = CollectorEvidence.build(times, [], SpoolEvidence(), window=(0, 600 * M), local=True,
                                 workers=["a", "b", "b", "c", "d"],
                                 boots=["x", "x", "x", "x", "y"])  # fmt: skip
    assert ev.stopping(30 * M, 60 * M)
    assert not ev.rebooted(30 * M, 60 * M)  # a new worker, the same boot: a service restart
    assert ev.rebooted(300 * M, 60 * M)  # silent and a new boot: the host restarted
    assert not ev.rebooted(150 * M, 60 * M)  # inside the worker change b to c: same boot


def test_mvp_acc10_reports_without_a_boot_read_as_before() -> None:
    """MVP-ACC-10, E.45 #40: reports stored before schema 5 have no boot: a collector stop.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    times = [0, 400 * M]
    ev = CollectorEvidence.build(times, [], SpoolEvidence(), window=(0, 600 * M), local=True,
                                 workers=["a", "b"], boots=[None, "y"])  # fmt: skip
    assert ev.stopping(200 * M, 60 * M)
    assert not ev.rebooted(200 * M, 60 * M)


@pytest.mark.parametrize("rebooted", [True, False], ids=["new boot", "same boot"])
def test_mvp_acc10_the_gaps_report_names_a_host_restart(rebooted: bool) -> None:
    """MVP-ACC-10, E.45 #40, invariant 2: a stop across a new boot is ``host_restarted``.

    The same stop with the same boot stays ``collector_stopped``. Either way the
    slot is explained, never the device being down.

    Args:
        rebooted: Whether the reports after the stop come from a new kernel boot.

    Returns:
        None

    Raises:
        None
    """
    f = Fleet(rollups=False)
    f.run(f.device("core1"), T0, 360, lambda k: None if k == 200 else OK)
    after = BOOTS[1] if rebooted else BOOTS[0]
    f.health(T0, 200, worker=new_id(WorkerId), boot=BOOTS[0])
    f.health(T0 + 201 * MINUTE, 159, worker=new_id(WorkerId), boot=after)
    (section,) = f.queries(T0 + timedelta(hours=6, minutes=5)).gaps(
        AcceptanceRequest(timedelta(hours=6))).collectors  # fmt: skip
    assert isinstance(section, CollectorGaps)
    cause = "host_restarted" if rebooted else "collector_stopped"
    assert [(r.device, r.cause, r.slots) for r in section.rows] == [("core1", cause, 1)]
    assert section.unexplained == 0
