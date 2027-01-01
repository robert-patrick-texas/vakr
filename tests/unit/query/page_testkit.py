"""A fleet of two collectors and three sites for the tests of custom pages (ADR-041, E.61).

Dependencies:
    tests.unit.query.query_testkit, tests.contract.contract_samples; vakr.query.

Example:
    >>> kit = page_fleet()
    >>> sorted(kit.devices)
    ['elm-sw-01', 'mesa-core-01', 'mesa-rtr-01', 'mesa-rtr-02', 'oak-rtr-01', 'old-rtr-01']
"""

from dataclasses import dataclass, field
from uuid import UUID

from tests.contract import contract_samples as samples
from tests.unit.query.query_testkit import Fleet
from vakr.domain.catalog import Group, Tag
from vakr.domain.dashboard_frame import PageAbout
from vakr.domain.dashboard_sections import Section
from vakr.domain.enums import AdminState, InterestClass, InterfaceLifecycle
from vakr.domain.ids import CollectorId, InterfaceId, new_id
from vakr.domain.interfaces import Interface, InterfaceAnnotation
from vakr.domain.inventory import Device, Site
from vakr.domain.regions import Region
from vakr.domain.source import FromSource
from vakr.query.overview import OverviewQueries
from vakr.query.page_basis import PageBasis
from vakr.query.page_sections import section_view
from vakr.query.section_views import SectionView
from vakr.query.settings import QuerySettings

OPERATOR = UUID("0190a3c4-0000-7000-8000-0000000000aa")
HIGH = InterfaceAnnotation(interest=InterestClass.HIGH)
WAN = InterfaceAnnotation(is_wan_circuit=True, carrier="Example ISP", down_bps=50_000_000)


@dataclass
class PageFleet:
    """The fleet, and the records that the tests name.

    Attributes:
        fleet: Stores and clock.
        sites: By name: Mesa and Elm are in the inner region, Oak in none.
        outer: A region around ``inner``.
        inner: The region of Mesa and Elm.
        tag: On ``mesa-core-01``.
        group: Of ``oak-rtr-01``.
        devices: By name; ``old-rtr-01`` is retired.
        ports: By ``"<device> <ifName>"``.
    """

    fleet: Fleet
    sites: dict[str, Site]
    outer: Region
    inner: Region
    tag: Tag
    group: Group
    devices: dict[str, Device] = field(default_factory=dict)
    ports: dict[str, Interface] = field(default_factory=dict)

    def overview(self) -> OverviewQueries:
        """Return the services over the fleet.

        Args:
            None

        Returns:
            OverviewQueries: The services.

        Raises:
            None
        """
        f = self.fleet
        return OverviewQueries(f.uow, f.telemetry, QuerySettings(timezone="UTC"), f.clock)

    def view(self, section: Section, device: str | None = None,
             about: PageAbout = PageAbout.SET, position: str = "east") -> SectionView:  # fmt: skip
        """Work out one section.

        Args:
            section: The definition.
            device: The device that the page is open for.
            about: What the page is about.
            position: The collector of the page; another one than east is asked for.

        Returns:
            SectionView: The view.

        Raises:
            None
        """
        one = self.devices[device] if device else None
        asked = None if position == "east" else self.collector(position)
        basis = PageBasis(self.overview(), one, self.collector(position), about, asked=asked)
        return section_view(basis, section)[0]

    def collector(self, position: str) -> CollectorId:
        """Return the ID of a position.

        Args:
            position: Its name.

        Returns:
            CollectorId: The ID.

        Raises:
            KeyError: If there is none.
        """
        return self.fleet.collectors[position].id

    def names(self, view: SectionView) -> list[str]:
        """Name the interfaces of a view.

        Args:
            view: The view.

        Returns:
            list[str]: ``"<device> <ifName>"``, in order.

        Raises:
            None
        """
        return [f"{r.ref.device} {r.ref.name}" for r in view.interfaces]


def page_fleet(
    positions: tuple[str, ...] = ("east", "west"), disabled: tuple[str, ...] = ()
) -> PageFleet:
    """Build the fleet; every collector has a fresh health report.

    Args:
        positions: The collectors.
        disabled: Devices in the state Disabled, by name.

    Returns:
        PageFleet: Six devices, one retired, with WAN, sticky, tiered and retired ports.

    Raises:
        None
    """
    fleet = Fleet(positions)
    outer = fleet.add("regions", samples.region("Americas"))
    inner = fleet.add("regions", samples.region("West", parent_id=outer.id))
    sites = {name: fleet.add("sites", samples.site(name, code=code, region_id=region))
             for name, code, region in (("Mesa", "MES", inner.id), ("Elm", "ELM", inner.id),
                                        ("Oak", "OAK", None))}  # fmt: skip
    tag, group = fleet.add("tags", samples.tag("key")), fleet.add("groups", samples.group("far"))
    kit = PageFleet(fleet, sites, outer, inner, tag, group)
    runs = FromSource(operator_hid=OPERATOR, operator="Example Org")
    for name, site, extra in (
        ("mesa-rtr-02", "Mesa", {}), ("mesa-rtr-01", "Mesa", {"from_source": runs}),
        ("mesa-core-01", "Mesa", {"tags": frozenset({tag.id})}), ("elm-sw-01", "Elm", {}),
        ("oak-rtr-01", "Oak", {"groups": frozenset({group.id})}),
        ("old-rtr-01", "Oak", {"own_admin_state": AdminState.RETIRED}),
    ):  # fmt: skip
        state = {"own_admin_state": AdminState.DISABLED} if name in disabled else {}
        kit.devices[name] = fleet.device(name, site_id=sites[site].id, **(extra | state))
    away = InterfaceAnnotation(is_wan_circuit=True, site_override=sites["Oak"].id)
    for name, port, extra in (
        ("mesa-rtr-01", "Gi0/0/0", {"annotation": WAN}),
        ("mesa-rtr-01", "Gi0/0/1", {"annotation": InterfaceAnnotation(sticky=True)}),
        ("mesa-rtr-01", "Gi0/0/2", {"annotation": HIGH}),
        ("mesa-rtr-01", "Gi0/0/3", {}),
        ("mesa-rtr-01", "Gi0/0/4",
         {"annotation": InterfaceAnnotation(interest=InterestClass.IGNORED)}),
        ("mesa-rtr-01", "Gi0/0/5", {"lifecycle": InterfaceLifecycle.RETIRED}),
        ("mesa-core-01", "Gi1/0/1", {"annotation": away}),
        ("elm-sw-01", "Gi1/0/1", {}),
    ):  # fmt: skip
        kit.ports[f"{name} {port}"] = fleet.interface(kit.devices[name], port, if_type=6,
                                                          if_high_speed=1000, **extra)  # fmt: skip
    for position in positions:
        fleet.health(position=position)
    return kit


def lost(n: int = 1) -> tuple[InterfaceId, ...]:
    """Return IDs that no interface has.

    Args:
        n: How many.

    Returns:
        tuple[InterfaceId, ...]: The IDs.

    Raises:
        None
    """
    return tuple(new_id(InterfaceId) for _ in range(n))
