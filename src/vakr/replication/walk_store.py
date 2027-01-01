"""The files that hold the peer's walks for the primary (MPOS-010, E.84).

``WalkStore`` keeps the newest walk of each device that the primary does not
read, a file each, in ``/var/lib/vakr/replication/walks``. The collector writes
them, and the API serves them to the partner. The name of a file holds the time
of the walk, so the list needs no read of a file.

Dependencies:
    vakr.replication.walks: A walk and its JSON form.
    vakr.replication.role_record: The write that replaces a file whole.

Safety:
    Each file is replaced whole, so a reader never sees half of a walk.

Example:
    >>> FOLDER
    'replication/walks'
"""

import contextlib
import json
import re
from collections.abc import Collection
from datetime import datetime
from pathlib import Path
from typing import Any
from uuid import UUID

from vakr.domain.ids import DeviceId
from vakr.domain.timestamps import from_epoch_us, to_epoch_us
from vakr.replication.role_record import write_json
from vakr.replication.walks import Walk, walk_to_json

FOLDER = "replication/walks"
_NAME = re.compile(r"([0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12})\.(\d{1,16})\.json")


class WalkStore:
    """The newest walk of each device, in files of the state directory."""

    def __init__(self, state_dir: Path) -> None:
        """Bind the store; nothing is made until a walk is kept.

        Args:
            state_dir: The state directory, such as ``/var/lib/vakr``.

        Returns:
            None

        Raises:
            None
        """
        self._folder = state_dir / FOLDER

    def keep(self, walk: Walk) -> None:
        """Keep a walk in place of the device's last one.

        Args:
            walk: The walk.

        Returns:
            None

        Raises:
            OSError: If it cannot be written.
        """
        name = f"{walk.device_id}.{to_epoch_us(walk.system.read_at)}.json"
        write_json(self._folder / name, walk_to_json(walk))
        for path, device_id, _at in self._files():
            if device_id == walk.device_id and path.name != name:
                _discard(path)

    def newest(self) -> dict[DeviceId, datetime]:
        """Return when the walk of each device began.

        Args:
            None

        Returns:
            dict[DeviceId, datetime]: The time (UTC) by device.

        Raises:
            OSError: If the folder is there and cannot be read.
        """
        return {device_id: at for _path, device_id, at in self._files()}

    def read(self, device_id: DeviceId) -> dict[str, Any] | None:
        """Return the newest walk of a device in its JSON form, for the partner to check.

        Args:
            device_id: The device.

        Returns:
            dict[str, Any] | None: The walk; ``None`` when there is none.

        Raises:
            OSError, ValueError: If the file cannot be read.
        """
        for path, found, _at in reversed(self._files()):
            if found == device_id:
                with contextlib.suppress(FileNotFoundError):  # a newer walk took its place
                    doc: dict[str, Any] = json.loads(path.read_bytes())
                    return doc
        return None

    def retain(self, devices: Collection[DeviceId]) -> frozenset[DeviceId]:
        """Drop the walks of every other device.

        Args:
            devices: The devices that the partner does not read.

        Returns:
            frozenset[DeviceId]: Those of them that have a walk.

        Raises:
            OSError: If the folder is there and cannot be read.
        """
        files = self._files()
        for path, device_id, _at in files:
            if device_id not in devices:
                _discard(path)
        return frozenset(device_id for _path, device_id, _at in files if device_id in devices)

    def _files(self) -> list[tuple[Path, DeviceId, datetime]]:
        """List the walks by time, oldest first.

        Args:
            None

        Returns:
            list[tuple[Path, DeviceId, datetime]]: File, device and time.

        Raises:
            OSError: If the folder is there and cannot be read.
        """
        try:
            paths = list(self._folder.iterdir())
        except FileNotFoundError:
            return []
        named = ((p, m) for p in paths if (m := _NAME.fullmatch(p.name)))
        found = [(p, DeviceId(UUID(m[1])), from_epoch_us(int(m[2]))) for p, m in named]
        return sorted(found, key=lambda f: f[2])


def _discard(path: Path) -> None:
    """Remove a walk; one that cannot go now goes at the next plan.

    Args:
        path: A file that ``_files`` listed.

    Returns:
        None

    Raises:
        None
    """
    with contextlib.suppress(OSError):
        path.unlink()
