"""What the changes of a collector share: its refusals, and what it says is left to do (E.89, E.90).

Dependencies:
    vakr.inventory.collector_list, reads: The last report, and the collectors.
    vakr.inventory.collectors: What a start mode does to a device of ``inventory.toml``.

Safety:
    Messages name collectors, tokens by their labels, and commands; never a token.

Example:
    >>> left_to_do("west", ended=True, tokens=[], peer_url="")[0]
    'its replication token is revoked, so its node gets nothing from here any more'
"""

import shlex
from collections.abc import Collection, Sequence
from dataclasses import dataclass
from datetime import datetime

from vakr.domain.catalog import Collector
from vakr.domain.collector_choice import CollectorMode
from vakr.domain.errors import DomainError, StorageError
from vakr.domain.ids import CollectorId
from vakr.domain.plurals import counted
from vakr.inventory.collector_list import REPORTS_WITHIN, Reported, still_reports
from vakr.inventory.collectors import off_everywhere, read_names
from vakr.inventory.model import FILE_OWNER, DeviceEntry
from vakr.inventory.reads import all_devices, expected_collectors
from vakr.ports.metadata import MetadataUnitOfWork

AGAIN = ("its replication token was revoked: `sudo vakr collector add {}` on this node makes a new "
         "one and prints what to do on its node")  # fmt: skip
NONE_OF_IT = ("no replication token has its name; if its node has no other one in force, "
              "`sudo vakr collector add {}` on this node makes one")  # fmt: skip
STAYS = "the devices of today keep what they have"
UNREAD = (f"{FILE_OWNER.label} can't be used now, so vakr did not check it: once it is right, "
          "look at `sudo vakr inventory plan`")  # fmt: skip
NAMED = 10
"""Devices that a refusal names (E.89); it counts the others."""
IN_USE = 2
"""Collectors in use at one time (E.90): this node's own, and one more."""


class CollectorRefusedError(DomainError):
    """A collector can't be changed as things are; the message says what to do."""


@dataclass(frozen=True, slots=True)
class CollectorChange:
    """A collector after a change.

    Attributes:
        collector: The stored record.
        notes: What the change did besides, and what is left to do, in operator words.
    """

    collector: Collector
    notes: tuple[str, ...] = ()


def require_silent(found: Collector, reported: Reported, now: datetime) -> None:
    """Refuse a collector that still runs.

    Args:
        found: The collector.
        reported: Reads when collectors last reported.
        now: Current time (UTC).

    Returns:
        None

    Raises:
        CollectorRefusedError: If it reported lately, or that can't be read.
    """
    try:
        last = reported([found.id]).get(found.id)
    except StorageError as exc:
        raise CollectorRefusedError(f"vakr can't read when {found.name} last reported, so it "
                                    f"may still poll: {exc}") from None  # fmt: skip
    if still_reports(last, now):
        wait = f"{REPORTS_WITHIN.seconds // 60} minutes"
        raise CollectorRefusedError(
            f"{found.name} reported in the last {wait}; stop it first (`sudo systemctl disable "
            f"--now vakr-collector` on its node), then wait {wait}")  # fmt: skip


def require_room(
    uow: MetadataUnitOfWork, own: Collection[CollectorId], wanted: CollectorId
) -> None:
    """Refuse a third collector in use (E.90): vakr has two positions.

    Every way in comes here: a person adds one, or restores one, and a node registers itself.

    Args:
        uow: The unit of work, after its write.
        own: This node's own collector, if it is known.
        wanted: The collector that comes into use.

    Returns:
        None

    Raises:
        CollectorRefusedError: With the one that has the second position.
    """
    living = expected_collectors(uow)
    if len(living) <= IN_USE:
        return
    there = next((c for c in living if c.id != wanted and c.id not in own), living[0])
    raise CollectorRefusedError(f"vakr has two positions, and {there.name} has the second; first "
                                f"run `sudo vakr collector retire {there.name}`")  # fmt: skip


def require_start(uow: MetadataUnitOfWork, off: Collector) -> None:
    """Refuse to leave every collector in use with the start mode Off.

    Args:
        uow: The unit of work, after its write.
        off: The collector that is to start Off, or is retired.

    Returns:
        None

    Raises:
        CollectorRefusedError: If nobody would poll a device that is added later.
    """
    living = expected_collectors(uow)
    if not living or any(c.starts is not CollectorMode.OFF for c in living):
        return
    other = next((c for c in living if c.id != off.id), None)
    if other is None:
        raise CollectorRefusedError(f"{off.name} is the only collector, so it can't start Off")
    raise CollectorRefusedError(
        f"{other.name} starts Off too, so nobody would poll a new device; first run "
        f"`sudo vakr collector start {other.name} on`")  # fmt: skip


def require_filed(uow: MetadataUnitOfWork, off: Collector, filed: Sequence[DeviceEntry]) -> None:
    """Refuse a start mode that leaves a device of ``inventory.toml`` with no collector.

    The next apply of the file would be refused for it, and with it every other device.

    Args:
        uow: The unit of work, after its write.
        off: The collector that is to start Off.
        filed: The devices of the file as it is now.

    Returns:
        None

    Raises:
        CollectorRefusedError: With the number of devices, up to ``NAMED`` names, and what to
            write in the file.
    """
    living = expected_collectors(uow)
    left = [e.name for e in filed if off.name in read_names(e, living, None).stopped]
    if left:
        raise CollectorRefusedError(
            f"nobody would poll {counted(len(left), 'device')} of {FILE_OWNER.label}: "
            f"{names_of(left)}; first name {off.name} in `collectors_on` of each")  # fmt: skip


def require_others_poll(uow: MetadataUnitOfWork, gone: Collector) -> None:
    """Refuse to leave a device that no collector polls.

    Args:
        uow: The unit of work in which the collector is retired already.
        gone: The collector, under its old name.

    Returns:
        None

    Raises:
        CollectorRefusedError: With the number of devices, up to ``NAMED`` names, and the command
            that turns another collector on for them.
    """
    others = expected_collectors(uow)
    left = [d for d in all_devices(uow, include_retired=False) if off_everywhere(d, others)]
    if not left:
        return
    say = [f"without {gone.name} no collector would poll {counted(len(left), 'device')}: "
           f"{names_of([d.name for d in left])}"]  # fmt: skip
    ours = [d.name for d in left if d.managed_by != FILE_OWNER]
    if not others:
        say.append("vakr has no other collector")
    elif ours:
        command = shlex.join(["vakr", "device", "collector", others[0].name, "on", *ours[:NAMED]])
        say.append(f"first turn another collector on for them, such as `sudo {command}`")
    if others and len(ours) < len(left):
        say.append(
            f"{FILE_OWNER.label} decides for {len(left) - len(ours)} of them: change it there"
        )
    raise CollectorRefusedError("; ".join(say))


def names_of(names: Sequence[str]) -> str:
    """Name some devices, and count the others.

    Args:
        names: Their names.

    Returns:
        str: Such as ``r1, r2 and 3 more``, after ``NAMED`` names.

    Raises:
        None
    """
    more = f" and {len(names) - NAMED} more" if names[NAMED:] else ""
    return f"{', '.join(names[:NAMED])}{more}"


def left_to_do(name: str, *, ended: bool, tokens: Sequence[str], peer_url: str) -> tuple[str, ...]:
    """Say what a retired collector leaves behind (MPOS-013).

    Args:
        name: The name that it had.
        ended: Whether the token with its name was in force, and is revoked now.
        tokens: The labels of the other tokens in force.
        peer_url: ``node.peer_url`` of this node.

    Returns:
        tuple[str, ...]: One sentence each.

    Raises:
        None
    """
    found = []
    if ended:
        found.append("its replication token is revoked, so its node gets nothing from here any "
                     "more")  # fmt: skip
    elif tokens:
        found.append(
            f"no replication token has its name; if its node uses one of these, revoke it after "
            f"that node has stopped: {', '.join(tokens)} (`sudo vakr replication token revoke "
            "LABEL`)"
        )
    found.append("if its node still runs, stop it there: `sudo systemctl disable --now vakr.target "
                 "vakr-collector vakr-api`")  # fmt: skip
    if peer_url:
        found.append(f"this node still asks {peer_url} for observations; if no new node takes "
                     f"the place of {name}, run `sudo vakr setup --peer-url ''` here")  # fmt: skip
    return tuple(found)
