"""``vakr site list|show|add|set|rename|retire|restore``: sites from the shell (META-006, E.50).

The CLI's side of the web UI's site pages, through the same service
(``vakr.inventory.edits.sites``) with the same checks as the API, and an audit event
naming the operator (``cli:<login>``), as ``vakr device`` does:

- ``list`` prints every site, ``--retired`` with the retired ones;
- ``show SITE`` prints a site's record with the number of devices at it;
- ``add NAME`` creates an API-managed site; ``set SITE`` changes one (an option given
  as ``""`` clears its field); ``rename SITE NAME`` gives it a new name;
- ``retire SITE`` removes it, the soft delete (META-009), refused while any device,
  retired ones included, names it; ``restore SITE`` brings it back.

``SITE`` is a name, a code, a path (``Region > Site``) or a UUID, read as a device's
``site`` is. A site that ``inventory.toml`` or hirdir manages is refused, naming its
source (META-008, META-020). On a peer every change is refused, naming the primary
(MPOS-003). Like ``vakr device``, it writes the database as the service user, so it needs
root on a node: the admins of the node.

Exit status: 0 success; 1 refused or invalid (the message says why); 2 usage error;
4 the metadata database is unavailable.

Dependencies:
    vakr.inventory.edits.sites: The editor.
    vakr.cli.inventory_support, device_edit_support: Storage, options, exit codes.

Safety:
    A name is printed through ``repr`` when it holds a character that can't be printed.

Example:
    $ sudo vakr site add dal1 --code DAL1 --time-zone America/Chicago
    dal1 (0199...): API-managed, version 1
"""

import argparse
import sys
from pathlib import Path

from vakr.adapters.sqlite.metadata import sqlite_uow_factory
from vakr.cli.common import SubParsers
from vakr.cli.device_edit_support import edit_upstream, fields_from
from vakr.cli.inventory_support import (
    EXIT_OK,
    EXIT_USAGE,
    guarded,
    local_actor,
    require_store,
)
from vakr.cli.node_guard import refused_on_peer
from vakr.cli.site_render import print_site, print_sites
from vakr.domain.errors import NotFoundError
from vakr.domain.ids import SiteId
from vakr.domain.references import Place, site_references
from vakr.domain.region_tree import RegionTree
from vakr.inventory.edits.site_writes import SiteRecord
from vakr.inventory.edits.sites import SiteEditor
from vakr.inventory.places import load_region_names, site_path
from vakr.inventory.reads import all_regions, all_sites
from vakr.ports.clock import SystemClock
from vakr.ports.metadata import MetadataUnitOfWork

FIELDS = ("name", "code", "region", "time_zone", "description")
"""Options that set one ``[[sites]]`` field each."""


def _options(parser: argparse.ArgumentParser, *, fields: bool) -> None:
    """Add the field options, if asked, then ``--json`` and ``--config-dir``.

    Args:
        parser: A subcommand.
        fields: Whether it takes ``--code``, ``--region``, ``--time-zone`` and ``--description``.

    Returns:
        None

    Raises:
        None
    """
    if fields:
        parser.add_argument("--code", help="short code, unique without regard to case")
        parser.add_argument("--region", help="a region's name, code, path or UUID")
        parser.add_argument("--time-zone", help="IANA time zone, such as America/Chicago")
        parser.add_argument("--description", help="free text")
    parser.add_argument("--json", action="store_true", help="print JSON instead of text")
    parser.add_argument("--config-dir", default=None, type=Path, help="configuration directory")


def register(subparsers: SubParsers) -> None:
    """Add ``site`` with its subcommands.

    Args:
        subparsers: The top-level sub-parser collection.

    Returns:
        None

    Raises:
        None
    """
    parser = subparsers.add_parser("site", help="list, add, change, retire, or restore sites")
    parser.set_defaults(func=lambda _args: _usage(parser))
    actions = parser.add_subparsers(title="subcommands", metavar="SUBCOMMAND")
    listed = actions.add_parser("list", help="print every site")
    listed.add_argument("--retired", action="store_true", help="list retired sites too")
    _options(listed, fields=False)
    listed.set_defaults(func=run_list)
    steps = (("show", "print a site's record", False), ("set", "change a site", True),
             ("rename", "give a site a new name", False), ("retire", "retire a site", False),
             ("restore", "restore a retired site", False))  # fmt: skip
    add = actions.add_parser("add", help="add an API-managed site")
    add.add_argument("name", metavar="NAME", help="name, unique in its region")
    _options(add, fields=True)
    add.set_defaults(func=run_add, action="add")
    for action, words, fields in steps:
        step = actions.add_parser(action, help=words)
        step.add_argument("site", metavar="SITE", help="name, code, path, or UUID")
        if action in ("set", "rename"):
            step.add_argument(
                *(["--name"] if fields else ["name"]), metavar="NAME", help="new name"
            )
        _options(step, fields=fields)
        step.set_defaults(func=run_show if action == "show" else run_change, action=action)


def _usage(parser: argparse.ArgumentParser) -> int:
    """Print help when no subcommand is given.

    Args:
        parser: The parser.

    Returns:
        int: 2, the usage-error status.

    Raises:
        None
    """
    parser.print_help(sys.stderr)
    return EXIT_USAGE


def _edit(args: argparse.Namespace) -> int:
    """Open the store, find the site, run one edit, and print the result.

    Args:
        args: Parsed options with ``action``.

    Returns:
        int: Exit status.

    Raises:
        InventoryError, DomainError, StorageUnavailableError: Translated by ``guarded``.
    """
    upstream = None if args.action == "show" else edit_upstream(args)
    store = require_store()
    try:
        editor = SiteEditor(sqlite_uow_factory(store), SystemClock(), upstream)
        if args.action == "add":
            record = editor.create(fields_from(args, FIELDS), actor=local_actor())
        else:
            with sqlite_uow_factory(store)() as uow:
                site_id = find_site(uow, args.site)
            record = _change(editor, args, site_id)
    finally:
        store.close()
    print_site(args, record)
    return EXIT_OK


def find_site(uow: MetadataUnitOfWork, text: str) -> SiteId:
    """Find a site by its name, code, path or UUID, as a device's ``site`` names one.

    Unlike a device's reference, it finds a retired site too, so ``restore`` can name it.

    Args:
        uow: An open unit of work.
        text: The reference.

    Returns:
        SiteId: The site.

    Raises:
        ValidationError: If it names no site, or more than one; the message says which.
    """
    tree = RegionTree(all_regions(uow))
    places = (Place(s.id, s.name, s.code, site_path(tree, s), False) for s in all_sites(uow))
    return site_references(places).read(text)


def _change(editor: SiteEditor, args: argparse.Namespace, site_id: SiteId) -> SiteRecord:
    """Run ``show``, ``set``, ``rename``, ``retire`` or ``restore`` on a found site.

    Args:
        editor: The editor.
        args: Parsed options with ``action``.
        site_id: The site.

    Returns:
        SiteRecord: The record after the edit.

    Raises:
        DomainError: From the editor.
    """
    actor, changes = local_actor(), {"retire": {"retired": True}, "restore": {"retired": False}}
    if args.action in ("set", "rename"):
        return editor.update(site_id, fields_from(args, FIELDS), version=None, actor=actor)
    if args.action in changes:
        return editor.update(site_id, changes[args.action], version=None, actor=actor)
    found = editor.get(site_id)
    if found is None:  # nothing in vakr deletes a site (E.20), so this needs outside interference
        raise NotFoundError("site", site_id)
    return found


@guarded
def run_list(args: argparse.Namespace) -> int:
    """Print every site in name order, the retired ones with ``--retired``.

    Args:
        args: ``retired`` and ``json``.

    Returns:
        int: Exit status.

    Raises:
        None
    """
    store = require_store()
    try:
        with sqlite_uow_factory(store)() as uow:  # at most E.26's 10,000 sites, one read
            regions, sites = load_region_names(uow), all_sites(uow)
    finally:
        store.close()
    print_sites(args, sites, regions)
    return EXIT_OK


@guarded
def run_show(args: argparse.Namespace) -> int:
    """Print a site's record.

    Args:
        args: ``site``.

    Returns:
        int: Exit status.

    Raises:
        None
    """
    return _edit(args)


@guarded
@refused_on_peer
def run_add(args: argparse.Namespace) -> int:
    """Add a site.

    Args:
        args: ``name`` and the field options.

    Returns:
        int: Exit status.

    Raises:
        None
    """
    return _edit(args)


@guarded
@refused_on_peer
def run_change(args: argparse.Namespace) -> int:
    """Change, rename, retire, or restore a site.

    Args:
        args: ``site``, ``action``, and the field options.

    Returns:
        int: Exit status.

    Raises:
        None
    """
    return _edit(args)
