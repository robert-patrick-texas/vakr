"""The one display order of interfaces, in every list (LIFE-007, TUI-006, E.42 #4, E.49 #9).

Operators open a device to look at its uplinks and WAN circuits, so those
come first, by rank: High priority, then Primary that is sticky or a WAN
circuit, then other Primary, then Other, then Ignored (META-011, E.45 #18).
Inside a rank, sticky interfaces come first, then WAN circuits, then a
person's number (``display_rank``, lower first; none last), then the name
in natural order (``Gi1/0/2`` before ``Gi1/0/10``), then the interface
UUID, so the order is total. A list of many devices puts the device's name
after the number and before the interface's name, as before E.49. ``ifIndex``
never decides anything (invariant 6).

The device page's tables, the API's interface lists, the High-priority
page, the overview, the kiosk, the dashboards' filtered widgets and the
TUI's device screen all sort with ``order_key``.

Dependencies:
    vakr.domain.interest: The rank of a tier.
    vakr.logic.natural: Names in natural order.

Safety:
    Pure; the order never changes what is collected.

Example:
    >>> from datetime import UTC, datetime
    >>> from vakr.domain.enums import InterfaceLifecycle
    >>> from vakr.domain.ids import DeviceId, InterfaceId, new_id
    >>> from vakr.domain.ownership import API_MANAGED
    >>> at = datetime(2026, 1, 1, tzinfo=UTC)
    >>> port = Interface(new_id(InterfaceId), new_id(DeviceId), 1, "Gi0/0/1", "", "",
    ...                  InterfaceLifecycle.ACTIVE, API_MANAGED, at, at)
    >>> display_name(port), order_key(port)[:3]
    ('Gi0/0/1', (4, True, True))
"""

from vakr.domain.interest import interest_rank
from vakr.domain.interfaces import Interface
from vakr.logic.natural import natural_key

type NameKey = tuple[tuple[str | int, ...], str]
type OrderKey = tuple[int, bool, bool, bool, int, NameKey, NameKey, str]


def display_name(interface: Interface) -> str:
    """Return the name an operator knows the interface by.

    Args:
        interface: The interface.

    Returns:
        str: ``ifName``, else ``ifDescr``, else ``"(no name)"``.

    Raises:
        None
    """
    return interface.if_name or interface.if_descr or "(no name)"


def order_key(interface: Interface, device: str = "") -> OrderKey:
    """Return the sort key of an interface: tier, sticky, WAN, number, device, name, UUID.

    Args:
        interface: The interface.
        device: Its device's name, in a list of many devices; empty for one device.

    Returns:
        OrderKey: Smaller sorts first.

    Raises:
        None
    """
    a, said = interface.annotation, interface.from_description
    sticky, wan = a.sticky or said.sticky, interface.on_wan_page
    return (
        interest_rank(interface.interest, pinned=sticky or wan),
        not sticky,
        not wan,
        a.display_rank is None,
        a.display_rank or 0,
        natural_key(device),
        natural_key(display_name(interface)),
        str(interface.id),
    )
