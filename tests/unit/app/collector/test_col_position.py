"""This node's own collector follows ``node.position`` (MPOS-013, E.90).

Dependencies:
    pytest; tests.unit.query.query_testkit: The fleet.

Safety:
    In-memory stores.

Example:
    $ uv run pytest tests/unit/app/collector/test_col_position.py
"""

import logging

import pytest

from tests.contract import contract_samples as s
from tests.contract.contract_dashboards import dashboard
from tests.unit.query.query_testkit import Fleet
from vakr.app.collector.position import follow_position
from vakr.domain.dashboard_frame import PageAbout
from vakr.domain.dashboard_kinds import SectionKind
from vakr.domain.dashboard_sections import Section


def test_mpos013_a_node_that_ran_alone_takes_its_position(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """MPOS-013, E.90 #9: its record and each section that names it; a taken one is refused.

    Args:
        caplog: Captures the log.

    Returns:
        None

    Raises:
        None
    """
    fleet = Fleet(())
    own = fleet.add("collectors", s.collector("vakr-01"))
    of_it = Section(SectionKind.DELAY_GRAPH, "Delay", look="line", collector="VAKR-01")
    both = Section(SectionKind.DELAY_GRAPH, "Both", look="line", collector="both")
    page = fleet.add("dashboards", dashboard(widgets=(of_it, both), about=PageAbout.DEVICE))
    with caplog.at_level(logging.INFO):
        assert follow_position(fleet.uow, own, "") == own  # not set: the record stays
        now = follow_position(fleet.uow, own, "east")
        assert follow_position(fleet.uow, now, "east") == now
    assert (now.name, now.position, now.version) == ("vakr-01", "east", 2)
    with fleet.uow() as uow:
        stored = uow.dashboards.get(page.id)
    assert stored is not None
    assert [w.collector for w in stored.widgets if isinstance(w, Section)] == ["east", "both"]
    fleet.add("collectors", s.collector("west"))
    with caplog.at_level(logging.INFO):
        assert follow_position(fleet.uow, now, "West") == now
    assert [getattr(r, "event_id", None) for r in caplog.records] == [
        "collector.position_changed", "collector.position_taken"]  # fmt: skip
