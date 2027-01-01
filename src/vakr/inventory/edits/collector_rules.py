"""What the changes of a collector share: its refusals, and what it says is left to do (E.89, E.90).

Dependencies:
    vakr.inventory.collector_list, reads: The last report, and the collectors.

Safety:
    Messages name collectors, tokens by their labels, and commands; never a token.

Example:
    >>> left_to_do("west", ended=True, tokens=[], peer_url="")[0]
    'its replication token is revoked, so its node gets nothing from here any more'
"""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime

from vakr.domain.catalog import Collector
from vakr.domain.collector_choice import CollectorMode
from vakr.domain.errors import DomainError, StorageError
from vakr.inventory.collector_list import REPORTS_WITHIN, Reported, still_reports
from vakr.inventory.reads import expected_collectors
from vakr.ports.metadata import MetadataUnitOfWork

AGAIN = ("its replication token was revoked: `sudo vakr collector add {}` on this node makes a new "
         "one and prints what to do on its node")  # fmt: skip
STAYS = "the devices of today keep what they have"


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


def require_start(uow: MetadataUnitOfWork) -> None:
    """Refuse to leave every collector in use with the start mode Off.

    Args:
        uow: The unit of work, after its write.

    Returns:
        None

    Raises:
        CollectorRefusedError: If nobody would poll a device that is added later.
    """
    living = expected_collectors(uow)
    if living and all(c.starts is CollectorMode.OFF for c in living):
        raise CollectorRefusedError(
            "every collector would start Off, so nobody would poll a new device; first run "
            f"`sudo vakr collector start {living[0].name} on`")  # fmt: skip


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
            f"no replication token has its name; if its node uses one of these, revoke "
            f"it: {', '.join(tokens)} (`sudo vakr replication token revoke LABEL`)"
        )
    found.append("if its node still runs, stop it there: `sudo systemctl disable --now vakr.target "
                 "vakr-collector vakr-api`")  # fmt: skip
    if peer_url:
        found.append(f"this node still asks {peer_url} for observations; if no new node takes "
                     f"the place of {name}, run `sudo vakr setup --peer-url ''` here")  # fmt: skip
    return tuple(found)
