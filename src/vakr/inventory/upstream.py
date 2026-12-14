"""The inventory source, as everything outside it needs to know it (META-020, blueprint E.43).

With hirdir as the source, nothing else adds a device, a site or a region, and a
refusal says where a record is changed instead. Both need only two facts of the
configuration: that there is a source, and where its pages are.

Dependencies:
    vakr.config.loader: The effective configuration.
    vakr.domain: The records, to name the page of each one.

Safety:
    Holds an address, never a token. Reads nothing but the configuration.

Example:
    >>> from vakr.config.loader import EffectiveConfig
    >>> upstream_of(EffectiveConfig({})) is None
    True
    >>> Upstream("https://hirdir.example.net").pages["site"]
    'https://hirdir.example.net/geography/site/'
"""

from dataclasses import dataclass
from typing import Any

from vakr.config.loader import EffectiveConfig
from vakr.domain.enums import DeviceForm
from vakr.domain.errors import DomainError
from vakr.domain.interfaces import Interface
from vakr.domain.inventory import Device, Site

KIND_KEY, ADDRESS_KEY = "inventory.source.kind", "inventory.source.address"
_ITEM, _GROUP = "items", "groups"
_PAGES = {
    "region": "geography/region", "site": "geography/site", "circuit": "circuits",
    DeviceForm.SINGLE.value: _ITEM, DeviceForm.CLUSTER_MEMBER.value: _ITEM,
    DeviceForm.STACK.value: _GROUP, DeviceForm.CLUSTER.value: _GROUP,
}  # fmt: skip
"""hirdir's page for each kind of record; a device's kind is its form."""
_THEN = "then run `vakr inventory pull` and `apply` (META-020)"


@dataclass(frozen=True, slots=True)
class Upstream:
    """hirdir, which adds vakr's devices, sites and regions.

    Attributes:
        address: Its own ``https://`` address, without a slash at the end; empty for no links.
    """

    address: str = ""

    @property
    def pages(self) -> dict[str, str]:
        """The address of each kind of record's page, to which the record's key is added.

        Args:
            None

        Returns:
            dict[str, str]: By ``region``, ``site``, ``circuit`` and each form of a device;
            empty without an address.

        Raises:
            None
        """
        if not self.address:
            return {}
        return {kind: f"{self.address}/{page}/" for kind, page in _PAGES.items()}

    def page(self, record: Any) -> str | None:
        """Return the page of one record.

        Args:
            record: A region, a site, a device, or an interface for its circuit.

        Returns:
            str | None: The address; ``None`` without a key in hirdir or without an address.

        Raises:
            None
        """
        hid = record.annotation.circuit_hid if isinstance(record, Interface) else record.hid
        kind = "region"
        if isinstance(record, Device):
            kind = (record.from_source.form or DeviceForm.SINGLE).value
        elif isinstance(record, Interface):
            kind = "circuit"
        elif isinstance(record, Site):
            kind = "site"
        start = self.pages.get(kind)
        return f"{start}{hid}" if start and hid is not None else None


class AddedElsewhereError(DomainError):
    """vakr may not add this record, because the inventory source adds it (E.43 #16)."""


def upstream_of(config: EffectiveConfig) -> Upstream | None:
    """Read the source from the configuration.

    Args:
        config: The effective configuration.

    Returns:
        Upstream | None: ``None`` when vakr works alone.

    Raises:
        None
    """
    if not config.get(KIND_KEY):
        return None
    return Upstream(str(config.get(ADDRESS_KEY) or "").rstrip("/"))


def added_there(upstream: Upstream | None, kind: str) -> str | None:
    """Say why vakr adds no record of a kind itself.

    Args:
        upstream: The source, if there is one.
        kind: ``region``, ``site`` or ``device``.

    Returns:
        str | None: The reason and what to do; ``None`` when vakr works alone.

    Raises:
        None
    """
    if upstream is None:
        return None
    if kind == "device":
        return f"hirdir adds the devices: tick vakr's box on it in hirdir, {_THEN}"
    return (f"hirdir adds the {kind}s, and a {kind} comes with its first device: tick vakr's box "
            f"on a device there in hirdir, {_THEN}")  # fmt: skip


def require_own_add(upstream: Upstream | None, kind: str) -> None:
    """Refuse to add a record that only the source adds.

    Args:
        upstream: The source, if there is one.
        kind: ``region``, ``site`` or ``device``.

    Returns:
        None

    Raises:
        AddedElsewhereError: With a source.
    """
    if why := added_there(upstream, kind):
        raise AddedElsewhereError(why)


def way_out(upstream: Upstream | None, record: Any) -> str:
    """Say what a person does about a field that hirdir decides.

    Args:
        upstream: The source, if there is one.
        record: The record whose field it is.

    Returns:
        str: A part of the refusal, with the record's page where there is one.

    Raises:
        None
    """
    if upstream is None:
        return "and vakr doesn't follow hirdir any more: run `vakr inventory adopt` first"
    page = upstream.page(record)
    return "so change it there" + (f", at {page}" if page else "")
