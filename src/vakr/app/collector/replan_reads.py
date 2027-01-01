"""What a re-plan reads: the devices with their plans, this collector's targets, and capacities.

``Replanner`` runs the two reads in a worker thread and applies what they give
on the event loop (``vakr.app.collector.replan``). ``vakr collector once``
builds its one target here too, so it polls as the running collector does.

Dependencies:
    vakr.scheduler.targets: Poll targets from devices.
    vakr.app.collector: The inventory contract and the capacity inputs.

Safety:
    Every read is bounded by the inventory size. The two that read block.

Example:
    >>> from vakr.domain.ids import CollectorId, new_id
    >>> build_targets((), PollDefaults(), new_id(CollectorId), None)
    ()
"""

from collections.abc import Iterable
from dataclasses import replace

from vakr.app.collector.capacity import load_capacity
from vakr.app.collector.inventory import InventorySource
from vakr.collectors.snmp import PollPlan
from vakr.domain.errors import NotFoundError
from vakr.domain.ids import CollectorId, DeviceId, InterfaceId
from vakr.domain.inventory import Device
from vakr.logic.capacity import CapacityInputs
from vakr.ports.metadata import MetadataUnitOfWorkFactory
from vakr.scheduler.targets import PollDefaults, PollTarget, targets_from_devices


def build_targets(
    devices: Iterable[Device], defaults: PollDefaults, collector_id: CollectorId,
    override_s: int | None,
) -> tuple[PollTarget, ...]:  # fmt: skip
    """Resolve devices into poll targets, applying the test-only interval override.

    Args:
        devices: Inventory, in its stable order.
        defaults: ``[polling]`` defaults.
        collector_id: This collector.
        override_s: ``ServiceTimings.poll_interval_override_s``; ``None`` in production.

    Returns:
        tuple[PollTarget, ...]: Enabled, maintenance and Ping devices, but not one that is Off
        for this collector.

    Raises:
        None
    """
    targets = targets_from_devices(devices, defaults, collector_id)
    if override_s is None:
        return targets
    return tuple(
        replace(t, configured_interval_s=override_s, effective_interval_s=override_s)
        for t in targets
    )


def read_inventory(
    inventory: InventorySource,
) -> tuple[int, tuple[Device, ...], dict[DeviceId, PollPlan | None]]:
    """Read the change counter, devices, and plans (blocking; worker thread only).

    Args:
        inventory: The source.

    Returns:
        tuple: The counter, the devices, and each device's plan or ``None``. A
        device removed between the two reads is left out, not an error.

    Raises:
        StorageError: If the metadata database is unavailable.
    """
    counter = inventory.change_counter()
    devices, plans = [], {}
    for device in inventory.devices():
        try:
            plans[device.id] = inventory.poll_plan(device.id)
        except NotFoundError:
            continue  # removed since devices() answered; the next re-plan agrees
        devices.append(device)
    return counter, tuple(devices), plans


def read_capacities(
    uow_factory: MetadataUnitOfWorkFactory, device_ids: Iterable[DeviceId]
) -> dict[DeviceId, dict[InterfaceId, CapacityInputs]]:
    """Read capacity inputs of several devices (blocking; worker thread only).

    Args:
        uow_factory: Units of work on the metadata database.
        device_ids: The devices.

    Returns:
        dict[DeviceId, dict[InterfaceId, CapacityInputs]]: Inputs per device.

    Raises:
        StorageError: If the metadata database is unavailable.
    """
    return {device_id: load_capacity(uow_factory, device_id) for device_id in device_ids}
