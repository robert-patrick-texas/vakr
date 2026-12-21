"""The catalog's address formats: one unicast IP address of a version (E.51).

``snmp.source_ipv4`` and ``snmp.source_ipv6`` name an address that a
collector sends from. Such an address is one unicast address of its family,
written in its standard form, so two spellings never name one address.

Dependencies:
    ipaddress: The standard library's address parser.

Safety:
    The message never repeats the value.

Example:
    >>> unicast_problem(4, "192.0.2.10", "2001:db8::1")
    'expected a unicast IPv4 address in its standard form, such as 192.0.2.10'
"""

import ipaddress


def unicast_problem(version: int, example: str, value: str) -> str | None:
    """Check one unicast address of an IP version, or nothing.

    Args:
        version: 4 or 6.
        example: A documentation address, for the message.
        value: The value; empty names no address.

    Returns:
        str | None: The problem, or ``None``.

    Raises:
        None
    """
    wrong = f"expected a unicast IPv{version} address in its standard form, such as {example}"
    try:
        ip = ipaddress.ip_address(value) if value else None
    except ValueError:
        return wrong
    # An IPv4-mapped address, or a link-local one with no zone, can never be
    # an IPv6 source of its own.
    unusable = isinstance(ip, ipaddress.IPv6Address) and bool(
        ip.ipv4_mapped or (ip.is_link_local and ip.scope_id is None)
    )
    bad = ip is not None and (ip.version != version or str(ip) != value or ip.is_multicast
                              or ip.is_unspecified or value == "255.255.255.255"
                              or unusable)  # fmt: skip
    return wrong if bad else None
