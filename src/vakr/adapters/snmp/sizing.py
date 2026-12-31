"""How many rows of an SNMP answer fit in one packet of the path (SNMP-017, E.74).

An agent decides the size of its SNMPv2c answer, and nothing in the request
limits it. An answer larger than the path's MTU travels in fragments, and a
firewall or an IPsec tunnel that drops them makes the agent look silent. So
vakr asks only for as many rows as should fit in ``snmp.mtu``: it knows how
large a number can be, assumes a length for a text it has not seen, and
measures the rows that arrive.

Dependencies:
    vakr.ports.snmp: Varbinds and OIDs.

Safety:
    Only lengths are computed here; no value is logged or kept.

Example:
    >>> message_limit(1400, "192.0.2.1"), message_limit(1400, "2001:db8::1")
    (1372, 1352)
    >>> fit(1372, NUMBER_ROW), fit(1372, TEXT_ROW), fit(1372, LONG_ROW)
    (38, 13, 4)
"""

from vakr.ports.snmp import Oid, VarBind
from vakr.ports.snmp.values import ValueKind

IPV4_HEADERS = 28  # IPv4 without options, and UDP
IPV6_HEADERS = 48  # IPv6 without extension headers, and UDP
RESERVE = 230  # E.74: the message around the rows: SNMPv3, SHA-512, a user and a context of 32
NUMBER_ROW = 30  # E.74: a counter's OID with a large ifIndex, and a 64-bit value
TEXT_ROW = 85  # E.74: such an OID, and a text of 64 octets
LONG_ROW = 280  # E.74: such an OID, and the longest DisplayString (255 octets)
_NUMBER_VALUE = 11  # a Counter64 with its tag and length
_LENGTHY = frozenset({ValueKind.OCTET_STRING, ValueKind.OPAQUE, ValueKind.OBJECT_ID})


def message_limit(mtu: int, address: str) -> int:
    """Return the largest SNMP message that fits in one packet.

    Args:
        mtu: The largest IP packet of the path, in bytes.
        address: The agent's resolved IP address.

    Returns:
        int: ``mtu`` without the IP and UDP headers of the address's family.

    Raises:
        None
    """
    return mtu - (IPV6_HEADERS if ":" in address else IPV4_HEADERS)


def fit(limit: int, row: int) -> int:
    """Return how many rows of one size fit in a message.

    Args:
        limit: The largest message, from ``message_limit``.
        row: Bytes of one row, OID and value.

    Returns:
        int: At least 1: a single row is always asked for.

    Raises:
        None
    """
    return max(1, (limit - RESERVE) // row)


def _oid_bytes(oid: Oid) -> int:
    """Return the length of an OID's BER content.

    Args:
        oid: The OID.

    Returns:
        int: One byte for the first two arcs, then 7 bits a byte.

    Raises:
        None
    """
    return 1 + sum(max(1, (arc.bit_length() + 6) // 7) for arc in oid[2:])


def row_bytes(vb: VarBind) -> int:
    """Return the room a row like this one needs.

    A counter grows from 1 byte to 9, so a number counts at its largest. A
    text counts as it is, but never below ``TEXT_ROW``: the next row of the
    column may be longer.

    Args:
        vb: A row that arrived.

    Returns:
        int: Bytes.

    Raises:
        None
    """
    size = _oid_bytes(vb.oid) + 6  # tags and lengths of the pair, the OID, and a long value
    if vb.kind not in _LENGTHY:
        return size + _NUMBER_VALUE
    value = vb.value
    if vb.kind is ValueKind.OBJECT_ID:
        return size + 4 + (_oid_bytes(value) if isinstance(value, tuple) else 0)
    return max(TEXT_ROW, size + 4 + (len(value) if isinstance(value, bytes) else 0))
