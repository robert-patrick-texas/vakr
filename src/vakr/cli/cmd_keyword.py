"""``vakr keyword``: description keywords that admins keep in vakr's database (META-012, E.48).

The command line's side of the Keywords page, through the same service
(``vakr.keywords``). ``list`` shows every keyword in force, packaged, from the
configuration files and from the database, with how many interfaces each
matches now. ``add``, ``set`` and ``remove`` change the database's keywords,
and each change counts at once, from the descriptions vakr has stored, with
no SNMP request. ``try`` tells what a keyword would match in a description,
and stores nothing. Every change is audited with the invoking OS user.

Exit status: 0 success; 1 refused or invalid (the message says why); 2 usage
error; 4 the metadata database is unavailable.

Dependencies:
    vakr.keywords: The service; vakr.cli.inventory_support: storage, output, actor.

Safety:
    A keyword is untrusted text: output shows it with ``repr`` quoting, cut to
    64 characters, so no control character reaches the terminal.

Example:
    $ sudo vakr keyword add shutdown --match contains --tier ignored
    added contains 'shutdown'; interfaces changed: 3
"""

import argparse
import sys
from pathlib import Path

from vakr.cli.common import SubParsers
from vakr.cli.inventory_support import (
    EXIT_INVALID,
    EXIT_OK,
    emit,
    guarded,
    local_actor,
    require_store,
)
from vakr.cli.keyword_support import (
    find_keyword,
    keyword_draft,
    keyword_json,
    keyword_options,
    keyword_service,
    shown,
)
from vakr.cli.node_guard import refused_on_peer
from vakr.keywords.drafts import try_text
from vakr.policy.regex_safety import MAX_INPUT_LENGTH


def register(subparsers: SubParsers) -> None:
    """Add ``keyword`` and its subcommands, each with ``--json`` and ``--config-dir``.

    Args:
        subparsers: The top-level sub-parser collection.

    Returns:
        None

    Raises:
        None
    """
    parser = subparsers.add_parser("keyword", help="description keywords (admins)")
    parser.set_defaults(func=lambda _args: parser.print_help() or 2)
    actions = parser.add_subparsers(title="subcommands", metavar="SUBCOMMAND")
    found = {name: actions.add_parser(name, help=what) for name, what in (
        ("list", "every keyword in force, with its count"),
        ("add", "add a keyword; it counts at once"),
        ("set", "change a keyword of the database"),
        ("remove", "remove a keyword of the database"),
        ("try", "what a keyword matches in a description"))}  # fmt: skip
    for name, run in (("list", run_list), ("add", run_add), ("set", run_set),
                      ("remove", run_remove), ("try", run_try)):  # fmt: skip
        found[name].add_argument("--json", action="store_true", help="print JSON")
        found[name].add_argument("--config-dir", type=Path, help="configuration directory")
        found[name].set_defaults(func=run)
    for name in ("add", "try"):
        found[name].add_argument("text", help="the word, the text, or the pattern (no re:)")
    found["try"].add_argument("description", help="a description to try")
    for name in ("set", "remove"):
        found[name].add_argument("key", metavar="ID|TEXT", help="the keyword's ID or text")
    found["set"].add_argument("--text", default=None, help="new text")
    for name in ("add", "set", "try"):
        keyword_options(found[name], change=name == "set")


@guarded
def run_list(args: argparse.Namespace) -> int:
    """Print every keyword in force with its count.

    Args:
        args: ``--json`` and ``--config-dir``.

    Returns:
        int: Exit status.

    Raises:
        DomainError, StorageUnavailableError: Translated by ``guarded``.
    """
    store = require_store()
    try:
        rows = keyword_service(args, store).rows()
    finally:
        store.close()
    lines = [f"{r.keyword.source.value:8} {r.keyword.match.value:8} {shown(r.keyword.text)} "
             f"{r.keyword.interest.value if r.keyword.interest else '-'} "
             f"{r.keyword.tag or '-'}{' WAN' if r.keyword.wan_circuit else ''}: "
             f"matches {r.matches}" for r in rows]  # fmt: skip
    emit(args, lines, [keyword_json(r) for r in rows])
    return EXIT_OK


@guarded
@refused_on_peer
def run_add(args: argparse.Namespace) -> int:
    """Add a keyword and apply it at once.

    Args:
        args: The text and the options.

    Returns:
        int: Exit status.

    Raises:
        DomainError, StorageUnavailableError: Translated by ``guarded``.
    """
    store = require_store()
    try:
        made, changed = keyword_service(args, store).create(
            keyword_draft(args), actor=local_actor()
        )
    finally:
        store.close()
    emit(args, [f"added {made.match.value} {shown(made.text)}; interfaces changed: {changed}"],
         {"id": str(made.id), "changed": changed})  # fmt: skip
    return EXIT_OK


@guarded
@refused_on_peer
def run_set(args: argparse.Namespace) -> int:
    """Change a keyword of the database and apply it at once.

    Args:
        args: The key and the options that change.

    Returns:
        int: Exit status.

    Raises:
        DomainError, StorageUnavailableError: Translated by ``guarded``.
    """
    store = require_store()
    try:
        service = keyword_service(args, store)
        if (stored := find_keyword(service, args.key)) is None:
            return EXIT_INVALID
        draft = keyword_draft(args, stored)
        new, changed = service.update(stored.id, draft, version=stored.version,
                                      actor=local_actor())  # fmt: skip
    finally:
        store.close()
    emit(args, [f"changed {shown(new.text)}; interfaces changed: {changed}"],
         {"id": str(new.id), "version": new.version, "changed": changed})  # fmt: skip
    return EXIT_OK


@guarded
@refused_on_peer
def run_remove(args: argparse.Namespace) -> int:
    """Remove a keyword of the database and apply the rest at once.

    Args:
        args: The key.

    Returns:
        int: Exit status.

    Raises:
        DomainError, StorageUnavailableError: Translated by ``guarded``.
    """
    store = require_store()
    try:
        service = keyword_service(args, store)
        if (stored := find_keyword(service, args.key)) is None:
            return EXIT_INVALID
        gone, changed = service.delete(stored.id, actor=local_actor())
    finally:
        store.close()
    emit(args, [f"removed {shown(gone.text)}; interfaces changed: {changed}"],
         {"id": str(gone.id), "changed": changed})  # fmt: skip
    return EXIT_OK


@guarded
def run_try(args: argparse.Namespace) -> int:
    """Print what a keyword would match in a description; nothing is stored.

    Args:
        args: The text, the description and the options.

    Returns:
        int: Exit status: 0 whether it matches or not.

    Raises:
        DomainError: Translated by ``guarded`` (a bad keyword).
    """
    draft = keyword_draft(args)
    if len(args.description) > MAX_INPUT_LENGTH:
        print(f"vakr: a description to try is {MAX_INPUT_LENGTH} characters at most",
              file=sys.stderr)  # fmt: skip
        return EXIT_INVALID
    found = try_text(draft, args.description)  # reads no database and no configuration
    text = f"matches {shown(found)}" if found is not None else "no match"
    emit(args, [text], {"matched": found is not None, "found": found})
    return EXIT_OK
