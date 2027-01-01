"""Serve this node's own observations to the other position (MPOS-004, MPOS-005, ADR-024).

``ObservationSource`` answers the replication endpoints a partner pulls:

- ``state()``: this node's role and position, and each of its own
  collectors with the oldest and newest seq its replication log holds;
- ``walks()`` and ``walk(device)``: this node's discoveries of the devices
  that the primary does not read (MPOS-010, ``vakr.replication.walks``);
- ``page(collector, after, limit)``: the observations logged after
  ``after``, oldest first, as checksummed envelopes (6.3), within
  ``MAX_FEED_LIMIT`` observations and ``BYTE_BUDGET`` bytes, so an answer
  stays well under the partner client's 8 MiB cap. ``next_after``,
  ``has_more``, ``oldest_seq``, ``newest_seq``, and ``missing`` let the
  partner report a gap honestly instead of guessing.

Only collectors this node ingested are served: a request for any other
collector, the partner's own included, is a ``NotFoundError`` (404).

Dependencies:
    json: Envelope sizes for the byte budget.
    vakr.domain.envelope: Envelopes, exactly as the spool carries them.
    vakr.ports: The feed and the metadata unit of work.

Safety:
    Observations carry no secrets; the answers hold collector UUIDs, names,
    and positions, which the partner already has from metadata.

Example:
    >>> BYTE_BUDGET < 8 * 1024 * 1024
    True
"""

import json
import logging
from collections.abc import Callable
from typing import Any

from vakr.domain.envelope import envelope_to_dict, seal
from vakr.domain.errors import NotFoundError, StorageError, ValidationError
from vakr.domain.ids import BatchId, CollectorId, DeviceId, new_id
from vakr.ports.metadata.unit_of_work import MetadataUnitOfWorkFactory
from vakr.ports.telemetry.replication import FeedPage, ObservationFeed
from vakr.replication.older_form import without_drops
from vakr.replication.walk_store import WalkStore

_LOG = logging.getLogger(__name__)
MAX_FEED_LIMIT = 10_000
"""Most observations one page holds (E.13)."""
BYTE_BUDGET = 6 * 1024 * 1024
"""Envelope bytes one page holds at most: room under the client's 8 MiB cap for the rest."""


class ObservationSource:
    """The serving half of observation replication, behind the API's replication routes."""

    def __init__(
        self,
        local_ids: Callable[[], tuple[CollectorId, ...]],
        feed: Callable[[], ObservationFeed | None],
        uow_factory: MetadataUnitOfWorkFactory,
        walks: WalkStore | None = None,
    ) -> None:
        """Bind the source.

        Args:
            local_ids: This node's own collector UUIDs (its identity file).
            feed: Opens the telemetry store's feed; ``None`` without telemetry.
            uow_factory: Metadata units of work, for collector names and positions.
            walks: The walks that this node keeps for the primary, if any.

        Returns:
            None

        Raises:
            None
        """
        self._local_ids, self._feed, self._uow = local_ids, feed, uow_factory
        self._walks = walks

    def own_ids(self) -> tuple[CollectorId, ...]:
        """Return this node's own collectors.

        Args:
            None

        Returns:
            tuple[CollectorId, ...]: From the identity file; empty before the collector first ran.

        Raises:
            None
        """
        return self._local_ids()

    def state(self) -> list[dict[str, Any]]:
        """Describe each of this node's own collectors and its log bounds.

        Args:
            None

        Returns:
            list[dict]: ``id``, ``name``, ``position``, ``oldest_seq``, ``newest_seq``.

        Raises:
            StorageError: If a database cannot be read.
        """
        feed, found = self._feed(), []
        with self._uow() as uow:
            for cid in self._local_ids():
                record = uow.collectors.get(cid)
                oldest, newest = feed.bounds(cid) if feed is not None else (None, None)
                found.append({"id": str(cid), "name": record.name if record else None,
                              "position": record.position if record else None,
                              "oldest_seq": oldest, "newest_seq": newest})  # fmt: skip
        return found

    def walks(self) -> list[list[str]]:
        """List the walks that this node keeps for the primary.

        The list rides with the state that every pull begins with. So a folder that cannot be read
        is a warning here and an empty list there, and the observations flow on (E.84 #7).

        Args:
            None

        Returns:
            list[list[str]]: The device and when its walk began, for each.

        Raises:
            None
        """
        try:
            newest = {} if self._walks is None else self._walks.newest()
        except OSError as exc:
            _LOG.warning("cannot read the walks kept for the primary: %s", exc.strerror,
                         extra={"event_id": "replication.walks_unavailable"})  # fmt: skip
            newest = {}
        return [[str(device_id), at.isoformat()] for device_id, at in newest.items()]

    def walk(self, device_id: DeviceId) -> dict[str, Any]:
        """Return the newest walk of one device, with its checksum.

        Args:
            device_id: The device.

        Returns:
            dict[str, Any]: The walk in its JSON form.

        Raises:
            NotFoundError: If this node keeps no walk of it.
            StorageError: If the file cannot be read.
        """
        try:
            found = None if self._walks is None else self._walks.read(device_id)
        except (OSError, ValueError) as exc:
            raise StorageError(f"cannot read the walk ({type(exc).__name__})",
                               retryable=True) from None  # fmt: skip
        if found is None:
            raise NotFoundError("walk of device", device_id)
        return found

    def page(
        self, collector: CollectorId, after: int, limit: int, discards: bool = False
    ) -> dict[str, Any]:
        """Return one page of a local collector's logged observations.

        Args:
            collector: One of this node's collectors.
            after: Last seq the partner holds (0 for none).
            limit: 1 to ``MAX_FEED_LIMIT`` observations.
            discards: The partner asks for dropped packets; an older one does not (E.57).

        Returns:
            dict: The page, envelopes oldest first.

        Raises:
            NotFoundError: If ``collector`` is not this node's own.
            ValidationError: If ``after`` or ``limit`` is out of range.
            StorageError: If telemetry is unavailable or cannot be read.
        """
        if collector not in self._local_ids():
            raise NotFoundError("collector", collector)
        if after < 0 or not 1 <= limit <= MAX_FEED_LIMIT:
            raise ValidationError(f"after must be 0 or more and limit 1 to {MAX_FEED_LIMIT}")
        feed = self._feed()
        if feed is None:
            raise StorageError("no telemetry database yet; start the collector", retryable=True)
        return _answer(collector, after, feed.feed(collector, after, limit), discards)


def _answer(collector: CollectorId, after: int, page: FeedPage, discards: bool) -> dict[str, Any]:
    """Encode a page, stopping early at ``BYTE_BUDGET`` (the rest follows next time).

    Args:
        collector: The collector served.
        after: The request's ``after``.
        page: The feed's page.
        discards: Whether envelopes carry dropped packets.

    Returns:
        dict: The wire form of the page.

    Raises:
        None
    """
    batch, size, served, attached, last = new_id(BatchId), 0, [], [], after
    more = page.has_more
    # Status records ride with their poll's SNMP entry (schema 4, E.35), and a partner
    # that predates them ignores the member. They count against the same budget, or a
    # page could outgrow the partner's answer limit and be refused on every retry.
    riders: dict[int, list[dict[str, Any]]] = {}
    for a in page.attached:
        rider = {"seq": a.seq, "envelope": envelope_to_dict(seal(a.observation, batch))}
        riders.setdefault(a.seq, []).append(rider)
    for entry in page.entries:
        wire = envelope_to_dict(seal(entry.observation, batch))
        wire = wire if discards else without_drops(wire)
        rides = riders.get(entry.seq, [])
        size += sum(len(json.dumps(w, separators=(",", ":"), default=str)) for w in (wire, *rides))
        if served and size > BYTE_BUDGET:
            more = True
            break
        served.append({"seq": entry.seq, "envelope": wire})
        attached.extend(rides)
        last = entry.seq
    else:
        last = page.next_after  # entries skipped as missing still advance the cursor
    return {"collector": str(collector), "after": after, "next_after": last, "has_more": more,
            "oldest_seq": page.oldest_seq, "newest_seq": page.newest_seq,
            "missing": sum(1 for seq in page.missing if seq <= last),
            "observations": served, "attachments": attached}  # fmt: skip
