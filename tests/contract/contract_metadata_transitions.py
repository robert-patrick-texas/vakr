"""Interface lifecycle transitions are stored, bounded, and read per device (LIFE-006, TUI-002).

``set_lifecycle`` stores the transitions that led to the new state in the same
unit of work. Each interface keeps its newest ``MAX_TRANSITIONS``; the oldest go
first. ``last_changes`` gives each device's newest transition time in one
read, for the device list's 7.7 order (E.51).

Subclass ``MetadataTransitionsContract`` in an adapter's test module; the
adapter's ``conftest.py`` supplies ``metadata_uow_factory``.

Dependencies:
    pytest; tests.contract.contract_samples; vakr.domain.lifecycle; vakr.ports.metadata.

Example:
    $ uv run pytest tests/contract -k MetadataTransitions
"""

from datetime import timedelta

from tests.contract import contract_samples as s
from vakr.domain.enums import InterfaceLifecycle
from vakr.domain.lifecycle import (
    MAX_TRANSITIONS,
    LifecycleReason,
    LifecycleSource,
    LifecycleTransition,
)
from vakr.ports.metadata import MetadataUnitOfWorkFactory

ACTIVE, INACTIVE = InterfaceLifecycle.ACTIVE, InterfaceLifecycle.INACTIVE


def _flip(prior: InterfaceLifecycle, n: int) -> LifecycleTransition:
    """Build the n-th transition of a flapping link.

    Args:
        prior: The state before.
        n: Its number, which sets its time.

    Returns:
        LifecycleTransition: ACTIVE to INACTIVE, or back.

    Raises:
        None
    """
    new = INACTIVE if prior is ACTIVE else ACTIVE
    reason = LifecycleReason.OPER_NOT_UP if new is INACTIVE else LifecycleReason.UP_UP
    return LifecycleTransition(prior, new, reason, s.T0 + n * s.MINUTE, LifecycleSource.STAGE1)


class MetadataTransitionsContract:
    """LIFE-006 and TUI-002 storage rules every metadata adapter must satisfy."""

    def test_life006_set_lifecycle_stores_each_transition_oldest_first(
        self, metadata_uow_factory: MetadataUnitOfWorkFactory
    ) -> None:
        """LIFE-006: prior and new state, reason, effective time, source, and actor are kept.

        Args:
            metadata_uow_factory: Opens units of work on one store.

        Returns:
            None

        Raises:
            None
        """
        dev = s.device()
        iface = s.interface(dev.id)
        stale = LifecycleTransition(
            INACTIVE, InterfaceLifecycle.STALE, LifecycleReason.STALE_AFTER, s.T0,
            LifecycleSource.TIMER,
        )  # fmt: skip
        back = LifecycleTransition(InterfaceLifecycle.STALE, ACTIVE, LifecycleReason.RECONCILED,
                                   s.T0 + s.MINUTE, LifecycleSource.ADMIN, "cli:alice")  # fmt: skip
        with metadata_uow_factory() as uow:
            uow.devices.add(dev)
            uow.interfaces.add(iface)
            assert uow.interfaces.lifecycle_transitions(iface.id) == ()
            uow.interfaces.set_lifecycle(iface.id, ACTIVE, expected_version=1,
                                         at=s.T0 + s.MINUTE, inactive_since=None,
                                         transitions=(stale, back))  # fmt: skip
            uow.commit()
        with metadata_uow_factory() as uow:
            assert uow.interfaces.lifecycle_transitions(iface.id) == (stale, back)
            assert uow.interfaces.last_changes(10) == {dev.id: s.T0 + s.MINUTE}

    def test_life006_each_interface_keeps_only_its_newest_transitions(
        self, metadata_uow_factory: MetadataUnitOfWorkFactory
    ) -> None:
        """LIFE-006, E.51: a flapping link keeps its newest ``MAX_TRANSITIONS``; the oldest go.

        Args:
            metadata_uow_factory: Opens units of work on one store.

        Returns:
            None

        Raises:
            None
        """
        dev = s.device()
        iface = s.interface(dev.id)
        flips, state = [], ACTIVE
        for n in range(MAX_TRANSITIONS + 5):
            flips.append(_flip(state, n))
            state = flips[-1].new
        with metadata_uow_factory() as uow:
            uow.devices.add(dev)
            uow.interfaces.add(iface)
            uow.commit()
        for version, step in enumerate((flips[:50], flips[50:]), start=1):
            with metadata_uow_factory() as uow:
                uow.interfaces.set_lifecycle(iface.id, step[-1].new, expected_version=version,
                                             at=step[-1].effective_at,
                                             inactive_since=step[-1].effective_at
                                             if step[-1].new is INACTIVE else None,
                                             transitions=tuple(step))  # fmt: skip
                uow.commit()
        with metadata_uow_factory() as uow:
            kept = uow.interfaces.lifecycle_transitions(iface.id)
        assert kept == tuple(flips[-MAX_TRANSITIONS:])

    def test_tui002_last_changes_gives_each_devices_newest_transition(
        self, metadata_uow_factory: MetadataUnitOfWorkFactory
    ) -> None:
        """TUI-002: one read returns the newest transition per device, bounded by ``limit``.

        Args:
            metadata_uow_factory: Opens units of work on one store.

        Returns:
            None

        Raises:
            None
        """
        one, two, quiet = s.device("core1"), s.device("core2"), s.device("core3")
        a, b = s.interface(one.id, "Gi1/0/1"), s.interface(one.id, "Gi1/0/2")
        c = s.interface(two.id, "Gi1/0/1")
        with metadata_uow_factory() as uow:
            for dev in (one, two, quiet):
                uow.devices.add(dev)
            for iface in (a, b, c, s.interface(quiet.id, "Gi1/0/1")):
                uow.interfaces.add(iface)
            for iface, n in ((a, 1), (b, 7), (c, 3)):
                down = _flip(ACTIVE, n)
                uow.interfaces.set_lifecycle(iface.id, INACTIVE, expected_version=1,
                                             at=down.effective_at, inactive_since=down.effective_at,
                                             transitions=(down,))  # fmt: skip
            uow.commit()
        with metadata_uow_factory() as uow:
            changes = uow.interfaces.last_changes(10)
            assert changes == {one.id: s.T0 + 7 * s.MINUTE, two.id: s.T0 + 3 * s.MINUTE}
            assert len(uow.interfaces.last_changes(1)) == 1
            assert uow.interfaces.last_changes(10).get(quiet.id) is None
        assert timedelta(0) < changes[one.id] - changes[two.id]
