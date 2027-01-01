"""This node's own collector follows ``node.position`` (MPOS-013, E.90).

Dependencies:
    pytest; tests.unit.query.query_testkit: The fleet.

Safety:
    In-memory stores.

Example:
    $ uv run pytest tests/unit/app/collector/test_col_position.py
"""

import asyncio
import logging
from dataclasses import replace
from pathlib import Path

import pytest

from tests.contract import contract_samples as s
from tests.contract.contract_dashboards import dashboard
from tests.unit.app.collector.test_col_service import root
from tests.unit.query.query_testkit import Fleet
from vakr.adapters.sqlite.metadata import SqliteMetadataStore, sqlite_uow_factory
from vakr.app.collector.build import build_parts
from vakr.app.collector.identity import resolve_identity
from vakr.app.collector.position import follow_position
from vakr.domain.catalog import Collector
from vakr.domain.collector_choice import CollectorMode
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


@pytest.mark.parametrize("position", ["both", "West"])
def test_mpos013_a_word_that_means_others_is_refused(
    position: str, caplog: pytest.LogCaptureFixture
) -> None:
    """MPOS-013, E.90 #9: the sections for both would name East for good; polling goes on.

    Args:
        position: The configured position.
        caplog: Captures the log.

    Returns:
        None

    Raises:
        None
    """
    fleet = Fleet(("east", "west"))
    own = fleet.collectors["east"]
    section = Section(SectionKind.DELAY_GRAPH, "Both", look="line", collector="both")
    page = fleet.add("dashboards", dashboard(widgets=(section,), about=PageAbout.DEVICE))
    assert follow_position(fleet.uow, own, position) == own
    with fleet.uow() as uow:
        assert uow.dashboards.get(page.id) == page
        assert uow.collectors.get(own.id) == own
    assert "this collector stays at east" in caplog.text


def test_mpos013_a_change_while_the_collector_starts_does_not_stop_it() -> None:
    """MPOS-013, DB-003: a person set its start mode after the start had read the record.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    fleet = Fleet(())
    own = fleet.add("collectors", s.collector("vakr-01"))
    with fleet.uow() as uow:
        uow.collectors.update(replace(own, starts=CollectorMode.PING), writer=own.managed_by)
        uow.commit()
    now = follow_position(fleet.uow, own, "east")
    assert (now.position, now.starts, now.version) == ("east", CollectorMode.PING, 3)


@pytest.mark.parametrize(("role", "then"), [("primary", "east"), ("peer", "old")])
def test_mpos013_the_start_of_a_collector_takes_the_position_on_a_primary_alone(
    tmp_path: Path, role: str, then: str
) -> None:
    """MPOS-013, MPOS-003, E.90 #9: through the parts of the service; a peer's record is a copy.

    Args:
        tmp_path: The install root.
        role: The node's role.
        then: The position of its collector after the start.

    Returns:
        None

    Raises:
        None
    """
    primary = 'primary_url = "https://vakr-west.example.net"\n' if role == "peer" else ""
    paths = root(tmp_path, f'[node]\nrole = "{role}"\nposition = "east"\n{primary}')
    meta = SqliteMetadataStore(paths.state_dir / "metadata.db")
    factory = sqlite_uow_factory(meta)
    own = resolve_identity(factory, paths.state_dir, "e2e-east", "old")
    meta.close()

    async def started() -> Collector:
        """Build the parts as the service does, and close them.

        Args:
            None

        Returns:
            Collector: Its collector.

        Raises:
            None
        """
        parts = await build_parts(paths)
        await parts.close()
        return parts.collector

    found = asyncio.run(started())
    assert (found.id, found.position) == (own.id, then)
