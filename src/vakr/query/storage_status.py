"""Which collectors the telemetry database refuses now, from their spools (13.4, E.24, E.50).

While the database refuses writes, nothing new is stored: no reading and no health
report of the collector. So the views would show "Unknown — no fresh observation" or
"Unknown — collector unavailable", and name neither the database nor its trouble. The
collector writes its spool's ``status.json`` after each failed write, outside the
database, and ``vakr check health`` reads it too. A view on the collector's own node
reads it here, and names the trouble (invariant 3). A partner position's spool is on
its own node: its readings come by replication, and stay as they are.

Dependencies:
    vakr.ingest.status: The spool's ``status.json`` and its one rule.
    vakr.ingest.settings: Where the spools are, and when a status is out of date.

Safety:
    Read-only and bounded: one small file for each collector of this node. A file
    that this account can't read counts as no trouble, without a log line.

Example:
    >>> from datetime import UTC, datetime
    >>> refusing(None, (), datetime(2026, 12, 20, tzinfo=UTC))
    frozenset()
"""

import os
from collections.abc import Sequence
from datetime import datetime

from vakr.domain.catalog import Collector
from vakr.domain.ids import CollectorId
from vakr.domain.timestamps import to_epoch_us
from vakr.ingest.settings import SpoolSettings
from vakr.ingest.state import STATUS_FILE
from vakr.ingest.status import read_status, refuses_writes


def refusing(
    spool: SpoolSettings | None, collectors: Sequence[Collector], now: datetime
) -> frozenset[CollectorId]:
    """Find the collectors of this node whose writes the telemetry database refuses now.

    Args:
        spool: This node's ``[spool]`` settings; ``None`` when they are not known.
        collectors: The collectors to look for; only those with a spool here have one.
        now: Reference time (UTC).

    Returns:
        frozenset[CollectorId]: Those whose newest status says so, and is not older than
        the ``spool`` check of ``vakr check health`` allows (``status_stale_s``).

    Raises:
        None
    """
    if spool is None:
        return frozenset()
    found, now_us, stale_us = set(), to_epoch_us(now), spool.status_stale_s * 1e6
    for c in collectors:
        directory = spool.collector_dir(c.id)
        if not os.access(directory / STATUS_FILE, os.R_OK):
            continue  # absent, or closed to this account: read_status would log it
        status = read_status(directory)
        if status and refuses_writes(status) and now_us - status.taken_us <= stale_us:
            found.add(c.id)
    return frozenset(found)
