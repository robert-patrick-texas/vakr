"""Bounds of admin operations (Appendix E.32, E.85, API-011, DISC-010, MPOS-011).

Every list, wait, and table of operations is bounded here, in one place,
so the blueprint table and the code cannot drift apart. None of these is an
operator option.

Dependencies:
    datetime: Durations.
    vakr.domain.operations: The kinds.
    vakr.domain.paging: The largest list page, which bounds a batch.

Safety:
    Constants only.

Example:
    >>> MAX_ACTIVE, PICKUP_LIMIT.total_seconds()
    (1000, 3600.0)
"""

from datetime import timedelta

from vakr.domain.operations import OperationKind
from vakr.domain.paging import MAX_PAGE_LIMIT

MAX_BATCH = MAX_PAGE_LIMIT
"""Devices one rediscovery request names at most: the largest list page, as for every bulk
change (E.37, E.48)."""
MAX_CHECK_BATCH = 100
"""Devices one request for a check names at most, and one request to the other node (E.85)."""
BATCH = {OperationKind.REDISCOVERY: MAX_BATCH, OperationKind.CHECK: MAX_CHECK_BATCH}
AUDIT_NAMES = 10
"""Device names one batch's audit event lists; the count covers the rest (E.48)."""
MAX_ACTIVE = 1_000
"""Operations queued or running at once; a request beyond them is refused."""
PICKUP_LIMIT = timedelta(hours=1)
"""A queued operation expires this long after the later of its request and the newest claim
of any operation: the queue stood still (E.48 #16)."""
KEEP_FINISHED = timedelta(days=30)
"""Finished operations are purged this long after they ended."""
MAX_FINISHED = 10_000
"""Finished operations kept at most; older ones are purged first."""
PURGE_BATCH = 500
"""Rows one purge statement deletes at most."""
PURGE_BATCHES = 10
"""Purge statements one pass runs at most, so a large backlog drains over several passes."""
CHECK_PICKUP_LIMIT = timedelta(minutes=2)
"""The same for a check: a person waits for it, and an old one would ping for nobody (E.85)."""
RECOVER_READ = 100
"""Running operations of this collector read at start, per statement."""
COLLECTOR_PURGE_INTERVAL_S = 3600.0
"""How often the collector purges finished operations."""
WAIT_POLL_S = 1.0
"""How often ``vakr inventory rediscover --wait`` reads the operation."""
WAIT_DEFAULT_S = 300.0
WAIT_MAX_S = 3600.0
"""``--timeout`` default and maximum, in seconds (minimum 1)."""

CHECKS_AT_ONCE = 25
"""Devices that one collector checks at once; each is one ping and one SNMP read (E.85)."""
CHECK_DEADLINE_S = 25.0
"""The longest that a ping, or an SNMP read, of a check takes, whatever ``[snmp]`` allows."""

EXPIRED_REASON = "no collector picked this up within 1 h; is vakr-collector running?"
CHECK_EXPIRED_REASON = "no collector picked this up within 2 min; is vakr-collector running?"
PICKUP = {OperationKind.REDISCOVERY: (PICKUP_LIMIT, EXPIRED_REASON),
          OperationKind.CHECK: (CHECK_PICKUP_LIMIT, CHECK_EXPIRED_REASON)}  # fmt: skip
"""How long an operation of each kind waits for a collector, and what its record then says."""
RESTART_REASON = "the collector restarted during the {kind}"
"""Why a running operation failed; ``kind`` is the value of its ``OperationKind``."""
PLAN_LAG = timedelta(seconds=15)
"""How long a collector may need to have a device in its plan that it was just turned on for: three
passes (E.85 #7). A rediscovery waits that long before it ends with ``NOT_HERE_REASON``."""
NOT_HERE_REASON = (
    "this collector does not discover the device: it is disabled, retired, in the Ping state, "
    "icmp_only, has no SNMP credential, or is not On at this collector"
)
