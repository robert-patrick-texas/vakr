"""Check what a partner answers to an observation pull, before anything is stored (MPOS-004).

``checked_collectors`` reads the partner's state, and ``checked_page`` one page
of observations: shapes, UUIDs, sequence numbers and checksums.

Dependencies:
    vakr.domain.envelope: Envelope verification.
    vakr.replication.attachments: The status records beside a page.

Safety:
    Nothing from the partner is trusted unchecked. Errors quote no value.

Example:
    >>> checked_collectors({"collectors": []}, None)
    []
"""

from typing import Any
from uuid import UUID

from vakr.domain.envelope import envelope_from_dict, open_envelope
from vakr.domain.errors import ValidationError
from vakr.domain.ids import CollectorId
from vakr.domain.observations import Observation
from vakr.replication import observation_status as rec
from vakr.replication.attachments import verified_attachments


class ObservationPage:
    """A verified page of partner observations."""

    __slots__ = ("has_more", "missing", "newest_seq", "next_after", "observations")

    def __init__(self, data: dict[str, Any], observations: list[Observation]) -> None:
        """Hold a page's fields.

        Args:
            data: The checked answer.
            observations: Its verified observations.

        Returns:
            None

        Raises:
            None
        """
        self.observations, self.next_after = observations, int(data["next_after"])
        self.has_more, self.missing = bool(data["has_more"]), int(data.get("missing") or 0)
        self.newest_seq = data["newest_seq"]


def checked_collectors(state: Any, local: CollectorId | None) -> list[dict[str, Any]]:
    """Check the partner's state answer and list the collectors to pull.

    Args:
        state: The parsed ``observations/state`` answer.
        local: This node's own collector.

    Returns:
        list[dict]: Each with a valid ``id``; never this node's own.

    Raises:
        ValidationError: If the answer is malformed, or names this node's collector
            (the partner URL points back at this node).
    """
    collectors = state.get("collectors") if isinstance(state, dict) else None
    if not isinstance(collectors, list) or len(collectors) > rec.MAX_SOURCES:
        raise ValidationError("the partner's observation state is malformed")
    found = []
    for c in collectors:
        if not isinstance(c, dict) or not _seq_or_none(c.get("oldest_seq")) \
                or not _seq_or_none(c.get("newest_seq")):  # fmt: skip
            raise ValidationError("the partner's observation state is malformed")
        try:
            cid = CollectorId(UUID(str(c.get("id"))))
        except ValueError:
            raise ValidationError("the partner's observation state is malformed") from None
        if cid == local:
            raise ValidationError("the partner serves this node's own collector; check "
                                  "node.primary_url or node.peer_url")  # fmt: skip
        found.append({"id": cid, "name": _text(c.get("name")),
                      "position": _text(c.get("position")), "oldest_seq": c.get("oldest_seq"),
                      "newest_seq": c.get("newest_seq"),
                      # An older partner refuses the parameter (API-004, E.57); None sends none.
                      "discards": "true" if state.get("discards") is True else None})  # fmt: skip
    return found


def checked_page(data: Any, source: CollectorId, after: int) -> ObservationPage:
    """Check one page and verify its observations.

    Args:
        data: The parsed ``observations`` answer.
        source: The collector asked for.
        after: The seq asked after.

    Returns:
        ObservationPage: The verified page.

    Raises:
        ValidationError: If the page is malformed, out of order, has a bad
            checksum, or holds another collector's observation.
    """
    ok = isinstance(data, dict) and isinstance(data.get("observations"), list)
    ok = ok and _seq_or_none(data.get("next_after")) and data.get("next_after") is not None
    ok = ok and _seq_or_none(data.get("missing")) and _seq_or_none(data.get("newest_seq"))
    if not ok or data["next_after"] < after or not isinstance(data.get("has_more"), bool):
        raise ValidationError("the partner's observation page is malformed")
    observations, last = [], after
    for item in data["observations"]:
        seq = item.get("seq") if isinstance(item, dict) else None
        if not isinstance(seq, int) or seq <= last or seq > data["next_after"]:
            raise ValidationError("the partner's observation page is out of order")
        observation = open_envelope(envelope_from_dict(item.get("envelope") or {}))
        if observation.collector_id != source:
            raise ValidationError("the partner's page holds another collector's observation")
        observations.append(observation)
        last = seq
    observations.extend(verified_attachments(data, source, after))
    return ObservationPage(data, observations)


def _seq_or_none(value: object) -> bool:
    """Tell whether a value is a seq (a non-negative int) or ``None``.

    Args:
        value: The value.

    Returns:
        bool: ``True`` when acceptable.

    Raises:
        None
    """
    return value is None or (isinstance(value, int) and not isinstance(value, bool) and value >= 0)


def _text(value: object) -> str | None:
    """Return a short label from the partner, or ``None``.

    Args:
        value: The value.

    Returns:
        str | None: At most 64 characters.

    Raises:
        None
    """
    return value[:64] if isinstance(value, str) else None
