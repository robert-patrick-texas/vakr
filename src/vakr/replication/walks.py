"""The peer's discoveries of the devices that the primary does not read (MPOS-010, ADR-042, E.84).

A device that is Off or Ping only at the primary is discovered by the peer.
The peer decides no identity (ADR-024), so it keeps what it found as a
``Walk``: the discovery, and the values of the device's hardware. The primary
takes the walk in its observation pull and applies it by its own rules.

This module has the record, its JSON form with a checksum, and the list of walks
in a partner's state. ``vakr.replication.walk_store`` keeps the walks.

Dependencies:
    vakr.discovery.model, vakr.domain.set_values: What a walk holds.
    vakr.query.jsonable, from_json: The JSON form and its strict reader.

Safety:
    A walk holds what a device says of itself, never a credential. What a partner
    sends is checked before use.

Example:
    >>> listed_walks({"walks": []})
    {}
"""

from dataclasses import dataclass
from datetime import datetime
from typing import Any, cast
from uuid import UUID

from vakr.discovery.model import DiscoveryResult
from vakr.domain.collector_choice import CollectorMode
from vakr.domain.envelope import checksum_of
from vakr.domain.errors import ValidationError
from vakr.domain.ids import CollectorId, DeviceId
from vakr.domain.inventory import Device
from vakr.domain.json_values import JsonValue
from vakr.domain.object_sets import SYSTEM_SET
from vakr.domain.set_values import SetRead, StoredSet
from vakr.query.from_json import from_jsonable
from vakr.query.jsonable import to_jsonable


def handed_over(device: Device, own: CollectorId) -> bool:
    """Tell whether this collector walks a device for another one that does not read it.

    Args:
        device: The device.
        own: This collector.

    Returns:
        bool: True when the device is On here, and Off or Ping only at another collector.

    Raises:
        None
    """
    return device.mode_at(own) is CollectorMode.ON and any(
        c.collector != own and c.mode is not CollectorMode.ON for c in device.collector_choices
    )


@dataclass(frozen=True, slots=True)
class Walk:
    """One discovery of a device by the collector that reads it.

    Attributes:
        device_id: The device.
        collector_id: The collector that walked it.
        found: What discovery found.
        reads: The sets that it read, ``system`` among them.
        drop: Names of the stored sets that the device no longer takes (E.46 #29).
    """

    device_id: DeviceId
    collector_id: CollectorId
    found: DiscoveryResult
    reads: tuple[StoredSet, ...]
    drop: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        """Check that the walk is one device's, and whole.

        Args:
            None

        Returns:
            None

        Raises:
            ValidationError: If a value is another device's or another set's, if the set
                ``system`` is missing, or if the device did not answer.
        """
        for stored in self.reads:
            own = (self.device_id, stored.read.set_name)
            if stored.read.device_id != self.device_id or any(
                (v.device_id, v.set_name) != own for v in stored.values
            ):
                raise ValidationError("a walk holds the values of one device")
        if not self.found.answered or sum(s.read.set_name == SYSTEM_SET for s in self.reads) != 1:
            raise ValidationError("a walk needs an answer, and one read of the set system")

    @property
    def system(self) -> SetRead:
        """The read of the set ``system``: when the walk began, and the address it polled.

        Args:
            None

        Returns:
            SetRead: The read.

        Raises:
            None
        """
        return next(s.read for s in self.reads if s.read.set_name == SYSTEM_SET)


def walk_to_json(walk: Walk) -> dict[str, Any]:
    """Turn a walk into its JSON form, with a checksum.

    Args:
        walk: The walk.

    Returns:
        dict[str, Any]: ``{"walk": ..., "checksum": ...}``.

    Raises:
        None
    """
    body = cast("dict[str, JsonValue]", to_jsonable(walk))
    return {"walk": body, "checksum": checksum_of(body)}


def walk_from_json(doc: object) -> Walk:
    """Read a walk that a partner sent, and check it.

    Args:
        doc: The parsed JSON.

    Returns:
        Walk: The walk.

    Raises:
        ValidationError: If its shape, its checksum or a value is wrong.
    """
    body = doc.get("walk") if isinstance(doc, dict) else None
    if not isinstance(doc, dict) or not isinstance(body, dict):
        raise ValidationError("the walk is malformed")
    if doc.get("checksum") != checksum_of(body):
        raise ValidationError("the walk does not match its checksum")
    try:
        return from_jsonable(Walk, body)
    except ValueError as exc:  # ContractError names the place, never the value
        raise ValidationError(f"the walk is malformed: {exc}") from None


def listed_walks(state: object) -> dict[DeviceId, datetime]:
    """Read the list of walks in a partner's state.

    Args:
        state: The parsed ``observations/state`` answer.

    Returns:
        dict[DeviceId, datetime]: When the walk of each device began; empty for a partner
        whose release knows no walks.

    Raises:
        ValidationError: If the list is malformed or too long.
    """
    listed = state.get("walks") if isinstance(state, dict) else None
    try:
        found = from_jsonable(tuple[tuple[UUID, datetime], ...], listed or [])
    except ValueError as exc:
        raise ValidationError(f"the partner's list of walks is malformed: {exc}") from None
    return {DeviceId(device): at for device, at in found}
