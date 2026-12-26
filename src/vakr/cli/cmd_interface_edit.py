"""``vakr interface annotate``, ``tag`` and ``tier``: classify interfaces in vakr (META-013).

``annotate DEVICE IFNAME`` sets an interface's annotation: interest
(``--high-priority`` is the same as ``--interest high``, META-011),
sticky, WAN circuit, the circuit's carrier, IDs, type and rates (in Mb/s,
E.41), capacity override, comment, and vakr tags. An option given as ``""`` clears its
field. ``tag DEVICE IFNAME... --add T --remove T`` adds and removes vakr
tags on several interfaces of one device at once, all or nothing.
``tier DEVICE IFNAME... --tier TIER`` sets one tier on several interfaces of
one device, ``ignored`` included, and ``--unignore`` clears Ignore, all or
nothing (E.45 #24).

Both write through the same service as the web UI
(``vakr.inventory.edits.annotations``), audited as ``cli:<login>``. vakr
tags are kept apart from description-derived tags (META-013). Interfaces
``inventory.toml`` governs (claimed, E.19) are refused, naming the file;
on a peer every change is refused, naming the primary (MPOS-003).

Exit status: 0 success; 1 refused or invalid; 4 the metadata database is
unavailable.

Dependencies:
    vakr.inventory.edits: The editor and lookups.
    vakr.cli.inventory_support, device_edit_support: Storage, options, output.

Safety:
    Changes only owned annotation fields; history and telemetry are untouched.

Example:
    $ sudo vakr interface tag edge1.example.net Gi0/0/0 Gi0/0/1 --add uplink
    tagged 2 interfaces, 0 already so
"""

import argparse
from typing import Any

from vakr.adapters.sqlite.metadata import sqlite_uow_factory
from vakr.cli.device_edit_support import edit_upstream, fields_from, print_record
from vakr.cli.inventory_support import EXIT_OK, guarded, local_actor, require_store
from vakr.cli.node_guard import refused_on_peer
from vakr.domain.circuits import RATE_FIELDS, mbps_from_text
from vakr.domain.enums import CircuitType, InterestClass
from vakr.domain.errors import NotFoundError
from vakr.domain.interfaces import Interface
from vakr.domain.plurals import counted
from vakr.inventory.edits.annotation_tiers import set_tiers
from vakr.inventory.edits.annotations import AnnotationEditor
from vakr.inventory.edits.records import find_device, find_interface
from vakr.ports.clock import SystemClock
from vakr.ports.metadata import MetadataUnitOfWorkFactory

SCALARS = ("interest", "high_priority", "sticky", "wan_circuit", "not_wan_circuit", "carrier",
           "carrier_circuit_id",
           "enterprise_circuit_id", "circuit_type", *RATE_FIELDS, "capacity_override_bps",
           "comment")  # fmt: skip
"""Options that set one ``[[interface_annotations]]`` field each."""


def register_edits(actions: Any) -> None:
    """Add ``annotate`` and ``tag`` to ``vakr interface``.

    Args:
        actions: The ``interface`` sub-parser collection.

    Returns:
        None

    Raises:
        None
    """
    note = actions.add_parser("annotate", help="set an interface's annotation (META-007)")
    note.add_argument("device", metavar="DEVICE", help="device name or UUID")
    note.add_argument("ifname", metavar="IFNAME", help="interface name, as the device reports it")
    note.add_argument("--interest", choices=[*(c.value for c in InterestClass), ""], metavar="TIER",
                      help=f"{', '.join(InterestClass)}; an empty text removes it")  # fmt: skip
    flags = (("high-priority", "the same as --interest high; with --no-, High becomes primary"),
             ("sticky", "keep monitoring"),
             ("wan-circuit", "a WAN circuit"),
             ("not-wan-circuit", "not a WAN circuit, whatever a keyword says (E.48)"))  # fmt: skip
    for flag, what in flags:
        note.add_argument(f"--{flag}", action=argparse.BooleanOptionalAction, help=what)
    for flag in ("carrier", "carrier-circuit-id", "enterprise-circuit-id", "comment"):
        note.add_argument(f"--{flag}")
    note.add_argument("--circuit-type", choices=[*(t.value for t in CircuitType), ""],
                      metavar="TYPE", help=", ".join(CircuitType))  # fmt: skip
    rates = (("port", "the circuit's port speed; one rate alone needs it"),
             ("down", "download rate, for inbound traffic; blank takes the port speed"),
             ("up", "upload rate, for outbound traffic; blank takes the port speed"))  # fmt: skip
    for flag, what in rates:
        note.add_argument(f"--{flag}-mbps", metavar="MBPS", help=f"{what}, in Mb/s")
    note.add_argument("--capacity-override-bps", help="capacity to use instead of ifSpeed")
    note.add_argument("--tags", help="comma-separated vakr tags; replaces them")
    note.add_argument("--json", action="store_true", help="print JSON instead of text")
    note.set_defaults(func=run_annotate)
    tag = actions.add_parser("tag", help="add or remove vakr tags on interfaces (META-013)")
    tag.add_argument("device", metavar="DEVICE", help="device name or UUID")
    tag.add_argument("ifnames", metavar="IFNAME", nargs="+", help="interface names")
    tag.add_argument("--add", action="append", default=[], metavar="TAG", help="tag to add")
    tag.add_argument("--remove", action="append", default=[], metavar="TAG", help="tag to remove")
    tag.set_defaults(func=run_tag)
    _register_tier(actions)


def _register_tier(actions: Any) -> None:
    """Add ``tier`` to ``vakr interface`` (E.45 #24).

    Args:
        actions: The ``interface`` sub-parser collection.

    Returns:
        None

    Raises:
        None
    """
    tier = actions.add_parser("tier", help="set the tier of interfaces, or clear Ignore (E.45)")
    tier.add_argument("device", metavar="DEVICE", help="device name or UUID")
    tier.add_argument("ifnames", metavar="IFNAME", nargs="+", help="interface names")
    which = tier.add_mutually_exclusive_group(required=True)
    which.add_argument("--tier", choices=[c.value for c in InterestClass], metavar="TIER",
                       help=", ".join(InterestClass))  # fmt: skip
    which.add_argument("--unignore", action="store_true",
                       help="clear Ignore: tier by keyword, then by rule, else Other")  # fmt: skip
    tier.set_defaults(func=run_tier)


def _changes(args: argparse.Namespace) -> dict[str, Any]:
    """Collect the annotation fields an ``annotate`` sets.

    Args:
        args: Parsed options.

    Returns:
        dict[str, Any]: The fields; rates given as digits become numbers.

    Raises:
        None
    """
    found = fields_from(args, SCALARS)
    override = found.get("capacity_override_bps")
    if isinstance(override, str) and override.isdigit():
        found["capacity_override_bps"] = int(override)
    for key in RATE_FIELDS:
        text = found.get(key)
        if isinstance(text, str) and (mbps := mbps_from_text(text)) is not None:
            found[key] = mbps  # the parser refuses what is left as text
    return found


def interfaces_of(
    factory: MetadataUnitOfWorkFactory, device_key: str, names: list[str]
) -> list[Interface]:
    """Find interfaces of one device by name.

    Args:
        factory: Opens units of work.
        device_key: Device name or UUID.
        names: Interface names.

    Returns:
        list[Interface]: The interfaces, in order.

    Raises:
        NotFoundError: If the device or an interface does not exist.
        ValidationError: If a name is shared by two interfaces (an open review).
    """
    with factory() as uow:
        device = find_device(uow, device_key)
        if device is None:
            raise NotFoundError("device", device_key)
        return [find_interface(uow, device, n) for n in names]


@guarded
@refused_on_peer
def run_annotate(args: argparse.Namespace) -> int:
    """Set one interface's annotation.

    Args:
        args: ``device``, ``ifname``, and the field options.

    Returns:
        int: Exit status.

    Raises:
        DomainError, InventoryError, StorageUnavailableError: Translated by ``guarded``.
    """
    store = require_store()
    try:
        factory = sqlite_uow_factory(store)
        [iface] = interfaces_of(factory, args.device, [args.ifname])
        record = AnnotationEditor(factory, SystemClock(), edit_upstream(args)).annotate(
            iface.id, _changes(args), version=None, actor=local_actor()
        )
    finally:
        store.close()
    print_record(args, record)
    return EXIT_OK


@guarded
@refused_on_peer
def run_tag(args: argparse.Namespace) -> int:
    """Add and remove vakr tags on interfaces of one device.

    Args:
        args: ``device``, ``ifnames``, ``add``, and ``remove``.

    Returns:
        int: Exit status.

    Raises:
        DomainError, InventoryError, StorageUnavailableError: Translated by ``guarded``.
    """
    store = require_store()
    try:
        factory = sqlite_uow_factory(store)
        found = interfaces_of(factory, args.device, args.ifnames)
        done = AnnotationEditor(factory, SystemClock()).tag(
            [i.id for i in found], add=args.add, remove=args.remove, actor=local_actor()
        )
    finally:
        store.close()
    print(f"tagged {counted(len(done.changed), 'interface')}, {len(done.unchanged)} already so")
    return EXIT_OK


@guarded
@refused_on_peer
def run_tier(args: argparse.Namespace) -> int:
    """Set one tier on interfaces of one device, or clear Ignore (E.45 #24).

    Args:
        args: ``device``, ``ifnames``, and ``tier`` or ``unignore``.

    Returns:
        int: Exit status.

    Raises:
        DomainError, InventoryError, StorageUnavailableError: Translated by ``guarded``.
    """
    store = require_store()
    try:
        factory = sqlite_uow_factory(store)
        found = interfaces_of(factory, args.device, args.ifnames)
        tier = None if args.unignore else InterestClass(args.tier)
        done = set_tiers(factory, SystemClock(), found[0].device_id, [i.id for i in found], tier,
                         actor=local_actor())  # fmt: skip
    finally:
        store.close()
    print(f"set {counted(len(done.changed), 'interface')}, {len(done.unchanged)} already so")
    return EXIT_OK
