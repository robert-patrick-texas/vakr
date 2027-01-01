"""Pull the other position's observations, oldest first, idempotently (MPOS-004, MPOS-005).

One ``pull_once`` asks the partner which collectors it serves
(``observations/state``), then, for each, pages ``observations`` after the
cursor held here. Each page is verified (envelope checksums, every
observation the source collector's) and stored with the new cursor in one
transaction (``ReplicaWriter.write_replicated``), so a crash never skips one
and a replay changes nothing. The pass stops when the partner has nothing
newer or the pacing budget is spent; the rest follows next pass. A partner
that no longer holds what this node has not pulled yet is a gap: it is
counted and reported, never hidden (MPOS-005).

A primary also takes two things from the same answers, for the devices that it
does not read itself (``Handover``, MPOS-010): the partner's walks, which the
state lists, and the status records of the ports, which ride with the pages.

Dependencies:
    vakr.replication.client, observation_answers, observation_status: The partner, the checks of
        what it answers, and the record.
    vakr.ports.telemetry.replication: The writer.

Safety:
    Nothing from the partner is trusted unchecked: shapes, UUIDs, seqs, and
    checksums are verified before anything is stored. Errors name the
    partner URL, never the token.

Example:
    >>> PAGE_LIMIT
    10000
"""

from collections.abc import Callable, Sequence
from datetime import datetime
from pathlib import Path
from typing import Any, Protocol

from vakr.domain.errors import StorageError, ValidationError
from vakr.domain.ids import CollectorId
from vakr.domain.observations import Observation
from vakr.ports.clock import Clock
from vakr.ports.telemetry.replication import ReplicaWriter
from vakr.replication import observation_status as rec
from vakr.replication.client import EgressError, PartnerError, PartnerReader
from vakr.replication.observation_answers import checked_collectors, checked_page
from vakr.replication.role_record import PARTNER_FILE, note_partner

PARTNER = PARTNER_FILE.rsplit("/", 1)[-1]
"""The partner's role record, beside the pull record (two primaries, E.39)."""

PAGE_LIMIT = 10_000
"""Observations asked for per page (E.13)."""


class ObservationPullError(Exception):
    """A pull failed; the record says why, and the next pass tries again."""


class Handover(Protocol):
    """What a primary takes from its partner for the devices that it does not read (MPOS-010)."""

    def walks(self, client: PartnerReader, state: Any) -> None:
        """Take the walks that the partner's state lists; a failed one never ends the pull.

        Args:
            client: The partner.
            state: Its parsed ``observations/state`` answer.

        Returns:
            None

        Raises:
            None
        """
        ...

    def follow(self, observations: Sequence[Observation]) -> None:
        """Note the port status records of one stored page.

        Args:
            observations: The page's observations, oldest first.

        Returns:
            None

        Raises:
            None
        """
        ...


class ObservationPuller:
    """Pulls a partner's collectors into this node's telemetry."""

    def __init__(
        self,
        client: PartnerReader,
        writer: ReplicaWriter,
        record: Path,
        clock: Clock,
        local: CollectorId | None,
        register: Callable[[dict[str, Any]], None] | None = None,
        handover: Handover | None = None,
    ) -> None:
        """Bind the puller.

        Args:
            client: The partner client (URL and token).
            writer: Stores pages with their cursor.
            record: The status record file.
            clock: Time source.
            local: This node's own collector, never pulled from a partner.
            register: Records a partner collector in metadata (the primary),
                or ``None`` where metadata arrives by replication (the peer).
            handover: Takes walks and port status (the primary), or ``None`` (the peer).

        Returns:
            None

        Raises:
            None
        """
        self._client, self._writer, self._record = client, writer, record
        self._clock, self._local, self._register = clock, local, register
        self._handover = handover

    def pull_once(self, budget: int) -> int:
        """Pull every partner collector until caught up or ``budget`` observations are stored.

        Args:
            budget: Most observations to store this pass (pacing, E.13).

        Returns:
            int: Observations stored for the first time.

        Raises:
            ObservationPullError: When the pull failed (recorded).
        """
        status = rec.read_status(self._record) or rec.blank()
        status.partner_url, status.last_attempt_at = self._client.base_url, self._now()
        try:
            stored, state = 0, self._client.get_json("observations/state")
            note_partner(self._record.with_name(PARTNER), state, status.last_attempt_at)
            sources = checked_collectors(state, self._local)
            known, refused = self._registered(sources)
            if self._handover is not None and not refused:
                # Before the pages: a newer status follows a walk.
                self._handover.walks(self._client, state)
            for source in known:
                stored += self._drain(source, status, budget - stored)
            if sources:  # a node that was built again has no more of its old collector (E.89)
                here = {str(source["id"]) for source in sources}
                status.sources = {k: v for k, v in status.sources.items() if k in here}
            _require_known(refused)
            status.last_success_at, status.last_error = status.last_attempt_at, None
            status.pulls["ok"] += 1
            rec.write_status(self._record, status)
        except (PartnerError, EgressError, ValidationError, StorageError, OSError) as exc:
            # OSError: partner.json or this record cannot be written (a full disk, say).
            raise ObservationPullError(rec.record_failure(self._record, status, str(exc))) \
                from None  # fmt: skip
        return stored

    def _registered(self, sources: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], list[str]]:
        """Register each partner collector, where that is this node's work.

        Args:
            sources: The collectors as the partner described them.

        Returns:
            tuple[list[dict[str, Any]], list[str]]: Those to pull, and why the others are refused:
            nothing of them is stored.

        Raises:
            StorageError: If the metadata database is unavailable.
        """
        known, refused = [], []
        for source in sources:
            try:
                if self._register is not None:
                    self._register(source)
            except ValidationError as exc:
                refused.append(str(exc))
            else:
                known.append(source)
        return known, refused

    def _drain(self, source: dict[str, Any], status: rec.ObservationPullStatus, budget: int) -> int:
        """Page one partner collector after this node's cursor.

        Args:
            source: The collector as the partner described it.
            status: The record, updated in place.
            budget: Most observations to store.

        Returns:
            int: Observations stored for the first time.

        Raises:
            PartnerError, EgressError, ValidationError, StorageError: As ``pull_once``.
        """
        cid = CollectorId(source["id"])
        entry = status.sources.setdefault(str(cid), rec.SourceStatus())
        entry.name, entry.position, entry.newest_seq = source["name"], source["position"], \
            source["newest_seq"]  # fmt: skip
        cursor, stored = self._writer.cursor(cid) or 0, 0
        if source["newest_seq"] is not None and cursor > source["newest_seq"]:
            self._writer.rewind(cid)  # the partner's log restarted: re-read it (idempotent)
            cursor = 0
        oldest = source["oldest_seq"]
        if oldest is not None and cursor < oldest - 1:
            entry.gaps += oldest - 1 - cursor  # the partner purged these before we asked
        while budget - stored > 0:
            query = {"collector": str(cid), "after": cursor,
                     "limit": min(PAGE_LIMIT, budget - stored),
                     "discards": source["discards"]}  # fmt: skip
            page = checked_page(self._client.get_json("observations", query), cid, cursor)
            result = self._writer.write_replicated(cid, page.observations, page.next_after)
            stored += result.inserted
            if self._handover is not None:
                self._handover.follow(page.observations)
            entry.inserted, entry.duplicates = entry.inserted + result.inserted, \
                entry.duplicates + result.duplicates  # fmt: skip
            entry.gaps += page.missing
            entry.cursor, cursor = page.next_after, page.next_after
            entry.newest_seq = page.newest_seq
            if page.observations:
                newest = max(o.timestamp for o in page.observations)
                if entry.newest_ts is None or newest > datetime.fromisoformat(entry.newest_ts):
                    entry.newest_ts = rec.stamp(newest)
            if not page.has_more or (not page.observations and not page.missing):
                break  # caught up, or a partner that answers "more" with nothing new
        entry.cursor = cursor
        return stored

    def _now(self) -> str:
        """Return the current time for the record.

        Args:
            None

        Returns:
            str: ISO 8601 UTC.

        Raises:
            None
        """
        return rec.stamp(self._clock.now_utc())


def _require_known(refused: Sequence[str]) -> None:
    """End a pull as failed where a collector was refused: a person must decide on it.

    Args:
        refused: Why, for each one; what the known collectors sent is stored by now.

    Returns:
        None

    Raises:
        ValidationError: If there is one.
    """
    if refused:
        raise ValidationError("; ".join(refused))
