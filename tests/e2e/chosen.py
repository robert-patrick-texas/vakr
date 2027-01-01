"""Three routers for which a person chose who polls them (MPOS-009, ADR-042, E.86).

The scenario ``chosen`` is the whole fleet of ``tests.e2e.fleet``, polled by both
collectors, and:

- ``remote-rtr``: East is Off, and West alone reads it, its traffic too;
- ``pinged-rtr``: West sends only pings;
- ``dmz-rtr``: East is Off and West sends only pings, so nobody reads its ports.

Dependencies:
    tests.e2e.fleet: The plan's records.

Safety:
    Plans only. Addresses are of a documentation range (RFC 5737); names are invented.

Example:
    >>> [d.name for d in CHOSEN_DEVICES]
    ['remote-rtr', 'pinged-rtr', 'dmz-rtr']
"""

from tests.e2e.fleet import DEVICES, OK, DeviceSpec, IfaceSpec
from vakr.domain.collector_choice import CollectorMode

ON, PING, OFF = CollectorMode.ON, CollectorMode.PING, CollectorMode.OFF
UPLINK = IfaceSpec("Gi0/0/0", 1, "uplink")
CHOSEN_DEVICES = (
    DeviceSpec("remote-rtr", "198.51.100.41", OK, "DAL1", interfaces=(UPLINK,),
               choices=(("east", OFF),)),
    DeviceSpec("pinged-rtr", "198.51.100.42", OK, "DAL1", interfaces=(UPLINK,),
               choices=(("west", PING),)),
    DeviceSpec("dmz-rtr", "198.51.100.43", OK, "DAL1", interfaces=(UPLINK,),
               choices=(("east", OFF), ("west", PING))),
)  # fmt: skip
CHOSEN_FLEET = (*DEVICES, *CHOSEN_DEVICES)
