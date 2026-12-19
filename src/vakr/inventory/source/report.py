"""What vakr tells hirdir of the devices that it watches (META-023, E.43 #30, #31, E.45 #13).

hirdir takes the report as two files: one of items, and one of device groups
for the stacks and clusters. Each row names a device by both keys, and says what
vakr sees of it, if a position has a fresh reading. A row without a status only
says that vakr still watches the device. Missing data is never sent as down.
A row also gives vakr's own state of the device, once hirdir takes it, and the
hardware that vakr saw (P-336, E.46 #36).

Dependencies:
    vakr.query.positions: What vakr sees of each device.
    vakr.inventory.source.records: The bundle, which says what hirdir asked for.
    vakr.inventory.source.report_hardware: The hardware that vakr saw, in hirdir's columns.

Safety:
    Pure. A device that hirdir doesn't give vakr any more has no row: a row would
    register it there again.

Example:
    >>> Row("edge1", "0193a8e2", "0199c1d4").record
    {'hid': '0193a8e2', 'external_id': '0199c1d4'}
"""

from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from vakr.domain.enums import AdminState, DeviceForm
from vakr.domain.ids import DeviceId
from vakr.domain.set_values import StoredSet
from vakr.inventory.source.kept import stamp
from vakr.inventory.source.records import Bundle, SourceDevice
from vakr.inventory.source.report_hardware import GROUPS, seen_columns
from vakr.inventory.source.status import RETIRED, WATCHED
from vakr.logic.status import CompositeRule, CompositeStatus
from vakr.query.positions import Sight

ONLINE, DEGRADED, UNREACHABLE = "online", "degraded", "unreachable"
ITEMS = "items"
"""hirdir's name for the file of items; ``GROUPS`` names the other."""
_GROUP_FORMS = frozenset({DeviceForm.STACK, DeviceForm.CLUSTER})
_BY_ROW = {5: DEGRADED, 6: DEGRADED, 7: ONLINE, 8: ONLINE, 9: ONLINE, 10: ONLINE}
"""hirdir's word for each row of E.2 that has a device answer."""
OWN_STATE_FROM = (1, 1, 0)
"""The first version of the format that has vakr's own state (D-20). hirdir 0.9.26 and earlier
refuse a whole file with a column that they don't know, so vakr waits for such a bundle."""


@dataclass(frozen=True, slots=True)
class Row:
    """One device in a report.

    Attributes:
        name: Its name in vakr, for messages. It is not sent.
        hid: Its key in hirdir.
        id: Its key in vakr, hirdir's ``external_id``.
        status: hirdir's word for what vakr sees, if a reading is fresh.
        observed_at: When vakr saw it.
        own: vakr's own state of it; ``None`` while hirdir doesn't take it.
        seen: The hardware that vakr saw, in hirdir's columns; empty for none (P-336).
    """

    name: str
    hid: str
    id: str
    status: str | None = None
    observed_at: datetime | None = None
    own: AdminState | None = None
    seen: Mapping[str, Any] = field(default_factory=dict)

    @property
    def record(self) -> dict[str, Any]:
        """The row as hirdir's import takes it.

        Args:
            None

        Returns:
            dict[str, Any]: By hirdir's column. What vakr doesn't know is left out.

        Raises:
            None
        """
        said = {"hid": self.hid, "external_id": self.id}
        if self.status is not None and self.observed_at is not None:
            said |= {"observed_status": self.status, "observed_at": stamp(self.observed_at)}
        if self.own is not None:
            said["own_admin_state"] = self.own.value
        return said | dict(self.seen)


@dataclass(frozen=True, slots=True)
class ReportFile:
    """One file of a report.

    Attributes:
        entity: ``items`` or ``device_groups``.
        rows: Its rows, at least one.
    """

    entity: str
    rows: tuple[Row, ...]

    @property
    def envelope(self) -> dict[str, Any]:
        """The file as JSON objects, in the envelope of hirdir's imports.

        Args:
            None

        Returns:
            dict[str, Any]: The file.

        Raises:
            None
        """
        return {"schema": "hirdir/1", "entity": self.entity, "mode": "update",
                "records": [row.record for row in self.rows]}  # fmt: skip


def observed_status(found: CompositeStatus) -> str | None:
    """Say in hirdir's words what vakr sees of a device (the third table of E.43).

    Args:
        found: The status of every position, merged.

    Returns:
        str | None: ``online``, ``degraded`` or ``unreachable``; ``None`` when no position has
        a fresh reading, or while the device is stopped or in maintenance. A Ping device's
        comes from ICMP alone (E.44 #7).

    Raises:
        None
    """
    if found.rule is CompositeRule.ALL_DOWN:
        return UNREACHABLE
    if found.rule is CompositeRule.PARTITION:
        return DEGRADED
    return _BY_ROW.get(found.status.row or 0)


def report_files(bundle: Bundle, audience: str, sights: Iterable[Sight],
                 sets: Mapping[DeviceId, Mapping[str, StoredSet]] | None = None,
                 ) -> tuple[ReportFile, ...]:  # fmt: skip
    """Write the files of a report.

    Args:
        bundle: The last bundle, which says which devices hirdir gives vakr.
        audience: The short name that vakr has in hirdir.
        sights: What vakr sees of each device that is not retired.
        sets: The stored sets of each device, for the hardware it reported; none when absent.

    Returns:
        tuple[ReportFile, ...]: The files that have a row. hirdir refuses an empty one.

    Raises:
        None
    """
    joined = [s for s in sights if s.device.hid is not None]
    by_hid = {str(s.device.hid): s for s in joined}
    by_id = {str(s.device.id): s for s in joined}
    given = [one for one in bundle.devices if _watched(one, audience)]
    live = {one.id for one in given}
    own, stored = takes_own_state(bundle), sets or {}
    rows: dict[str, list[Row]] = {ITEMS: [], GROUPS: []}
    for one in given:
        if (sight := by_hid.get(one.id)) is not None:
            status, at, old = observed_status(sight.found), sight.observed_at, False
        elif (sight := by_id.get(_known_as(one, audience))) and str(sight.device.hid) not in live:
            # New hardware for a device of vakr's, which no apply has taken yet (E.43 #31):
            # what vakr saw is of the old hardware.
            status, at, old = None, None, True
        else:
            continue
        form, device = _form_of(one, sight), sight.device
        entity = GROUPS if form in _GROUP_FORMS else ITEMS
        # hirdir refuses a cluster's whole row when it gives members: a stack alone has them.
        hardware, mine = not old and form is not DeviceForm.CLUSTER, stored.get(device.id, {})
        seen = seen_columns(mine, entity, device) if hardware else {}
        state = device.own_admin_state if own else None
        rows[entity].append(Row(device.name, one.id, str(device.id), status, at, state, seen))
    return tuple(ReportFile(entity, tuple(found)) for entity, found in rows.items() if found)


def takes_own_state(bundle: Bundle) -> bool:
    """Tell whether hirdir takes vakr's own state in a report (E.45 #13).

    Args:
        bundle: The last bundle. Its version of the format says what hirdir knows.

    Returns:
        bool: ``True`` from version 1.1.0 of the format.

    Raises:
        None
    """
    return tuple(int(part) for part in bundle.contract_version.split(".")) >= OWN_STATE_FROM


def _watched(one: SourceDevice, audience: str) -> bool:
    """Tell whether hirdir still asks vakr to watch a device.

    Args:
        one: The device in hirdir.
        audience: The short name that vakr has there.

    Returns:
        bool: ``False`` where vakr's box was cleared, where the device is retired there, and
        where vakr doesn't know the word for its registration (E.43 #3).

    Raises:
        None
    """
    asked = one.registration(audience)
    return asked is not None and asked.status in WATCHED and one.record_status != RETIRED


def _known_as(one: SourceDevice, audience: str) -> str:
    """Return vakr's ID in hirdir's registration.

    Args:
        one: The device in hirdir.
        audience: The short name that vakr has there.

    Returns:
        str: The ID in small letters; empty when hirdir has none.

    Raises:
        None
    """
    asked = one.registration(audience)
    return (asked.id if asked and asked.id else "").lower()


def _form_of(one: SourceDevice, sight: Sight) -> DeviceForm | None:
    """Return a device's form, which chooses its file and what its row says of the hardware.

    Args:
        one: The device in hirdir.
        sight: The device in vakr, whose form counts where the bundle gives none that vakr knows.

    Returns:
        DeviceForm | None: The form; ``device_groups`` takes a stack or a cluster.

    Raises:
        None
    """
    return DeviceForm(one.form) if one.form in DeviceForm else sight.device.from_source.form
