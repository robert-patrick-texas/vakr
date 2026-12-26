"""``vakr inventory match`` and ``adopt``: join hirdir, and leave it (META-019, META-020, E.43).

When a running vakr takes its inventory from hirdir, the two hold the same
devices without knowing it. ``match`` shows which record may be which, and joins
the ones that a person confirms; ``match --undo`` takes one back. ``adopt`` gives
the records back to vakr, once ``[inventory.source]`` is taken out of the
configuration.

Exit status: 0 success; 1 refused, with the reason; 2 usage error; 4 the
metadata database is unavailable.

Dependencies:
    vakr.inventory.source.join, pick, leave: What the commands do.

Safety:
    Both run on the primary alone, as the ``vakr`` user. Neither stops a device.

Example:
    $ sudo vakr inventory match && sudo vakr inventory match --all
"""

import argparse
import sys
from collections.abc import Callable
from dataclasses import replace
from pathlib import Path
from uuid import UUID

from vakr.adapters.sqlite.metadata import sqlite_uow_factory
from vakr.cli.common import SubParsers
from vakr.cli.inventory_source import kept_source
from vakr.cli.inventory_support import (
    EXIT_INVALID,
    EXIT_OK,
    EXIT_USAGE,
    emit,
    guarded,
    local_actor,
    require_store,
)
from vakr.cli.node_guard import refused_on_peer
from vakr.config.loader import load_effective_config
from vakr.domain.interfaces import Interface
from vakr.domain.plurals import counted
from vakr.inventory.model import FILE_OWNER
from vakr.inventory.source.join import Joined, confirm
from vakr.inventory.source.kept import keep_fresh
from vakr.inventory.source.leave import adopt, undo
from vakr.inventory.source.pick import MatchError, Pick, key_of, may_be_new
from vakr.inventory.source.planner import make_source_plan
from vakr.inventory.source.pull import PullError, left
from vakr.inventory.source.records import Bundle
from vakr.inventory.source.render import match_dict, match_lines, plain
from vakr.inventory.source.settings import source_settings
from vakr.inventory.source.stored import load_stored
from vakr.inventory.source.terms import Terms
from vakr.paths import InstallPaths
from vakr.ports.clock import SystemClock
from vakr.ports.metadata import MetadataUnitOfWorkFactory

NEXT = "see what hirdir would change: vakr inventory plan"


def register_match(actions: SubParsers) -> None:
    """Add ``match`` and ``adopt`` to ``vakr inventory``.

    Args:
        actions: The subcommands of ``inventory``.

    Returns:
        None

    Raises:
        None
    """
    match = actions.add_parser("match", help="confirm which of vakr's records are hirdir's",
                               description="List the open matches, or confirm them.")  # fmt: skip
    match.add_argument("hid", nargs="?", metavar="HID", help="confirm the match of this key")
    match.add_argument("name", nargs="?", metavar="NAME",
                       help="vakr's record for it, when the two were not proposed")  # fmt: skip
    match.add_argument("--all", action="store_true",
                       help="confirm each one where vakr has no other value")  # fmt: skip
    match.add_argument("--new", metavar="HID", help="vakr has no record for this key: add one")
    match.add_argument("--undo", metavar="HID", help="take the match of this key back")
    match.add_argument("--json", action="store_true", help="print JSON instead of text")
    match.set_defaults(func=run_match)
    leave = actions.add_parser("adopt", help="give hirdir's records to vakr, after leaving hirdir")
    leave.add_argument("--json", action="store_true", help="print JSON instead of text")
    leave.set_defaults(func=run_adopt)


@guarded
@refused_on_peer
def run_match(args: argparse.Namespace) -> int:
    """List the open matches, or confirm one or every sure one.

    Args:
        args: Parsed arguments.

    Returns:
        int: Exit status.

    Raises:
        MatchError, ValueError, DomainError: Translated by ``guarded``.
    """
    if sum((args.hid is not None, args.all, args.new is not None, args.undo is not None)) > 1:
        print("vakr: give one of HID, --all, --new and --undo", file=sys.stderr)
        return EXIT_USAGE
    config = load_effective_config(InstallPaths.from_environment().config_dir)
    try:
        bundle, terms = kept_source(config)
    except PullError as exc:
        raise ValueError(str(exc)) from None
    if bundle is None:
        raise ValueError("no bundle yet; run `vakr inventory pull`")
    store = require_store()
    try:
        factory = sqlite_uow_factory(store)
        if args.new is not None:
            return _call_new(args, factory, bundle, terms)
        if args.undo is not None:
            return _undo(args, factory, bundle, terms)
        if args.hid is None and not args.all:
            with factory() as uow:
                plan = make_source_plan(bundle, load_stored(uow), terms, SystemClock().now_utc())
            emit(args, match_lines(plan), match_dict(plan))
            return EXIT_OK
        pick = None if args.all else Pick(args.hid, args.name)
        done = confirm(factory, bundle, terms, local_actor(), SystemClock(), pick)
    finally:
        store.close()
    _say_joined(args, done)
    return EXIT_OK


def _say_joined(args: argparse.Namespace, done: tuple[Joined, ...]) -> None:
    """Print what was joined, and what comes next.

    Args:
        args: Parsed arguments.
        done: The matches.

    Returns:
        None

    Raises:
        None
    """
    if not done:
        none = "no match is sure enough for --all; `vakr inventory match` lists those that are open"
        emit(args, [none], {"matched": []})
        return
    lines = [plain(f"matched {j.match.kind} {j.match.label}: {j.match.name} in hirdir")
             for j in done]  # fmt: skip
    filed = [plain(f"{j.match.kind} {j.match.label}") for j in done
             if j.owner == FILE_OWNER and j.match.kind != "circuit"]  # fmt: skip
    if filed:
        lines.append("take these entries out of inventory.toml, and the "
                     f"[[interface_annotations]] of a device too: {', '.join(filed)}")  # fmt: skip
    data = [{"kind": j.match.kind, "name": j.match.name, "hid": j.match.hid,
             "id": str(j.match.record.id), "in_file": j.owner == FILE_OWNER}
            for j in done]  # fmt: skip
    emit(args, [*lines, NEXT], {"matched": data})


def _call_new(args: argparse.Namespace, factory: MetadataUnitOfWorkFactory, bundle: Bundle,
              terms: Terms) -> int:  # fmt: skip
    """Remember that a record of hirdir's is none of vakr's, so that the next apply adds it.

    Args:
        args: Parsed arguments.
        factory: Opens units of work.
        bundle: What hirdir says.
        terms: What the configuration says.

    Returns:
        int: Exit status.

    Raises:
        MatchError: If the key is not one that vakr could add.
        ValueError: If too many wait for an apply, or the answer can't be kept.
    """
    state_dir, now = InstallPaths.from_environment().state_dir, SystemClock().now_utc()
    with factory() as uow:
        stored = load_stored(uow)
    plan = make_source_plan(bundle, stored, terms, now)
    hid = may_be_new(plan, stored, bundle, args.new)
    # Those that an apply has added since are forgotten here.
    _answer(state_dir, lambda kept: frozenset((kept & plan.new.keys()) | {hid}))
    after = make_source_plan(bundle, stored, replace(terms, fresh=terms.fresh | {hid}), now)
    waits = next((w.reason for w in after.waiting if w.hid == hid), None)
    said = f"{plan.new[hid]} {hid} is new: `vakr inventory apply` adds it"
    lines = [said] if waits is None else [f"{said}, but it waits: {plain(waits)}"]
    if known := next((p for p in plan.proposals if p.hid == hid and p.agrees == "ID"), None):
        lines.append(f"hirdir knows it by the ID of vakr's {known.label}: correct that there, or "
                     "hirdir refuses what vakr reports of it")  # fmt: skip
    emit(args, lines if waits else [*lines, NEXT], {"new": hid, "waits": waits})
    return EXIT_OK


def _answer(state_dir: Path, change: Callable[[frozenset[str]], frozenset[str]]) -> None:
    """Keep which records a person called new.

    Args:
        state_dir: The state directory.
        change: Takes the keys that are kept, and returns those to keep.

    Returns:
        None

    Raises:
        ValueError: If there are too many, or the file can't be written.
    """
    try:
        keep_fresh(state_dir, change)
    except OSError as exc:
        raise ValueError(f"this node can't keep the answer: {exc.strerror or exc}") from None


def _undo(args: argparse.Namespace, factory: MetadataUnitOfWorkFactory, bundle: Bundle,
          terms: Terms) -> int:  # fmt: skip
    """Take one match back.

    A circuit whose values agree with hirdir's passes back by itself (E.43 #28). An apply
    makes them agree, so the person is told what keeps the circuit.

    Args:
        args: Parsed arguments.
        factory: Opens units of work.
        bundle: What hirdir says.
        terms: What the configuration says.

    Returns:
        int: Exit status.

    Raises:
        MatchError: If that is no key, or no record of vakr's has it.
        ValueError: If the answer to ``--new`` can't be taken back; the match is, by then.
    """
    hid = key_of(args.undo)
    if (label := undo(factory, UUID(hid), local_actor(), SystemClock())) is None:
        raise MatchError(f"no record of vakr's has the key {hid}")
    _answer(InstallPaths.from_environment().state_dir, lambda kept: kept - {hid})
    with factory() as uow:
        plan = make_source_plan(bundle, load_stored(uow), terms, SystemClock().now_utc())
    back = any(isinstance(c.record, Interface) and str(c.record.annotation.circuit_hid) == hid
               for c in plan.changes)  # fmt: skip
    lines = [plain(f"{label} is vakr's own again, as it is now, without a key in hirdir")]
    if back:
        lines.append("its values are hirdir's, so the next apply takes it back; to keep it, change "
                     "a value in vakr, or correct the circuit in hirdir, before that")  # fmt: skip
    emit(args, [*lines, "see what is open now: vakr inventory match"],
         {"undone": hid, "label": label, "taken_back": back})  # fmt: skip
    return EXIT_OK


@guarded
@refused_on_peer
def run_adopt(args: argparse.Namespace) -> int:
    """Give every record of hirdir's to vakr, once hirdir is not the source any more.

    Args:
        args: Parsed arguments.

    Returns:
        int: Exit status.

    Raises:
        ValueError, DomainError: Translated by ``guarded``.
    """
    config = load_effective_config(InstallPaths.from_environment().config_dir)
    if source_settings(config) is not None:
        print("vakr: hirdir is still the source; take [inventory.source] out of config.toml first",
              file=sys.stderr)  # fmt: skip
        return EXIT_INVALID
    store = require_store()
    try:
        done = adopt(sqlite_uow_factory(store), local_actor(), SystemClock())
    finally:
        store.close()
    left(InstallPaths.from_environment().state_dir)
    said = ", ".join(counted(n, kind) for kind, n in done.items())
    emit(args, [f"vakr manages {said} again; each device keeps its state" if said
                else "nothing in vakr belongs to hirdir"], {"adopted": dict(done)})  # fmt: skip
    return EXIT_OK
