"""Which records of vakr's may be the same as one of hirdir's, before a key says so (META-019).

Compared once, for records that don't carry each other's key yet (E.43 #8): a
region by its path, else its name; a site by its code, else its name; a device
by vakr's ID in hirdir's registration, else by its names, its address and the
``sysName`` that it reported: the first label with hirdir's host name, and the
whole name with the FQDN (ADR-038 decision 5). Capitals don't count. vakr's
retired records are compared too.

The stronger key decides: a record of vakr's that one of hirdir's has by its
path, its code or its ID is not compared by its name with the others (E.43 #9).

A fit is no match. A person confirms each one, and until then the record waits.

Dependencies:
    vakr.inventory.source.records: hirdir's side.

Safety:
    Pure. Each side is read once, so the time grows with the number of records alone.

Example:
    >>> sites_that_fit([SourceSite("s1", None, "Example Alpha", "exa")], [])
    {}
"""

from collections import defaultdict
from collections.abc import Iterable, Iterator, Mapping, Sequence
from uuid import UUID

from vakr.domain.inventory import Device, Site
from vakr.domain.region_tree import RegionTree
from vakr.domain.regions import Region
from vakr.inventory.source.records import SourceDevice, SourceSite
from vakr.inventory.source.seen import first_label

type Found = dict[str, dict[UUID, str]]
"""By the key in hirdir of each new record: what agrees, by the record of vakr's that fits."""

type _Keys = Iterator[tuple[str, object]]
"""The words for what may agree, such as ``name``, each with the value that is compared."""


def regions_that_fit(
    paths: Mapping[str, Sequence[str]], tree: RegionTree, free: Iterable[Region]
) -> Found:
    """Find the regions of vakr's that may be one of hirdir's: by path, else by name.

    Args:
        paths: The names on each new region's path, the top one first and its own last, by
            the region's key in hirdir.
        tree: vakr's regions, for their paths.
        free: Those that have no match yet.

    Returns:
        Found: What agrees; nothing for a region that none of vakr's fits.

    Raises:
        None
    """
    folded = {hid: tuple(n.casefold() for n in path) for hid, path in paths.items()}
    own = {r.id: tuple(n.casefold() for n in tree.names(r.id)) for r in free}
    strong = _agree({hid: [("path", path)] for hid, path in folded.items()},
                    {key: [("path", path)] for key, path in own.items()})  # fmt: skip
    return _then(strong, {hid: [("name", path[-1])] for hid, path in folded.items()},
                 {key: [("name", path[-1])] for key, path in own.items()})  # fmt: skip


def sites_that_fit(new: Iterable[SourceSite], free: Sequence[Site]) -> Found:
    """Find the sites of vakr's that may be one of hirdir's: by code, else by name.

    Args:
        new: The sites of hirdir's that vakr has no record of.
        free: vakr's sites that have no match yet.

    Returns:
        Found: What agrees.

    Raises:
        None
    """
    said = list(new)
    strong = _agree({one.id: [("code", one.code.casefold())] for one in said},
                    {s.id: [("code", s.code.casefold())] for s in free if s.code})  # fmt: skip
    return _then(strong, {one.id: [("name", one.name.casefold())] for one in said},
                 {s.id: [("name", s.name.casefold())] for s in free})  # fmt: skip


def devices_that_fit(
    new: Iterable[tuple[SourceDevice, str | None]],
    free: Sequence[Device],
    sys_names: Mapping[UUID, str] | None = None,
) -> Found:
    """Find the devices of vakr's that may be one of hirdir's.

    Args:
        new: The devices of hirdir's that vakr has no record of, each with vakr's ID in
            hirdir's registration, if hirdir has one.
        free: vakr's devices that have no match yet.
        sys_names: The ``sysName`` of vakr's devices, in small letters; none when absent.

    Returns:
        Found: What agrees: the ID, else the names, the address, ``sysName``, or several.

    Raises:
        None
    """
    said, reported = list(new), sys_names or {}
    strong = _agree({one.id: [("ID", known_as.lower())] for one, known_as in said if known_as},
                    {d.id: [("ID", str(d.id))] for d in free})  # fmt: skip
    return _then(strong, {one.id: list(_device_keys(one)) for one, _ in said},
                 {d.id: [("name", d.name.casefold()), ("address", d.poll_address.casefold()),
                         *_sys_name_keys(reported.get(d.id))] for d in free})  # fmt: skip


def _sys_name_keys(name: str | None) -> _Keys:
    """List what a device's ``sysName`` is compared by (ADR-038 decision 5).

    Args:
        name: The ``sysName`` in small letters, or ``None``.

    Yields:
        tuple[str, object]: Its first label, for hirdir's host name, and the whole name, for
        the FQDN.

    Raises:
        None
    """
    if name:
        yield "sysName", ("host", first_label(name))
        yield "sysName", ("fqdn", name)


def _device_keys(one: SourceDevice) -> _Keys:
    """List the names and the places of a device in hirdir, and what a ``sysName`` meets.

    Args:
        one: The device.

    Yields:
        tuple[str, object]: Each one once. vakr may poll a device by its host name too.

    Raises:
        None
    """
    for name in {n.casefold() for n in (one.name, one.hostname, one.fqdn) if n}:
        yield "name", name
    for place in {a.casefold() for a in (one.address, one.fqdn, one.hostname) if a}:
        yield "address", place
    if one.hostname:
        yield "sysName", ("host", one.hostname.casefold())
    if one.fqdn:
        yield "sysName", ("fqdn", one.fqdn.casefold().rstrip("."))


def _agree(said: Mapping[str, Iterable[tuple[str, object]]],
           own: Mapping[UUID, Iterable[tuple[str, object]]]) -> Found:  # fmt: skip
    """Compare two sides by their keys.

    Args:
        said: hirdir's records: what each one may agree in.
        own: vakr's records: the same.

    Returns:
        Found: What agrees, vakr's records in the order in which they came.

    Raises:
        None
    """
    holders: defaultdict[tuple[str, object], list[UUID]] = defaultdict(list)
    for key, its in own.items():
        for pair in its:
            holders[pair].append(key)
    rank, found = {key: n for n, key in enumerate(own)}, dict[str, dict[UUID, str]]()
    for hid, its in said.items():
        words: defaultdict[UUID, set[str]] = defaultdict(set)
        for pair in its:
            for key in holders.get(pair, ()):
                words[key].add(pair[0])
        if words:
            found[hid] = {key: " and ".join(sorted(words[key], reverse=True))
                          for key in sorted(words, key=rank.__getitem__)}  # fmt: skip
    return found


def _then(strong: Found, said: Mapping[str, Iterable[tuple[str, object]]],
          own: Mapping[UUID, Iterable[tuple[str, object]]]) -> Found:  # fmt: skip
    """Compare what the stronger key left, by the weaker one.

    Args:
        strong: What agreed in the stronger key.
        said: hirdir's records.
        own: vakr's records.

    Returns:
        Found: Both.

    Raises:
        None
    """
    taken = {key for fits in strong.values() for key in fits}
    weak = _agree({hid: its for hid, its in said.items() if hid not in strong},
                  {key: its for key, its in own.items() if key not in taken})  # fmt: skip
    return strong | weak
