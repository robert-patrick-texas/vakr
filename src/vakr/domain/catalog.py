"""Catalog records: tags, groups, and collectors (blueprint 7.1).

Tags and groups let operators slice inventory for navigation, dashboards,
and policy (META-005). Collectors are polling positions; every observation
names the collector that made it so two positions never blur into one
answer (STATE-004). Like every configurable record they carry a version and
an owner.

Dependencies:
    dataclasses: Frozen, slotted records with ``__post_init__`` invariants.
    vakr.domain.checks, ownership: Shared invariant checks.

Safety:
    No field holds credentials.

Example:
    >>> from vakr.domain.ids import TagId, new_id
    >>> from vakr.domain.ownership import API_MANAGED
    >>> Tag(new_id(TagId), "wan", API_MANAGED).version
    1
"""

from dataclasses import dataclass
from datetime import UTC, datetime

from vakr.domain.checks import (
    require_bool,
    require_enum,
    require_name,
    require_text,
    require_uuid,
)
from vakr.domain.collector_choice import CollectorMode
from vakr.domain.errors import ValidationError
from vakr.domain.ids import CollectorId, GroupId, TagId
from vakr.domain.ownership import ManagedBy, require_record
from vakr.domain.timestamps import require_utc


@dataclass(frozen=True, slots=True)
class Tag:
    """A label for navigation, dashboards, policy, and filtering (META-005).

    Attributes:
        id: Immutable tag UUID.
        name: Unique tag name; the natural key.
        managed_by: Owning source.
        description: Free-form text.
        version: Optimistic-concurrency version.
    """

    id: TagId
    name: str
    managed_by: ManagedBy
    description: str = ""
    version: int = 1

    def __post_init__(self) -> None:
        """Validate the tag.

        Args:
            None

        Returns:
            None

        Raises:
            ValidationError: If a field breaks its rule.
        """
        require_uuid(self.id, "id")
        require_name(self.name, "name")
        require_text(self.description, "description")
        require_record(self.version, self.managed_by)


@dataclass(frozen=True, slots=True)
class Group:
    """A named set of devices; membership is recorded on each device (META-005).

    Attributes:
        id: Immutable group UUID.
        name: Unique group name; the natural key.
        managed_by: Owning source.
        description: Free-form text.
        version: Optimistic-concurrency version.
    """

    id: GroupId
    name: str
    managed_by: ManagedBy
    description: str = ""
    version: int = 1

    def __post_init__(self) -> None:
        """Validate the group.

        Args:
            None

        Returns:
            None

        Raises:
            ValidationError: If a field breaks its rule.
        """
        require_uuid(self.id, "id")
        require_name(self.name, "name")
        require_text(self.description, "description")
        require_record(self.version, self.managed_by)


@dataclass(frozen=True, slots=True)
class Collector:
    """A polling position whose observations are kept separately (STATE-004, 27.5).

    Attributes:
        id: Immutable collector UUID; every observation carries it.
        name: Unique collector name; the natural key.
        position: Position label, such as ``east``, shown beside its data.
        managed_by: Owning source.
        enabled: Whether the collector is expected to poll; a retired one is not.
        version: Optimistic-concurrency version.
        retired_at: When a person retired it (UTC); ``None`` for one in use (MPOS-012).
        starts: What it does with a device that says nothing of it, when the device is added
            (MPOS-013). The device stores it as its own choice, so nothing else reads this.
    """

    id: CollectorId
    name: str
    position: str
    managed_by: ManagedBy
    enabled: bool = True
    version: int = 1
    retired_at: datetime | None = None
    starts: CollectorMode = CollectorMode.ON

    def __post_init__(self) -> None:
        """Validate the collector.

        Args:
            None

        Returns:
            None

        Raises:
            ValidationError: If a field breaks its rule.
        """
        require_uuid(self.id, "id")
        require_name(self.name, "name")
        require_name(self.position, "position")
        require_bool(self.enabled, "enabled")
        require_enum(self.starts, CollectorMode, "starts")
        require_record(self.version, self.managed_by)
        if self.retired_at is not None:
            require_utc(self.retired_at, "retired_at")
            if self.enabled:
                raise ValidationError("a retired collector is not enabled", field="enabled")

    @property
    def made_at(self) -> datetime | None:
        """Return when its ID was made, which a UUIDv7 holds (MPOS-012, MPOS-013).

        Args:
            None

        Returns:
            datetime | None: The time (UTC); ``None`` for an ID of another kind.

        Raises:
            None
        """
        if self.id.version != 7:
            return None
        return datetime.fromtimestamp((self.id.int >> 80) / 1000, UTC)

    def counted_at(self, at: datetime) -> bool:
        """Tell whether what the collector read at a time counts (MPOS-012).

        Args:
            at: The time (UTC).

        Returns:
            bool: True for one in use, and for a retired one before it was retired.

        Raises:
            None
        """
        return self.enabled or (self.retired_at is not None and at < self.retired_at)
