"""Two primaries: a primary whose partner says it is a primary too (MPOS-006, ADR-024, E.39).

The observation puller records what the partner's state answered in
``partner.json``. A primary whose partner said ``primary`` after this
node's own newest promotion reports CRITICAL node health, naming the node
that looks like the old primary (the one promoted earlier, or never) and
the command to run there. The evidence counts as now for ``FRESH_FOR``
(5 minutes); after that, while no newer answer arrives (the partner is
switched off, say), it is a WARNING that says when the partner was last
seen as a primary. An answer as a peer clears it. It never touches a
target's state. The records keep UTC times; the messages show them in the
master time zone, with the zone named (ADR-039).

Dependencies:
    vakr.replication.role_record: The partner and role records.
    vakr.config.node: The node settings.
    vakr.query.text: Times in the master time zone.

Safety:
    Read-only; messages name positions, URLs, and times.

Example:
    >>> from vakr.config.node import NodeSettings
    >>> east = NodeSettings("primary", "east", "", "https://w")
    >>> two_primaries(east, {"role": "peer"}, None, UTC)
"""

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta, tzinfo
from pathlib import Path
from typing import Any

from vakr.config.node import PRIMARY, NodeSettings
from vakr.query.text import shown
from vakr.replication import role_record

DOC = "docs/operations/two-positions.md#when-the-old-primary-comes-back"
FRESH_FOR = timedelta(minutes=5)
"""How long a partner's "primary" answer counts as now (E.39): ten observation pulls of 30 s,
the same age at which the replication check starts to warn (E.13)."""


@dataclass(frozen=True, slots=True)
class Conflict:
    """A second primary, as this node's records show it.

    Attributes:
        critical: ``True`` while the evidence is fresh (two primaries now); ``False``
            once it is older than ``FRESH_FOR`` (last seen as a primary, silent since).
        text: The summary, naming the node to demote.
        here: This node looks like the old primary: the partner was promoted after it.
    """

    critical: bool
    text: str
    here: bool = False


def conflict_at(state_dir: Path, node: NodeSettings, now: datetime,
                zone: tzinfo) -> Conflict | None:  # fmt: skip
    """Read the records and say whether this node's partner is, or was lately, a primary too.

    Args:
        state_dir: ``/var/lib/vakr``.
        node: This node's settings.
        now: Current time (UTC).
        zone: The master time zone, for the times in the text.

    Returns:
        Conflict | None: CRITICAL while the partner said ``primary`` within
        ``FRESH_FOR``, WARNING after that until it answers otherwise, else ``None``.

    Raises:
        None
    """
    partner = role_record.read_json(state_dir / role_record.PARTNER_FILE)
    own = role_record.promotion(state_dir / role_record.ROLE_FILE)
    why = two_primaries(node, partner, own["at"] if own else None, zone)
    if why is None or partner is None:
        return None
    here = _promoted_later(partner, own["at"] if own else None)
    seen = _moment(partner.get("seen_at"))
    if now - seen <= FRESH_FOR:
        return Conflict(True, why, here)
    where = partner.get("position") or node.peer_url
    when = shown(partner.get("seen_at") or None, zone, "an unknown time")
    advice = "it was promoted after this node, so when it answers again, run `sudo vakr node " \
        "demote` here" if here else \
        "before it rejoins, demote it there (`sudo vakr node demote`)"  # fmt: skip
    return Conflict(False, f"partner {where} was last seen as a primary at {when}, and no "
                    "newer answer has been recorded since (it may be switched off): "
                    f"{advice}; if it is gone for good, "
                    f"remove node.peer_url here ({DOC})", here)  # fmt: skip


def two_primaries(node: NodeSettings, partner: Mapping[str, Any] | None,
                  own_promoted_at: str | None, zone: tzinfo) -> str | None:  # fmt: skip
    """Say why this node and its partner are both primaries, or ``None`` (E.39).

    A partner seen before this node's own promotion does not count: as a
    peer, this node saw its primary say ``primary``, which says nothing
    about whether that old primary is still one.

    Args:
        node: This node's settings.
        partner: ``partner.json``: what the partner's state reported last.
        own_promoted_at: When this node was promoted, if it was.
        zone: The master time zone, for the times in the text.

    Returns:
        str | None: The CRITICAL summary, naming the node to demote.

    Raises:
        None
    """
    if node.is_peer or not node.peer_url or not partner or partner.get("role") != PRIMARY:
        return None
    if own_promoted_at and _moment(partner.get("seen_at")) <= _moment(own_promoted_at):
        return None
    where = partner.get("position") or node.peer_url
    if _promoted_later(partner, own_promoted_at):
        advice = f"{where} was promoted at {shown(partner['promoted_at'], zone)}: this node " \
            "looks like the " \
            "old primary; run `sudo vakr node demote` here"  # fmt: skip
    elif own_promoted_at:
        advice = f"this node was promoted at {shown(own_promoted_at, zone)}: {where} looks " \
            "like the old primary; run `sudo vakr node demote` there"  # fmt: skip
    else:
        advice = "run `sudo vakr node demote` on the node whose metadata edits may be discarded"
    return f"two primaries: this node and {where} both have node.role = primary, and " \
        f"metadata edits on either diverge; {advice} ({DOC})"  # fmt: skip


def _promoted_later(partner: Mapping[str, Any], own_promoted_at: str | None) -> bool:
    """Whether the partner became a primary after this node did.

    Args:
        partner: What the partner's state reported last.
        own_promoted_at: When this node was promoted, if it was.

    Returns:
        bool: ``True`` if this node is the one to demote.

    Raises:
        None
    """
    theirs = partner.get("promoted_at")
    return bool(theirs) and (not own_promoted_at or _moment(theirs) > _moment(own_promoted_at))


def _moment(text: object) -> datetime:
    """Read a recorded time; unreadable or missing is the earliest time.

    Args:
        text: ISO 8601 text from a record.

    Returns:
        datetime: The time (aware), or ``datetime.min`` in UTC.

    Raises:
        None
    """
    try:
        found = datetime.fromisoformat(text) if isinstance(text, str) else None
    except ValueError:
        found = None
    if found is None or found.tzinfo is None:
        return datetime.min.replace(tzinfo=UTC)
    return found
