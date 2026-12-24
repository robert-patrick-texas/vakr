"""A large site with two collectors, for the pages of sites and of plots (UI-008, MPOS-008, E.60).

The scenario ``campus`` is the whole fleet of ``tests.e2e.fleet`` and one more site,
``Houston Campus``, with more devices than one list shows at once:

- two routers with a WAN circuit each, two core switches, a firewall, 36
  access switches and six wireless controllers. hirdir's type gives each its kind
  (E.60 #17), so the site has four kinds;
- ``hou-acc-29`` to ``hou-acc-36`` answered until 25 minutes before the anchor and
  are Down since then: more than five of one kind with one fault;
- ``hou-acc-05`` loses packets, and ``hou-rtr-02`` is far slower than usual since
  the anchor less three hours (E.60 #3).

Both collectors, ``east`` and ``west``, are healthy here and ping every device. The
traffic is ``east``'s alone. Each device has 76 hours of ping rollups at both, so its
usual delay is known (E.60 #2: 72 hours with a reading).

Dependencies:
    tests.e2e.fleet: The plan's records.
    vakr.domain.rollups: The 15-minute buckets.

Safety:
    Writes only to the relocated install's ``telemetry.db``. Addresses are of a
    documentation range (RFC 5737); names are invented.

Example:
    >>> len(CAMPUS_DEVICES)
    47
"""

from collections.abc import Iterator
from datetime import datetime, timedelta
from itertools import batched
from uuid import UUID

from tests.e2e.fleet import (
    DEVICES,
    FELL,
    LOSS,
    OK,
    SITES,
    SLOW,
    DeviceSpec,
    IfaceSpec,
)
from tests.e2e.metadata import Seeded
from vakr.adapters.sqlite.telemetry import SqliteTelemetry
from vakr.domain.ids import CollectorId
from vakr.domain.rollups import ROLLUP_BUCKET_SECONDS, RollupBucket, bucket_start
from vakr.domain.series import Metric

CAMPUS_SITE = ("Houston Campus", "HOU1", "America/Chicago", "Central")
ROLLUP_HOURS = 76
"""Hours of ping rollups before the native results: more than the 72 that E.60 #2 asks for."""
BUCKET = timedelta(seconds=ROLLUP_BUCKET_SECONDS)
USUAL = {Metric.RTT_MEDIAN_US: 1_200.0, Metric.LOSS_PCT: 0.0, Metric.JITTER_US: 390.0}
"""What each bucket says: the delay and the jitter of ``probe_rtts``, and no loss."""
WRITE_ROWS = 20_000


def _campus() -> tuple[DeviceSpec, ...]:
    """Plan the devices of the campus.

    Args:
        None

    Returns:
        tuple[DeviceSpec, ...]: 47 devices, in the order of their addresses.

    Raises:
        None
    """
    wan = (
        IfaceSpec("Gi0/0/0", 1, "ACME fiber", wan=True, carrier="ACME", circuit="ACME-7001",
                  down_mbps=500, up_mbps=500, history_h=24),
        IfaceSpec("Gi0/0/0", 1, "Globex wave", wan=True, carrier="Globex", circuit="GLX-7002",
                  down_mbps=300, up_mbps=300, history_h=24),
    )  # fmt: skip
    lan = IfaceSpec("Gi0/0/1", 2, "to the core", history_h=1)
    plan: list[tuple[str, str, str, tuple[IfaceSpec, ...]]] = [
        ("hou-rtr-01", OK, "router", (wan[0], lan)),
        ("hou-rtr-02", SLOW, "router", (wan[1], lan)),
        ("hou-core-01", OK, "switch", (lan,)),
        ("hou-core-02", OK, "switch", (lan,)),
        ("hou-fw-01", OK, "firewall", (lan,)),
    ]
    for n in range(1, 37):
        behavior = LOSS if n == 5 else FELL if n >= 29 else OK
        plan.append((f"hou-acc-{n:02d}", behavior, "switch", ()))
    plan += [(f"hou-wlc-{n:02d}", OK, "wireless-controller", ()) for n in range(1, 7)]
    return tuple(
        DeviceSpec(name, f"203.0.113.{20 + n}", behavior, "HOU1", (), (), interfaces, kind)
        for n, (name, behavior, kind, interfaces) in enumerate(plan)
    )


CAMPUS_DEVICES = _campus()
CAMPUS_FLEET = (*DEVICES, *CAMPUS_DEVICES)
CAMPUS_SITES = (*SITES, CAMPUS_SITE)


def ping_rollups(device: UUID, collector: UUID, before: datetime) -> Iterator[RollupBucket]:
    """Yield the ping rollups of one device at one collector.

    Args:
        device: The device.
        collector: The collector.
        before: The end of the last bucket, at the latest (UTC).

    Returns:
        Iterator[RollupBucket]: The delay, the loss and the jitter of each 15 minutes.

    Raises:
        None
    """
    end = bucket_start(before)
    for n in range(1, ROLLUP_HOURS * 4 + 1):
        for metric, value in USUAL.items():
            yield RollupBucket(device, CollectorId(collector), metric, end - n * BUCKET,
                               ROLLUP_BUCKET_SECONDS, 15, 15, 15, value, value, value,
                               value)  # fmt: skip


def seed_usual(backend: SqliteTelemetry, seeded: Seeded, anchor: datetime) -> int:
    """Write three days of ping rollups for every polled device, then the usual figures.

    Args:
        backend: The telemetry backend.
        seeded: The stored fleet.
        anchor: The seed's "now" (UTC).

    Returns:
        int: How many usual figures were worked out.

    Raises:
        None
    """
    rows = (
        bucket
        for name in seeded.healthy
        for device in seeded.devices.values()
        for bucket in ping_rollups(device.id, seeded.collectors[name].id, anchor - 4 * BUCKET)
    )
    for part in batched(rows, WRITE_ROWS, strict=False):
        backend.rollups.write(part)
    done = 0
    while found := backend.usual.refresh(anchor, older_than=anchor, limit=100):
        done += found
    return done
