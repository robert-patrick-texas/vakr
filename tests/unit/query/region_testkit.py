"""A fleet in nested regions, with two sites of one name, for the region filter tests (META-014).

Regions: ``Americas`` (code ``AM``) holds ``Central``, which holds ``Texas``;
``EMEA`` holds its own ``Central`` and the retired ``Old``. Each ``Central``
holds a site ``Lab``; only the one in EMEA has a code. ``Dallas`` is in Texas,
``Paris`` in EMEA, and the retired ``Closed`` in Old. Every device is at one
site but ``spare``, which has none. Each has the WAN circuit ``Gi0/0/1``;
``core1`` in Dallas also has ``Gi0/0/2``, whose own site is Paris.

Dependencies:
    tests.contract.contract_samples; tests.unit.query.query_testkit.

Example:
    >>> fleet, ids = regional_fleet()
    >>> len(ids)
    11
"""

from uuid import UUID

from tests.contract import contract_samples as samples
from tests.unit.query.query_testkit import Fleet
from vakr.domain.ids import SiteId
from vakr.domain.interfaces import InterfaceAnnotation

WAN = InterfaceAnnotation(is_wan_circuit=True, carrier="Example ISP")


def _interfaces(fleet: Fleet, ids: dict[str, UUID]) -> None:
    """Add one polled device with a WAN circuit for each site, and one with no site.

    Args:
        fleet: The fleet.
        ids: The IDs of its sites by label.

    Returns:
        None

    Raises:
        None
    """
    for n, (name, site) in enumerate((("core1", "Dallas"), ("lab-us", "Lab US"),
                                      ("lab-eu", "Lab EU"), ("spare", None))):  # fmt: skip
        device = fleet.device(name, site_id=ids[site] if site else None,
                              poll_address=f"192.0.2.{n + 1}")  # fmt: skip
        fleet.poll(device)
        iface = fleet.interface(device, "Gi0/0/1", if_type=6, if_high_speed=1000, annotation=WAN)
        fleet.sample(iface, in_bps=1e8 * (n + 1))
        if name == "core1":
            away = InterfaceAnnotation(site_override=SiteId(ids["Paris"]))
            fleet.interface(device, "Gi0/0/2", if_type=6, if_high_speed=1000, annotation=away)


def regional_fleet(fleet: Fleet | None = None) -> tuple[Fleet, dict[str, UUID]]:
    """Build the fleet.

    Args:
        fleet: The stores to fill; new ones when ``None``.

    Returns:
        tuple: The fleet, and the ID of each region and site by label (``Central US``).

    Raises:
        None
    """
    fleet, ids = fleet or Fleet(), {}
    for label, name, parent, more in (
        ("Americas", "Americas", None, {"code": "AM", "description": "Both continents"}),
        ("Central US", "Central", "Americas", {}),
        ("Texas", "Texas", "Central US", {}),
        ("EMEA", "EMEA", None, {}),
        ("Central EU", "Central", "EMEA", {}),
        ("Old", "Old", "EMEA", {"retired": True}),
    ):
        made = samples.region(name, parent_id=ids[parent] if parent else None, **more)
        ids[label] = fleet.add("regions", made).id
    for label, name, region, more in (
        ("Dallas", "Dallas", "Texas", {"code": "DAL1"}),
        ("Lab US", "Lab", "Central US", {"code": None}),
        ("Lab EU", "Lab", "Central EU", {"code": "LAB2"}),
        ("Paris", "Paris", "EMEA", {"code": None}),
        ("Closed", "Closed", "Old", {"code": None, "retired": True}),
    ):
        site = samples.site(name, region_id=ids[region], **more)
        ids[label] = fleet.add("sites", site).id
    _interfaces(fleet, ids)
    return fleet, ids
