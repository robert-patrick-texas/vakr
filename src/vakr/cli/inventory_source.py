"""hirdir's part of ``vakr inventory plan`` and ``apply`` (META-018, E.43 #13).

``vakr inventory pull`` keeps hirdir's bundle on the node. ``plan`` shows what
that bundle would change, and ``apply`` writes it. ``inventory.toml`` comes
first in both, in a transaction of its own, so a problem in one doesn't hold
the other back.

Dependencies:
    vakr.inventory.source: The kept bundle, the plan and the writer.

Safety:
    Runs as the ``vakr`` user. What the file's half did is always printed, also when
    hirdir's half fails.

Example:
    $ sudo vakr inventory plan && sudo vakr inventory apply
"""

import argparse
import sys
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from vakr.adapters.sqlite.metadata import sqlite_uow_factory
from vakr.cli.inventory_apply import newer_note, write_by_hand
from vakr.cli.inventory_pull import configured_source
from vakr.cli.inventory_support import (
    EXIT_INVALID,
    EXIT_OK,
    EXIT_STORAGE,
    StorageUnavailableError,
    emit,
    open_store,
    require_store,
)
from vakr.cli.node_guard import peer_refusal
from vakr.config.loader import EffectiveConfig, load_effective_config
from vakr.domain.errors import DomainError, StorageError
from vakr.inventory.errors import InventoryError
from vakr.inventory.model import FILE_OWNER
from vakr.inventory.reads import all_devices, all_regions, all_sites
from vakr.inventory.source.kept import read_record
from vakr.inventory.source.plan_model import SourcePlan
from vakr.inventory.source.planner import make_source_plan
from vakr.inventory.source.pull import PullError, last_bundle, planned
from vakr.inventory.source.records import Bundle
from vakr.inventory.source.render import source_dict, source_lines
from vakr.inventory.source.settings import source_settings, source_terms
from vakr.inventory.source.stored import Stored, load_stored
from vakr.inventory.source.terms import Terms
from vakr.paths import InstallPaths
from vakr.ports.clock import SystemClock
from vakr.query.settings import zone_from_config
from vakr.query.text import display_zone, local_time


@dataclass(frozen=True, slots=True)
class Part:
    """What one half of ``plan`` or ``apply`` has to say.

    Attributes:
        lines: Text output.
        data: JSON output.
        status: Exit status.
        error: What goes to standard error, if anything.
    """

    lines: list[str] = field(default_factory=list)
    data: dict[str, Any] = field(default_factory=dict)
    status: int = EXIT_OK
    error: str | None = None


def with_source(
    args: argparse.Namespace, file_part: Callable[[argparse.Namespace], Part], *, write: bool
) -> int:
    """Run the file's half of ``plan`` or ``apply``, then hirdir's, and print both (E.43 #13).

    ``--file`` and ``--config-dir`` ask for one file, so hirdir's half is left out then.

    Args:
        args: Parsed arguments.
        file_part: Plans or applies ``inventory.toml``.
        write: Apply, and not only plan.

    Returns:
        int: The worse exit status of the two.

    Raises:
        InventoryError, DomainError, ValueError: From the file's half, once hirdir's is done.
    """
    config = load_effective_config(args.config_dir or InstallPaths.from_environment().config_dir)
    joined = not (args.file or args.config_dir) and source_settings(config) is not None
    problem: Exception | None = None
    try:
        first = file_part(args)
    except (InventoryError, DomainError, ValueError) as exc:
        if not joined:
            raise
        first, problem = Part(), exc
    parts = [first]
    if joined:
        if first.data.get("found") is False and not _file_owns_something():
            parts = [Part()]  # with hirdir there may be no inventory.toml at all
        parts.append(_joined_part(config, write=write, yes=getattr(args, "yes", False)))
        if not write and first.data.get("changes") and "summary" in parts[-1].data:
            parts[-1].lines.append("note: apply takes the changes of inventory.toml first, so "
                                   "hirdir's part may come out otherwise")  # fmt: skip
    for part in parts:
        if part.error:
            print(part.error, file=sys.stderr)
    lines = [line for part in parts for line in part.lines]
    if lines or args.json:
        emit(args, lines, parts[0].data | ({"hirdir": parts[-1].data} if joined else {}))
    if problem is not None:
        raise problem
    return max(part.status for part in parts)


def _joined_part(config: EffectiveConfig, *, write: bool, yes: bool) -> Part:
    """Run hirdir's half, so that its failure never hides what the file's half did.

    Args:
        config: The effective configuration.
        write: Apply, and not only plan.
        yes: ``--yes``: many devices may stop without a question.

    Returns:
        Part: The half, or the reason why there is none.

    Raises:
        None
    """
    if (refusal := peer_refusal()) is not None:  # `apply` refuses as a whole before this
        return Part([], {"error": refusal}, EXIT_INVALID, f"vakr: hirdir: {refusal}")
    try:
        return source_part(config, write=write, yes=yes)
    except (DomainError, ValueError, PullError, StorageUnavailableError) as exc:
        lost = isinstance(exc, (StorageError, StorageUnavailableError))
        status = EXIT_STORAGE if lost else EXIT_INVALID
        return Part([], {"error": str(exc)}, status, f"vakr: hirdir: {exc}")


def _file_owns_something() -> bool:
    """Tell whether vakr holds a record that ``inventory.toml`` manages.

    Args:
        None

    Returns:
        bool: ``True`` when a missing file would be a mistake.

    Raises:
        StorageUnavailableError: If this account can't search the database's folder.
        StorageError: If storage can't be read.
    """
    store = open_store(required=False)
    if store is None:
        return False
    try:
        with sqlite_uow_factory(store)() as uow:
            records = (*all_devices(uow), *all_sites(uow), *all_regions(uow))
            return any(record.managed_by == FILE_OWNER for record in records)
    finally:
        store.close()


def kept_source(config: EffectiveConfig) -> tuple[Bundle | None, Terms]:
    """Return the bundle that the node keeps, and the terms of a plan.

    Args:
        config: The effective configuration.

    Returns:
        tuple[Bundle | None, Terms]: The bundle, ``None`` before the first good pull; and the
        terms, with what a person called new.

    Raises:
        PullError: If the kept bundle can't be used.
        ValueError: When a setting is wrong.
    """
    state_dir, settings = InstallPaths.from_environment().state_dir, configured_source(config)
    bundle = last_bundle(settings, state_dir, SystemClock())
    return bundle, source_terms(config, settings, read_record(state_dir).fresh)


def time_text(moment: datetime, config: EffectiveConfig) -> str:
    """Write a time in the master time zone (TIME-002).

    Args:
        moment: The time.
        config: The effective configuration.

    Returns:
        str: Such as ``2026-12-13 07:00:00 EST``.

    Raises:
        None
    """
    return local_time(moment, display_zone(zone_from_config(config)))


def source_part(config: EffectiveConfig, *, write: bool, yes: bool = False) -> Part:
    """Plan the kept bundle, or apply it.

    Args:
        config: The effective configuration.
        write: Apply the plan.
        yes: Apply it without a question, also when it stops many devices (E.43 #14).

    Returns:
        Part: The plan as text and as JSON.

    Raises:
        PullError: If the kept bundle can't be used.
        ValueError: When a setting is wrong, or a person didn't agree to a large stop.
        DomainError: If storage fails or refuses a write.
        StorageUnavailableError: If this account can't search the database's folder, or
            the database can't be opened.
    """
    paths, clock = InstallPaths.from_environment(), SystemClock()
    bundle, terms = kept_source(config)
    if bundle is None:
        why = "no bundle yet; run `vakr inventory pull`"
        return Part([f"hirdir: {why}"], {"error": why}, EXIT_INVALID if write else EXIT_OK)
    percent = configured_source(config).stop_percent
    note = newer_note(read_record(paths.state_dir), bundle, lambda at: time_text(at, config))
    store = require_store() if write else open_store(required=False)
    try:
        if store is None:
            plan = make_source_plan(bundle, Stored(), terms, clock.now_utc())
        elif write:
            plan = write_by_hand(paths.state_dir, sqlite_uow_factory(store), bundle, terms, percent,
                                 yes=yes, note=note)  # fmt: skip
        else:
            with sqlite_uow_factory(store)() as uow:
                plan = make_source_plan(bundle, load_stored(uow), terms, clock.now_utc())
    finally:
        if store is not None:
            store.close()
    if not write:
        planned(paths.state_dir, bundle)
    return _said(plan, time_text(bundle.generated_at, config), note if write else None, write=write)


def _said(plan: SourcePlan, when: str, note: str | None, *, write: bool) -> Part:
    """Render a plan, and say whether it was applied.

    Args:
        plan: The plan.
        when: When hirdir wrote the bundle, as vakr shows a time.
        note: What a person should know of the bundle that was applied, if anything.
        write: Whether it was applied.

    Returns:
        Part: Text and JSON.

    Raises:
        None
    """
    lines, data = source_lines(plan, when), source_dict(plan)
    if write:
        lines += [f"note: {note}"] if note else []
        lines.append(f"{plan.source}: {'applied' if plan.changes else 'nothing to apply'}")
        data["applied"] = bool(plan.changes)
    return Part(lines, data)
