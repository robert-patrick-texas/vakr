"""Routers for which a person chose who polls them (MPOS-009, ADR-042, E.86, E.87).

The scenario ``choice`` is the fleet of ``tests.e2e.groups``, polled by both collectors, and:

- ``west-rtr-02``: East is Off for a week, and West alone reads it, its internet circuit too;
- ``east-rtr-02``: West took it over from East half an hour ago, and had it for ten minutes once
  before;
- ``remote-rtr``: East is Off, and West alone reads it;
- ``pinged-rtr``: West sends only pings;
- ``dmz-rtr``: East is Off and West sends only pings, so nobody reads its ports.

Dependencies:
    tests.e2e.fleet, groups: The plan's records.

Safety:
    Plans only. Addresses are of a documentation range (RFC 5737); names are invented.

Example:
    >>> [d.name for d in CHOSEN_DEVICES]
    ['remote-rtr', 'pinged-rtr', 'dmz-rtr']
"""

from dataclasses import replace

from tests.e2e.fleet import OK, DeviceSpec, IfaceSpec
from tests.e2e.groups import GROUP_FLEET
from vakr.domain.collector_choice import CollectorMode

ON, PING, OFF = CollectorMode.ON, CollectorMode.PING, CollectorMode.OFF
LONG_AGO = 7 * 24 * 60
"""Minutes before the anchor: before every seeded poll."""
ALONE, MOVED = "west-rtr-02", "east-rtr-02"
"""The router with a circuit that West alone reads, and the one that it took over from East."""
MOVED_MIN = 30
"""Minutes before the anchor at which it did."""
UPLINK = IfaceSpec("Gi0/0/0", 1, "uplink")
EAST_OFF, WEST_PING = ("east", OFF, LONG_AGO), ("west", PING, LONG_AGO)
CHOSEN_DEVICES = tuple(
    DeviceSpec(name, address, OK, "DAL1", interfaces=(UPLINK,), choices=choices)
    for name, address, choices in (
        ("remote-rtr", "198.51.100.41", (EAST_OFF,)),
        ("pinged-rtr", "198.51.100.42", (WEST_PING,)),
        ("dmz-rtr", "198.51.100.43", (EAST_OFF, WEST_PING)),
    )
)
_OF_A_GROUP = {
    ALONE: (EAST_OFF,),
    MOVED: (("east", OFF, 50), ("east", ON, 40), ("east", OFF, MOVED_MIN)),
}
CHOICE_FLEET = (
    *(replace(d, choices=_OF_A_GROUP.get(d.name, ())) for d in GROUP_FLEET),
    *CHOSEN_DEVICES,
)
