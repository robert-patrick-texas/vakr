"""Four east and four west routers, and four internet circuits, one down for a while (UI-004).

The scenario ``groups`` is the whole fleet of ``tests.e2e.fleet`` and what the browser tests
of combined graphs draw (E.82):

- ``east-rtr-01`` to ``-04`` and ``west-rtr-01`` to ``-04`` with a day of polls. Each has a delay
  of its own, so no line hides another: 9 to 27 ms in the east, 61 to 85 ms in the west.
  ``west-rtr-03`` is Down since ``DOWN_SINCE`` minutes;
- one internet circuit at the first two routers of each side, with a day of samples.
  The one of ``west-rtr-01`` was down in ``OUTAGE``, for 50 minutes, and the other three
  carried a third more meanwhile. vakr reads the counters of ports that are up alone, so
  it has no sample then: never a 0 (SNMP-006, invariant 1). None of the four has a sample in
  ``GAP_MINUTES`` (``tests.e2e.telemetry``), so a sum of them has a true gap there.

Both collectors ping every device. The traffic is ``east``'s alone.

Dependencies:
    tests.e2e.fleet: The plan's records.

Safety:
    Plans only. Addresses are of a documentation range (RFC 5737); names are invented.

Example:
    >>> [d.name for d in GROUP_DEVICES if d.behavior == "fell"]
    ['west-rtr-03']
"""

from dataclasses import replace

from tests.e2e.fleet import DEVICES, FELL, OK, SITES, DeviceSpec, IfaceSpec
from vakr.domain.enums import CircuitType

OUTAGE = range(60, 110)
"""Minutes before the anchor at which one circuit was down."""
INTERNET = ("east-rtr-01", "east-rtr-02", "west-rtr-01", "west-rtr-02")
"""The routers with an internet circuit, ``Gi0/0/0``."""
LOST = "west-rtr-01"
"""The router whose circuit was down."""
GROUP_SITES = (
    *SITES,
    ("East Hub", "EST1", "America/New_York", "United States"),
    ("West Hub", "WST1", "America/Los_Angeles", "United States"),
)
_DELAY_MS = {"east": (8, 13, 19, 26), "west": (60, 67, 75, 84)}


def _circuit(router: str) -> IfaceSpec:
    """Plan the internet circuit of a router.

    Args:
        router: Its name.

    Returns:
        IfaceSpec: ``Gi0/0/0``.

    Raises:
        None
    """
    n = INTERNET.index(router)
    carrier = ("ACME", "Globex")[n % 2]
    lost = router == LOST
    return IfaceSpec(
        "Gi0/0/0", 1, f"{carrier} internet", wan=True, carrier=carrier,
        circuit=f"{carrier.upper()}-800{n + 1}", circuit_type=CircuitType.INTERNET,
        down_mbps=1000, up_mbps=1000, history_h=24,
        outage=OUTAGE if lost else range(0), busier=range(0) if lost else OUTAGE,
    )  # fmt: skip


def _routers(side: str, site: str, first: int) -> tuple[DeviceSpec, ...]:
    """Plan the four routers of one side.

    Args:
        side: ``east`` or ``west``.
        site: Site code.
        first: Last part of the first one's address.

    Returns:
        tuple[DeviceSpec, ...]: The routers.

    Raises:
        None
    """
    names = [f"{side}-rtr-{n:02d}" for n in range(1, 5)]
    return tuple(
        DeviceSpec(
            name, f"198.51.100.{first + n}", FELL if name == "west-rtr-03" else OK, site,
            interfaces=(_circuit(name),) if name in INTERNET else (), kind="router",
            delay_us=_DELAY_MS[side][n] * 1000, history_h=24,
        )
        for n, name in enumerate(names)
    )  # fmt: skip


GROUP_DEVICES = (*_routers("east", "EST1", 21), *_routers("west", "WST1", 31))
GROUP_FLEET = (*DEVICES, *GROUP_DEVICES)
ALONE, MOVED = "west-rtr-02", "east-rtr-02"
"""The router that West alone reads, and the one that it took over from East."""
MOVED_MIN = 30
"""Minutes before the anchor at which it did."""
TRIED_MIN = (50, 40)
"""When West had it for ten minutes once before, in minutes before the anchor."""
CHOICE_FLEET = tuple(
    replace(
        d, east_off={ALONE: ((7 * 24 * 60, 0),), MOVED: (TRIED_MIN, (MOVED_MIN, 0))}.get(d.name, ())
    )
    for d in GROUP_FLEET
)
"""The same routers, with a choice of the collector for two of them (MPOS-009, E.87)."""
