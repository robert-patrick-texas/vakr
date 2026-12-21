"""The lifecycle record, its writer, and the device list's order (LIFE-006, TUI-002, LIFE-003).

Stage 1 stores each lifecycle transition it causes, with its source. The
device list, which the TUI shows, orders devices of one bucket and severity
by their most recent change: the newest transition of their interfaces
(7.7, E.29 decision 1, E.51). ``lifecycle.stale_after`` reaches the
collector's inventory service.

Dependencies:
    pytest; tests.unit.query.query_testkit; vakr.inventory.stage1_lifecycle; vakr.query.

Example:
    $ uv run pytest tests/unit/query/test_query_recent_change.py
"""

from datetime import timedelta

from tests.unit.query.query_testkit import NOW, Fleet
from vakr.app.collector.inventory_service import stale_after_from_config
from vakr.config.loader import EffectiveConfig
from vakr.domain.enums import IfAdminStatus, IfOperStatus, InterfaceLifecycle
from vakr.domain.ids import InterfaceId
from vakr.domain.lifecycle import LifecycleReason, LifecycleSource
from vakr.inventory.stage1_lifecycle import StatusEvidence, apply_stage1_status

STALE = timedelta(days=10)


def _down(f: Fleet, iface_id: InterfaceId, minutes: int) -> None:
    """Hand Stage 1's reading of a link that went down to the inventory.

    Args:
        f: The fleet.
        iface_id: The interface.
        minutes: Minutes before ``NOW`` that Stage 1 read it.

    Returns:
        None

    Raises:
        None
    """
    at = NOW - timedelta(minutes=minutes)
    down = StatusEvidence(iface_id, at, IfAdminStatus.UP, IfOperStatus.DOWN)
    assert apply_stage1_status(f.uow, [down], STALE) == 1


def test_life006_stage1_stores_the_transition_it_causes() -> None:
    """LIFE-006: the prior and new state, reason, effective time, and source are kept.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    f = Fleet()
    iface = f.interface(f.device("core1"), "Gi1")
    _down(f, iface.id, 5)
    with f.uow() as uow:
        (stored,) = uow.interfaces.lifecycle_transitions(iface.id)
    assert (stored.prior, stored.new) == (InterfaceLifecycle.ACTIVE, InterfaceLifecycle.INACTIVE)
    assert (stored.reason, stored.source, stored.actor) == (
        LifecycleReason.OPER_NOT_UP, LifecycleSource.STAGE1, None)  # fmt: skip
    assert stored.effective_at == NOW - timedelta(minutes=5)


def test_tui002_the_most_recent_change_orders_devices_of_one_severity() -> None:
    """TUI-002, 7.7: same bucket and severity, then most recent change, then the name.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    f = Fleet()
    names = ("alpha", "beta", "gamma", "delta")
    devices = {n: f.device(n) for n in names}
    links = {n: f.interface(devices[n], "Gi1") for n in names}
    _down(f, links["gamma"].id, 30)
    _down(f, links["beta"].id, 2)
    rows = f.queries().device_list().rows
    assert len({(r.status.bucket, r.status.label) for r in rows}) == 1
    # beta changed last, then gamma; alpha and delta have no change and go by name.
    assert [r.name for r in rows] == ["beta", "gamma", "alpha", "delta"]


def test_life003_lifecycle_stale_after_is_a_setting() -> None:
    """LIFE-003: the key sets the threshold; E.6's 10 days by default.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    assert stale_after_from_config(EffectiveConfig({})) == timedelta(days=10)
    custom = EffectiveConfig({"lifecycle": {"stale_after": "3d"}})
    assert stale_after_from_config(custom) == timedelta(days=3)
