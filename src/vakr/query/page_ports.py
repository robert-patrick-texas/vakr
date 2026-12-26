"""The ports of one answer of a custom page, each choice made once (ADR-041, E.61 #9, E.67).

A page can have 24 lists, and most of them start from the same ports. Each list looked at the
whole inventory and sorted what it found. ``PagePorts`` picks the ports of a scope once, and puts
them in the one order (E.49 #9). That order is total, so the ports that a section takes out of
them are in order too, and nothing sorts them again. The terms of a section choose a device at a
site, so they are asked once for each of these places, and not for each port.

A list by a measured value takes them in the order of the inventory, as every other list does. It
reads them in that order, and when a store is in trouble, that order decides which ports still
have a value.

Dependencies:
    vakr.query.catalog_scope: The rules of every interface list.
    vakr.query.interface_links, interface_sorts, page_devices: Watched ports, the order, terms.

Safety:
    Bounded by the inventory and the 24 sections of a page (E.29, E.61). It lives for one answer
    and holds that answer's inventory, so it never outlives a change.

Example:
    >>> from vakr.adapters.memory import memory_uow_factory
    >>> from vakr.query.catalog_index import IndexCache
    >>> PagePorts(IndexCache(memory_uow_factory()).get()).in_scope(InterfaceScope())
    []
"""

from collections.abc import Sequence

from vakr.domain.dashboard_kinds import Which
from vakr.domain.enums import InterestClass
from vakr.domain.ids import DeviceId, SiteId
from vakr.domain.interfaces import Interface
from vakr.query.catalog_index import CatalogIndex
from vakr.query.catalog_scope import InterfaceScope
from vakr.query.interface_links import watched
from vakr.query.interface_sorts import priority_key
from vakr.query.page_devices import Selector

type Rule = tuple[InterfaceScope, Which | None, bool]
"""A scope, a section's rule, and whether the ports are in the priority order."""
type Place = tuple[DeviceId, SiteId | None]
"""A device, and the site of its port, which can be another one (META-007)."""


class PagePorts:
    """The ports that the lists of one answer show."""

    def __init__(self, index: CatalogIndex) -> None:
        """Start with no choice made.

        Args:
            index: The inventory of the answer.

        Returns:
            None

        Raises:
            None
        """
        self._index = index
        self._scopes: dict[tuple[InterfaceScope, bool], list[Interface]] = {}
        self._ruled: dict[Rule, list[Interface]] = {}
        self._places: dict[Rule, dict[Place, list[int]]] = {}
        self._covered: dict[tuple[Rule, Selector], list[Interface]] = {}

    def in_scope(self, scope: InterfaceScope, *, in_order: bool = True) -> Sequence[Interface]:
        """Return the ports of a scope.

        Args:
            scope: The filters.
            in_order: In the priority order; else in the order of the inventory.

        Returns:
            Sequence[Interface]: The ports. Lists share it, so do not change it.

        Raises:
            None
        """
        key, index = (scope, in_order), self._index
        if key not in self._scopes:
            self._scopes[key] = scope.select(index) if not in_order else sorted(
                self.in_scope(scope, in_order=False), key=lambda i: priority_key(index, i)
            )  # fmt: skip
        return self._scopes[key]

    def covered(
        self, scope: InterfaceScope, selector: Selector, which: Which | None = None, *,
        in_order: bool = True,
    ) -> Sequence[Interface]:  # fmt: skip
        """Return the ports of a scope that a section covers.

        Args:
            scope: The filters.
            selector: The section's devices, the same object for the same terms.
            which: The section's rule.
            in_order: In the priority order; else in the order of the inventory.

        Returns:
            Sequence[Interface]: The ports. Lists share it, so do not change it.

        Raises:
            None
        """
        rule = (scope, which, in_order)
        if rule not in self._ruled:
            found = self.in_scope(scope, in_order=in_order)
            self._ruled[rule] = [i for i in found if follows(which, i)]
        ports, devices = self._ruled[rule], self._index.devices
        if not selector.words:  # no term: every device
            return ports
        if (rule, selector) not in self._covered:
            at = sorted(n for (device, site), found in self._at(rule).items()
                        if selector.covers(devices[device], site) for n in found)  # fmt: skip
            self._covered[rule, selector] = [ports[n] for n in at]
        return self._covered[rule, selector]

    def _at(self, rule: Rule) -> dict[Place, list[int]]:
        """Say where in the list of a rule the ports of each place are.

        Args:
            rule: One whose ports are picked already.

        Returns:
            dict[Place, list[int]]: The positions in that list, by place.

        Raises:
            None
        """
        if rule not in self._places:
            places: dict[Place, list[int]] = {}
            for n, iface in enumerate(self._ruled[rule]):
                site = self._index.site_of(iface)
                places.setdefault((iface.device_id, site.id if site else None), []).append(n)
            self._places[rule] = places
        return self._places[rule]


def follows(which: Which | None, iface: Interface) -> bool:
    """Tell whether an interface follows a section's rule.

    Args:
        which: The rule.
        iface: The interface.

    Returns:
        bool: True when it does; the scope leaves out retired and Ignored ones.

    Raises:
        None
    """
    sticky = iface.annotation.sticky or iface.from_description.sticky
    match which:
        case Which.WAN:
            return iface.on_wan_page
        case Which.WAN_STICKY:
            return iface.on_wan_page or sticky
        case Which.WATCHED:
            return watched(iface)
        case Which.IGNORED:
            return iface.interest is InterestClass.IGNORED
        case _:
            return True
