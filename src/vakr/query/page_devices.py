"""Which devices the sections of a custom page cover, worked out at each read (ADR-041, E.61 #7).

``Standing`` is every device judged once, the worst first, for all the sections of a page.
``Selector`` turns the terms of a section into one test. A device is chosen when a "with"
term covers it and no "without" term does; without a "with" term it starts from all.

An interface can be at another site than its device (META-007). So the test takes the site
beside the device, and a term by site or region finds the circuits that the site's own
page lists.

Dependencies:
    vakr.domain: Terms and the pattern matcher.
    vakr.query.catalog_index, term_words, views: The inventory, words, and the judged rows.

Safety:
    Bounded: 40 terms, and a pattern takes one step for each character of a name. No
    pattern becomes a regular expression (SEC-019).

Example:
    >>> from vakr.adapters.memory import memory_uow_factory
    >>> from vakr.query.catalog_index import IndexCache
    >>> index = IndexCache(memory_uow_factory()).get()
    >>> Selector(index, (DeviceTerm(TermBy.PATTERN, "*-rtr-*"),), dict).text
    'names like *-rtr-*'
"""

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from uuid import UUID

from vakr.domain.device_terms import UNKNOWN_KIND, DeviceTerm, TermBy
from vakr.domain.enums import AdminState
from vakr.domain.ids import DeviceId, RegionId, SiteId
from vakr.domain.interfaces import Interface
from vakr.domain.inventory import Device
from vakr.domain.name_patterns import NamePattern
from vakr.query.catalog_index import CatalogIndex
from vakr.query.term_words import term_name, terms_text
from vakr.query.views import DeviceRow, HealthView

_MAY_MATCH_NOTHING = frozenset({TermBy.OPERATOR, TermBy.KIND, TermBy.PATTERN})
"""Terms that name no record of vakr, so that nothing can be gone."""
type Test = Callable[[Device, SiteId | None], bool]
type Kinds = Callable[[], Mapping[DeviceId, str]]


@dataclass(frozen=True, slots=True)
class Standing:
    """Every device judged once.

    Attributes:
        rows: Every device that is not retired, the worst first (7.7).
        health: The stores and the collectors.
        truncated: The inventory was larger than one read (E.29).
        finish: Adds to shown rows what is read for them alone: hardware, and since when.
        kinds: Reads the type of each device's recognized model (E.47); once for each answer.
    """

    rows: tuple[DeviceRow, ...]
    health: HealthView
    truncated: bool
    finish: Callable[[Sequence[DeviceRow]], tuple[DeviceRow, ...]]
    kinds: Kinds


class Selector:
    """The devices that a section's terms cover."""

    def __init__(self, index: CatalogIndex, terms: Sequence[DeviceTerm], kinds: Kinds) -> None:
        """Prepare the terms.

        Args:
            index: The inventory.
            terms: The section's terms; none means every device.
            kinds: Reads the kind of each device, for a term by kind alone.

        Returns:
            None

        Raises:
            StorageError: If the kinds are needed and cannot be read.
        """
        self._index, self._terms = index, tuple(terms)
        self._with = [_test(index, t, kinds) for t in terms if not t.without]
        self._without = [_test(index, t, kinds) for t in terms if t.without]
        self._found: dict[tuple[DeviceId, SiteId | None], bool] = {}
        self.text = terms_text(index, terms)

    def covers(self, device: Device, site_id: SiteId | None) -> bool:
        """Tell whether a device, or an interface of it at a site, is chosen.

        Args:
            device: The device.
            site_id: The site of the device, or that of the interface.

        Returns:
            bool: True when it is; never for a retired device.

        Raises:
            None
        """
        key = (device.id, site_id)
        if key not in self._found:  # a device's ports ask the same question many times
            self._found[key] = (
                device.admin_state is not AdminState.RETIRED
                and (not self._with or any(test(device, site_id) for test in self._with))
                and not any(test(device, site_id) for test in self._without)
            )
        return self._found[key]

    def notes(self, covered: int) -> list[str]:
        """Say why a selection covers less than its words, or nothing (review C-10).

        Args:
            covered: How many devices it covers.

        Returns:
            list[str]: Words for a person; empty when there is nothing to say.

        Raises:
            None
        """
        devices = self._index.devices
        named = [devices.get(DeviceId(t.value)) for t in self._terms
                 if t.by is TermBy.DEVICE and isinstance(t.value, UUID) and not t.without
                 ]  # fmt: skip
        retired = [d.name for d in named if d and d.admin_state is AdminState.RETIRED]
        gone = sum(t.by not in _MAY_MATCH_NOTHING and term_name(self._index, t) is None
                   for t in self._terms)  # fmt: skip
        said = []
        if retired:
            rest = f" and {len(retired) - 3} more" if len(retired) > 3 else ""
            said.append(f"Retired, so not shown: {', '.join(retired[:3])}{rest}")
        if gone:
            said.append(f"No longer in vakr: {gone} of the {len(self._terms)} things chosen")
        return said or ([] if covered else ["No device matches this selection now"])

    def rows(self, standing: Standing) -> list[DeviceRow]:
        """Return the rows of the chosen devices.

        Args:
            standing: Every device judged.

        Returns:
            list[DeviceRow]: The chosen ones, the worst first.

        Raises:
            None
        """
        devices = self._index.devices
        return [r for r in standing.rows if (d := devices.get(r.device_id)) is not None
                and self.covers(d, d.site_id)]  # fmt: skip

    def interfaces(self) -> list[Interface]:
        """Return the interfaces of the chosen devices and sites.

        Args:
            None

        Returns:
            list[Interface]: In index order; the interface list leaves out retired and
            Ignored ones.

        Raises:
            None
        """
        index = self._index
        found = []
        for iface in index.interfaces:
            device = index.devices.get(iface.device_id)
            if device is None:
                continue
            site = index.site_of(iface)
            if self.covers(device, site.id if site else None):
                found.append(iface)
        return found


def kind_of(device: Device, seen: Mapping[DeviceId, str]) -> str:
    """Name the kind of a device: the type of its model, by the one rule (E.60 #17).

    Args:
        device: The device.
        seen: The type of each recognized model.

    Returns:
        str: The type that vakr recognizes, else the one that hirdir gives, which comes from
        the same catalog, else ``Kind not known``. Never a guess from the name.

    Raises:
        None
    """
    return seen.get(device.id) or device.from_source.hardware.type or UNKNOWN_KIND


def _test(index: CatalogIndex, term: DeviceTerm, kinds: Kinds) -> Test:
    """Turn one term into a test.

    Args:
        index: The inventory.
        term: The term.
        kinds: Reads the kind of each device.

    Returns:
        Test: Tells whether the term covers a device at a site.

    Raises:
        StorageError: If the kinds are needed and cannot be read.
    """
    if term.by is TermBy.PATTERN:
        pattern = NamePattern(str(term.value))
        return lambda d, _: pattern.matches(d.name)
    if term.by is TermBy.KIND:
        seen, kind = kinds(), str(term.value).casefold()
        return lambda d, _: kind_of(d, seen).casefold() == kind
    if term.by is TermBy.REGION and not isinstance(term.value, str):
        inside = index.sites_at(None, RegionId(term.value)) or frozenset()
        return lambda _, site: site in inside
    held: dict[TermBy, Test] = {
        TermBy.DEVICE: lambda d, _: d.id == term.value,
        TermBy.SITE: lambda _, site: site == term.value,
        TermBy.OPERATOR: lambda d, _: d.from_source.operator_hid == term.value,
        TermBy.TAG: lambda d, _: term.value in d.tags,
        TermBy.GROUP: lambda d, _: term.value in d.groups,
    }
    return held[term.by]
