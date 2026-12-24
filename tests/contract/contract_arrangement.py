"""Contract test: a site's order of devices, and the display settings (UI-005, DB-003, E.60).

Subclass ``ArrangementContract`` in an adapter's test module; the
``metadata_uow_factory`` fixture there supplies units of work.

Dependencies:
    pytest, contract_samples.

Example:
    >>> ArrangementContract.__name__
    'ArrangementContract'
"""

from collections.abc import Callable
from dataclasses import replace
from datetime import UTC, datetime

import pytest

from tests.contract import contract_samples as s
from vakr.domain.display import DisplaySettings, Moves, Shadows
from vakr.domain.errors import ConflictError, ValidationError
from vakr.domain.site_order import DevicePlace, PlacesChangedError
from vakr.ports.metadata import MetadataUnitOfWork

type Factory = Callable[[], MetadataUnitOfWork]
T0 = datetime(2026, 1, 5, 12, tzinfo=UTC)


class ArrangementContract:
    """UI-005, DB-003, E.60: what people arranged, in every metadata backend."""

    def test_e60_20_a_place_is_stored_replaced_and_removed(
        self, metadata_uow_factory: Factory
    ) -> None:
        """E.60 #20, #22: one place for a device; an empty one goes; the device stays as it is.

        Args:
            metadata_uow_factory: Opens units of work on one store.

        Returns:
            None

        Raises:
            None
        """
        dal, aus = s.site("Dallas"), s.site("Austin", code="AUS1")
        plain = {"tags": frozenset(), "groups": frozenset()}
        one, two = (s.device(name, **plain) for name in ("core1", "core2"))
        with metadata_uow_factory() as uow:
            uow.sites.add(dal)
            uow.sites.add(aus)
            uow.devices.add(one)
            uow.devices.add(two)
            uow.commit()
        with metadata_uow_factory() as uow:
            assert uow.places.list_all(limit=10) == ()
            before = uow.change_counter()
            uow.places.put([DevicePlace(one.id, dal.id, 10, True),
                            DevicePlace(two.id, dal.id, None, True)])  # fmt: skip
            uow.commit()
        with metadata_uow_factory() as uow:
            found = {p.device_id: p for p in uow.places.list_all(limit=10)}
            assert found == {one.id: DevicePlace(one.id, dal.id, 10, True),
                             two.id: DevicePlace(two.id, dal.id, None, True)}  # fmt: skip
            assert len(uow.places.list_all(limit=1)) == 1
            assert (uow.devices.get(one.id), uow.change_counter()) == (one, before)
            uow.places.put([DevicePlace(one.id, aus.id, 0), DevicePlace(two.id, dal.id)])
            uow.commit()
        with metadata_uow_factory() as uow:
            assert uow.places.list_all(limit=10) == (DevicePlace(one.id, aus.id, 0),)
            uow.places.put([DevicePlace(one.id, aus.id)])  # not committed
        with metadata_uow_factory() as uow:
            assert len(uow.places.list_all(limit=10)) == 1

    def test_e60_21_a_place_is_compared_at_the_moment_of_the_write(
        self, metadata_uow_factory: Factory
    ) -> None:
        """E.60 #21, DB-003: another unit of work committed after the read, so this one is refused.

        Args:
            metadata_uow_factory: Opens units of work on one store.

        Returns:
            None

        Raises:
            None
        """
        dal, aus = s.site("Dallas"), s.site("Austin", code="AUS1")
        one, two = (s.device(name, tags=frozenset(), groups=frozenset())
                    for name in ("core1", "core2"))  # fmt: skip
        with metadata_uow_factory() as uow:
            uow.sites.add(dal)
            uow.sites.add(aus)
            uow.devices.add(one)
            uow.devices.add(two)
            uow.places.put([DevicePlace(two.id, aus.id, 4)])
            uow.commit()
        blank = [DevicePlace(one.id, dal.id), DevicePlace(two.id, dal.id)]
        with metadata_uow_factory() as uow:
            had = uow.places.put([DevicePlace(one.id, dal.id, 1)], seen=blank)
            uow.commit()
        assert had == {two.id: DevicePlace(two.id, aus.id, 4)}  # a place at another site is none
        with metadata_uow_factory() as uow:
            with pytest.raises(PlacesChangedError) as refused:
                uow.places.put([DevicePlace(one.id, dal.id, 9), DevicePlace(two.id, dal.id, 9)],
                               seen=blank)  # fmt: skip
            assert refused.value.devices == (one.id,)
            uow.commit()  # nothing of the refused change is stored
        with metadata_uow_factory() as uow:
            stored = {p.device_id: p.place for p in uow.places.list_all(limit=10)}
            assert stored == {one.id: 1, two.id: 4}
            now = DevicePlace(one.id, dal.id, 1)
            assert uow.places.put([DevicePlace(one.id, dal.id, 2)], seen=[now])[one.id] == now

    def test_e60_19_display_settings_start_with_defaults_and_check_the_version(
        self, metadata_uow_factory: Factory
    ) -> None:
        """E.60 #19, DB-003: version 1 without a row; a change stores the next; a stale one fails.

        Args:
            metadata_uow_factory: Opens units of work on one store.

        Returns:
            None

        Raises:
            None
        """
        with metadata_uow_factory() as uow:
            first = uow.display.get()
            assert first == DisplaySettings(Moves.LARGE, Shadows.TWELVE, 1, None)
            with pytest.raises(ValidationError, match="time"):
                uow.display.save(first)
            new = uow.display.save(replace(first, moves=Moves.MS_5, updated_at=T0))
            uow.commit()
        assert new == DisplaySettings(Moves.MS_5, Shadows.TWELVE, 2, T0)
        with metadata_uow_factory() as uow:
            assert uow.display.get() == new
            with pytest.raises(ConflictError):
                uow.display.save(replace(first, shadows=Shadows.ALL, updated_at=T0))
            last = uow.display.save(replace(new, shadows=Shadows.ALL))
            uow.commit()
        with metadata_uow_factory() as uow:
            assert (uow.display.get(), last.version) == (last, 3)
