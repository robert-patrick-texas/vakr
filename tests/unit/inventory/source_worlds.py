"""A vakr that takes its inventory from hirdir, for the tests of the plan (META-018, E.43).

``World`` holds one store and applies bundles to it, as ``vakr inventory
apply`` does. A bundle is the example of ``source_bundles`` with a few of its
values changed.

Dependencies:
    tests.unit.inventory.source_bundles: The example bundle.
    vakr.inventory.source: The reader, the plan and the writer.

Example:
    >>> World().apply(replacement()).summary
    '6 add, 3 waiting'
"""

from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any
from uuid import UUID

from tests.contract import contract_samples as samples
from tests.unit.inventory.source_bundles import raw, replacement
from vakr.adapters.memory import memory_uow_factory
from vakr.domain.interfaces import Interface, InterfaceAnnotation
from vakr.domain.inventory import Device, Site
from vakr.domain.regions import Region
from vakr.domain.source import HIRDIR
from vakr.inventory.reads import all_devices, all_regions, all_sites, device_interfaces
from vakr.inventory.source.apply import apply_bundle
from vakr.inventory.source.bundle import check_pull, read_bundle
from vakr.inventory.source.join import confirm
from vakr.inventory.source.leave import adopt, undo
from vakr.inventory.source.pick import Pick
from vakr.inventory.source.plan_model import SourcePlan
from vakr.inventory.source.planner import make_source_plan
from vakr.inventory.source.records import Bundle
from vakr.inventory.source.stored import load_stored
from vakr.inventory.source.terms import Terms
from vakr.ports.clock import ManualClock
from vakr.ports.metadata import MetadataUnitOfWorkFactory

NOW = datetime(2026, 12, 13, 12, tzinfo=UTC)

__all__ = ["World", "replacement"]


def pulled(doc: dict[str, Any]) -> Bundle:
    """Read a bundle as a pull does.

    Args:
        doc: The bundle's JSON objects.

    Returns:
        Bundle: The bundle.

    Raises:
        BundleError: If a pull may not take it.
    """
    bundle = read_bundle(raw(doc))
    check_pull(bundle, "vakr")
    return bundle


class World:
    """One store, and the steps of a pull on it."""

    def __init__(self, factory: MetadataUnitOfWorkFactory | None = None, **terms: Any) -> None:
        """Start with an empty store.

        Args:
            factory: Opens units of work; an in-memory store when left out.
            **terms: What the configuration says, as ``Terms`` takes it.

        Returns:
            None

        Raises:
            None
        """
        self.uow = factory or memory_uow_factory()
        self.terms = Terms(**terms)
        self.clock = ManualClock(NOW)
        self.ported: set[str] = set()

    def plan(self, doc: dict[str, Any]) -> SourcePlan:
        """Plan a bundle and write nothing.

        Args:
            doc: The bundle's JSON objects.

        Returns:
            SourcePlan: The plan.

        Raises:
            None
        """
        with self.uow() as uow:
            return make_source_plan(pulled(doc), load_stored(uow), self.terms, NOW)

    def apply(self, doc: dict[str, Any]) -> SourcePlan:
        """Apply a bundle, and prove that applying it again changes nothing.

        Args:
            doc: The bundle's JSON objects.

        Returns:
            SourcePlan: What was written.

        Raises:
            DomainError: If the store refuses a write.
        """
        done = apply_bundle(self.uow, pulled(doc), self.terms, "cli:netops", self.clock)
        assert self.plan(doc).changes == ()
        return done

    def match(self, doc: dict[str, Any], hid: str | None = None, name: str | None = None
              ) -> list[str]:  # fmt: skip
        """Confirm first matches, as ``vakr inventory match`` does.

        Args:
            doc: The bundle's JSON objects.
            hid: One match; every sure one when left out.
            name: vakr's record, where the two were not proposed.

        Returns:
            list[str]: The matches that were made, such as ``device 'edge1' = exa-rtr-01``.

        Raises:
            MatchError: If that match is not open.
        """
        pick = None if hid is None else Pick(hid, name)
        done = confirm(self.uow, pulled(doc), self.terms, "cli:netops", self.clock, pick)
        return [f"{j.match.kind} {j.match.label} = {j.match.name}" for j in done]

    def undo(self, hid: str) -> str | None:
        """Take a match back, as ``vakr inventory match --undo`` does.

        Args:
            hid: The key in hirdir.

        Returns:
            str | None: vakr's record, if one had the key.

        Raises:
            DomainError: If the store refuses a write.
        """
        return undo(self.uow, UUID(hid), "cli:netops", self.clock)

    def adopt(self) -> dict[str, int]:
        """Give every record back to vakr, as ``vakr inventory adopt`` does.

        Args:
            None

        Returns:
            dict[str, int]: How many of each kind.

        Raises:
            DomainError: If the store refuses a write.
        """
        return dict(adopt(self.uow, "cli:netops", self.clock))

    def store(self, *records: Region | Site | Device | Interface) -> None:
        """Store records as they are.

        Args:
            *records: The records, each after what it names.

        Returns:
            None

        Raises:
            DomainError: If the store refuses one.
        """
        with self.uow() as uow:
            for record in records:
                stores: dict[type, Any] = {
                    Region: uow.regions,
                    Site: uow.sites,
                    Device: uow.devices,
                    Interface: uow.interfaces,
                }
                stores[type(record)].add(record)
            uow.commit()

    def change(self, device: Device, change: Callable[[Device], Device]) -> None:
        """Change a stored device as hirdir's source may.

        Args:
            device: The device, as it was read last.
            change: Returns the new content.

        Returns:
            None

        Raises:
            DomainError: If the store refuses it.
        """
        with self.uow() as uow:
            uow.devices.update(change(device), writer=HIRDIR)
            uow.commit()

    def device(self, name: str) -> Device:
        """Return a stored device.

        Args:
            name: Its name.

        Returns:
            Device: The device.

        Raises:
            StopIteration: If there is none.
        """
        with self.uow() as uow:
            return next(d for d in all_devices(uow) if d.name == name)

    def names(self) -> dict[str, list[str]]:
        """List the names of what is in use.

        Args:
            None

        Returns:
            dict[str, list[str]]: Sorted names by kind.

        Raises:
            None
        """
        with self.uow() as uow:
            return {
                "regions": sorted(r.name for r in all_regions(uow) if not r.retired),
                "sites": sorted(s.name for s in all_sites(uow) if not s.retired),
                "devices": sorted(d.name for d in all_devices(uow, include_retired=False)),
            }

    def site(self, name: str) -> Site:
        """Return a stored site.

        Args:
            name: Its name.

        Returns:
            Site: The site.

        Raises:
            StopIteration: If there is none.
        """
        with self.uow() as uow:
            return next(s for s in all_sites(uow) if s.name == name)

    def region(self, name: str) -> Region:
        """Return a stored region.

        Args:
            name: Its name.

        Returns:
            Region: The region.

        Raises:
            StopIteration: If there is none.
        """
        with self.uow() as uow:
            return next(r for r in all_regions(uow) if r.name == name)

    def port(self, device: str, name: str, **overrides: Any) -> Interface:
        """Store an interface, as discovery does.

        Args:
            device: The device's name.
            name: The name as the device reports it.
            **overrides: Fields of the interface.

        Returns:
            Interface: The interface.

        Raises:
            DomainError: If the store refuses it.
        """
        found = samples.interface(self.device(device).id, name, **overrides)
        self.store(found)
        return found

    def note(self, port: Interface) -> InterfaceAnnotation:
        """Return the annotation of a stored interface.

        Args:
            port: The interface.

        Returns:
            InterfaceAnnotation: The annotation as it is now.

        Raises:
            StopIteration: If there is no such interface.
        """
        with self.uow() as uow:
            return next(i.annotation for i in device_interfaces(uow, port.device_id)
                        if i.id == port.id)  # fmt: skip


def waits(plan: SourcePlan) -> dict[str, str]:
    """Return why each record waits.

    Args:
        plan: The plan.

    Returns:
        dict[str, str]: The reason by ``kind name``.

    Raises:
        None
    """
    return {f"{w.kind} {w.name}": w.reason for w in plan.waiting}


def steps(plan: SourcePlan) -> list[str]:
    """Return the changes in short.

    Args:
        plan: The plan.

    Returns:
        list[str]: Such as ``add site Example Alpha``, in the order of writing.

    Raises:
        None
    """
    return [f"{c.step.value} {c.kind} {c.name}" for c in plan.changes]
