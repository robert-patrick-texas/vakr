"""What a collector fault means, in operator words (OBS-002).

``vakr icmp probe`` and the check on demand (MPOS-011) say why this host
could not ping. Such a reason is about the collector, never about the device.

Dependencies:
    vakr.ports.icmp: The faults.

Safety:
    Constants only.

Example:
    >>> FAULTS[CollectorFault.LOCAL_NO_ROUTE]
    'this host has no route to the target'
"""

from vakr.ports.icmp import CollectorFault

FAULTS = {
    CollectorFault.PERMISSION_DENIED: "this host refuses unprivileged ICMP to this user's"
    " groups (net.ipv4.ping_group_range); run `vakr doctor` for the fix",
    CollectorFault.FAMILY_UNSUPPORTED: "this host has no ICMP for this address family"
    " (is IPv6 disabled?)",
    CollectorFault.SOCKET_ERROR: "the ICMP socket failed",
    CollectorFault.SOURCE_UNAVAILABLE: "the source address is not configured on this host",
    CollectorFault.SOCKET_LIMIT: "too many different source addresses are in use",
    CollectorFault.OVERLOADED: "the collector was too busy to send it on time",
    CollectorFault.LOCAL_NO_ROUTE: "this host has no route to the target",
    CollectorFault.LOCAL_POLICY: "a local firewall rule or broadcast restriction refused it",
    CollectorFault.SEND_ERROR: "sending failed on this host",
    CollectorFault.RECEIVE_OVERFLOW: "the collector's receive buffer overflowed, so replies"
    " may have been dropped on this host",
    CollectorFault.CANCELLED: "the cycle was cancelled",
}
"""What each collector fault means, for operators."""
