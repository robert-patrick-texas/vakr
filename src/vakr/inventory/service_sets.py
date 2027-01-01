"""The inventory service with object sets: what discovery reads and where it goes (ADR-038).

``SetReadingService`` adds two methods to ``InventoryService`` for the
read of object sets at discovery (DISC-002): ``set_context`` gives what the
choice of sets needs, and ``record_sets`` stores the reads. On a peer,
``PeerInventory`` stands before it: nothing that the peer reads reaches
``record_sets`` there (ADR-024). The primary stores it instead (MPOS-010).

Dependencies:
    vakr.inventory.service, vakr.inventory.planning: The service and the device's facts.
    vakr.policy: The packaged sets and the facts they match on.

Safety:
    Reads and writes the metadata database in the caller's worker thread.

Example:
    >>> SetReadingService.__mro__[1].__name__
    'InventoryService'
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from vakr.domain.errors import NotFoundError
from vakr.domain.ids import DeviceId
from vakr.domain.model_catalog import ModelIndex
from vakr.domain.set_values import StoredSet
from vakr.domain.source import FromSource
from vakr.inventory.planning import device_context
from vakr.inventory.service import InventoryService
from vakr.policy.facts import InterfaceFacts
from vakr.policy.object_sets_file import SetRule, packaged_sets
from vakr.policy.rules import Policy

SOURCE = "discovery"
"""What the history names as the reader of a set."""


@dataclass(frozen=True, slots=True)
class SetContext:
    """What the choice and the read of a device's sets need.

    Attributes:
        facts: The device's facts without its hardware, which the reader adds.
        said: What hirdir declares of it (``Device.from_source``).
        stored: Its stored sets by name.
        rules: The sets, ``entity-physical`` first.
        policy: The collection rules, for ``object_sets_exclude``.
        models: The catalog, indexed, for the model that vakr recognizes (E.49 #3).
    """

    facts: InterfaceFacts
    said: FromSource
    stored: Mapping[str, StoredSet]
    rules: tuple[SetRule, ...]
    policy: Policy
    models: ModelIndex | None = None


class SetReadingService(InventoryService):
    """``InventoryService`` that also reads and stores object sets."""

    def reads_sets(self, device_id: DeviceId) -> bool:  # noqa: ARG002 - contract
        """Tell whether a discovery reads a device's object sets: on a primary, always.

        Args:
            device_id: The device.

        Returns:
            bool: True.

        Raises:
            None
        """
        return True

    def set_context(self, device_id: DeviceId) -> SetContext:
        """Return what the choice and the read of a device's sets need.

        Args:
            device_id: The device.

        Returns:
            SetContext: Its facts, stored sets, the sets and the rules.

        Raises:
            NotFoundError: If the device is gone.
            StorageError: If the store cannot be read.
        """
        with self._lock:
            policy, models = self._inputs.policy, self._inputs.models
        with self._factory() as uow:
            device = uow.devices.get(device_id)
            if device is None:
                raise NotFoundError("device", device_id)
            stored = uow.inventory_values.sets([device_id]).get(device_id, {})
            ctx = device_context(uow, device, stored, models)
        facts = InterfaceFacts(ctx.name, ctx.address, ctx.site, ctx.tags, ctx.groups)
        return SetContext(facts, device.from_source, stored, packaged_sets(), policy, models)

    def record_sets(
        self, device_id: DeviceId, reads: Sequence[StoredSet], drop: Sequence[str]
    ) -> None:
        """Store a discovery's reads of sets, and drop the sets the device no longer takes.

        Args:
            device_id: The device.
            reads: Each read with its values.
            drop: Names of the stored sets to drop (E.46 #29).

        Returns:
            None

        Raises:
            ValidationError: If a read breaks a rule of the store.
            StorageError: If the store cannot be written.
        """
        with self._factory() as uow:
            for stored in reads:
                uow.inventory_values.replace_set(stored.read, stored.values, source=SOURCE)
            for name in drop:
                uow.inventory_values.drop_set(device_id, name)
            uow.commit()
