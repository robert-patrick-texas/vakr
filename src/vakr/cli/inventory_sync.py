"""``vakr inventory sync``: what ``vakr-inventory.timer`` runs every hour (META-022, E.43).

It pulls hirdir's bundle, applies it where ``inventory.source.apply`` is ``auto``, and
then reports what vakr sees (META-023), also when the pull or the apply failed. It never
applies ``inventory.toml``, which a person may be writing. The node remembers why a plan
was left to a person (E.43 #14) or a step failed, and ``vakr check health`` warns.

Exit status: 0 done, or nothing to do; 1 the pull, the apply or the report failed, or
the plan waits for a person; 4 the metadata database is unavailable.

Dependencies:
    vakr.cli.inventory_pull, inventory_report: The pull, and the report.
    vakr.inventory.source.apply_kept, brake, pull: The writer, its brake, and the record.
    vakr.replication.role_record: When this node became the primary.

Safety:
    Runs as the ``vakr`` user. ``--unattended`` does nothing on a peer, on an old primary
    that came back, or without a source, so the timer may stay on there.

Example:
    $ sudo vakr inventory sync
"""

import argparse
import os
import sys
from datetime import datetime
from pathlib import Path

from vakr.adapters.sqlite.metadata import sqlite_uow_factory
from vakr.cli.common import SubParsers
from vakr.cli.inventory_pull import NO_SOURCE, configured_source, pull_now, pulled_text
from vakr.cli.inventory_report import report_now, say
from vakr.cli.inventory_source import kept_source, time_text
from vakr.cli.inventory_support import (
    EXIT_INVALID,
    EXIT_OK,
    EXPECTED,
    guarded,
    local_actor,
    reason_of,
    require_store,
    tell,
)
from vakr.cli.node_guard import peer_refusal
from vakr.config.loader import EffectiveConfig, load_effective_config
from vakr.inventory.source.apply_kept import apply_kept
from vakr.inventory.source.brake import HeldError, brake
from vakr.inventory.source.kept import read_record
from vakr.inventory.source.pull import PullError, explained, failed, hold
from vakr.inventory.source.render import source_lines
from vakr.inventory.source.settings import SourceSettings, source_settings
from vakr.paths import InstallPaths
from vakr.ports.clock import SystemClock
from vakr.replication.role_record import ROLE_FILE, promotion

TIMER = "timer:vakr-inventory"
"""Who applied, for audit, when no person ran the command (SEC-018)."""
BY_HAND = "read `vakr inventory plan`, then run `vakr inventory apply`"


def register_sync(actions: SubParsers) -> None:
    """Add ``sync`` to ``vakr inventory``.

    Args:
        actions: The subcommands of ``inventory``.

    Returns:
        None

    Raises:
        None
    """
    text = "pull hirdir's bundle, apply it if the settings say so, and report what vakr sees"
    parser = actions.add_parser("sync", help=text)
    parser.add_argument("--unattended", action="store_true",
                        help="timer mode: do nothing on a peer or an old primary, or without "
                             "a source")  # fmt: skip
    parser.set_defaults(func=run_sync)


@guarded
def run_sync(args: argparse.Namespace) -> int:
    """Pull, then apply if the timer may, then report.

    Args:
        args: Parsed arguments.

    Returns:
        int: Exit status.

    Raises:
        ValueError, DomainError, StorageUnavailableError: Translated by ``guarded``.
    """
    state_dir, status = InstallPaths.from_environment().state_dir, EXIT_INVALID
    try:
        status = _sync(args, state_dir)
        return status
    finally:
        if args.unattended and status != EXIT_OK:
            explained(state_dir, os.environ.get("INVOCATION_ID"))  # from systemd


def _sync(args: argparse.Namespace, state_dir: Path) -> int:
    """Do the work of ``run_sync``.

    Args:
        args: Parsed arguments.
        state_dir: The state directory.

    Returns:
        int: Exit status.

    Raises:
        Exception: If a setting is wrong, or on an error in vakr.
    """
    if (found := _settings(args, state_dir)) is None:
        return EXIT_OK
    try:
        status = _pull_and_apply(args, state_dir, *found)
    except EXPECTED as exc:
        status = tell(exc)  # before the report, which may take long
    except Exception:
        _report(args, state_dir)  # what vakr sees doesn't depend on the bundle
        raise
    return max(status, _report(args, state_dir))


def _pull_and_apply(args: argparse.Namespace, state_dir: Path, config: EffectiveConfig,
                    settings: SourceSettings) -> int:  # fmt: skip
    """Pull, then apply if the timer may.

    Args:
        args: Parsed arguments.
        state_dir: The state directory.
        config: The effective configuration.
        settings: The source's settings.

    Returns:
        int: Exit status.

    Raises:
        Exception: If one failed; the node remembers why.
    """
    try:
        print(pulled_text(pull_now(config, settings, TIMER if args.unattended else None), config))
    except PullError as exc:
        raise ValueError(f"the pull failed: {exc}; the inventory stays as it is") from None
    except Exception as exc:
        failed(state_dir, SystemClock(), reason_of(exc))
        raise
    # A pull can take minutes. This node may be a peer by now, or a person may have set `review`.
    if (found := _settings(args, state_dir)) is None:
        return EXIT_OK
    config, settings = found
    if not settings.auto:
        hold(state_dir, None)
        print("a person applies the changes: vakr inventory plan")
        return EXIT_OK
    return _apply(config, settings, TIMER if args.unattended else local_actor())


def _report(args: argparse.Namespace, state_dir: Path) -> int:
    """Report to hirdir what vakr sees, if that is set up.

    Args:
        args: Parsed arguments.
        state_dir: The state directory.

    Returns:
        int: Exit status. An expected failure is printed and remembered, and not raised, so
        that it doesn't hide what came before.

    Raises:
        Exception: On an error in vakr itself; the node remembers that too.
    """
    try:
        if (found := _settings(args, state_dir)) is None or not found[1].report_token:
            return EXIT_OK
        done = report_now(*found)
    except EXPECTED as exc:
        print("vakr: the report failed:", file=sys.stderr)
        return tell(exc)
    return say(done)


def _settings(args: argparse.Namespace, state_dir: Path
              ) -> tuple[EffectiveConfig, SourceSettings] | None:  # fmt: skip
    """Read the configuration as it is now, and tell whether there is something to do.

    Args:
        args: Parsed arguments.
        state_dir: The state directory.

    Returns:
        tuple[EffectiveConfig, SourceSettings] | None: ``None`` where the timer does nothing.

    Raises:
        ValueError: On a peer or without a source, for a person.
        Exception: When the configuration can't be read or is wrong; the node remembers why.
    """
    try:
        config = load_effective_config(InstallPaths.from_environment().config_dir)
        refusal, alone = peer_refusal(timer=args.unattended), source_settings(config) is None
        if not (refusal or alone):
            return config, configured_source(config)
    except Exception as exc:
        failed(state_dir, SystemClock(), reason_of(exc))
        raise
    if args.unattended:
        print(f"nothing to do: {refusal or 'no inventory source'}")
        return None
    raise ValueError(refusal or NO_SOURCE)


def _apply(config: EffectiveConfig, settings: SourceSettings, actor: str) -> int:
    """Apply the bundle that was just pulled, or leave it to a person.

    Args:
        config: The effective configuration.
        settings: The source's settings.
        actor: Who applies, for audit.

    Returns:
        int: Exit status.

    Raises:
        Exception: If the apply failed; nothing is written, and the node remembers why.
    """
    state_dir = InstallPaths.from_environment().state_dir
    why = first_by_hand(state_dir)
    if why is None:
        try:
            lines = _write(config, settings, actor)
        except HeldError as exc:
            why = str(exc)
        except Exception as exc:
            hold(state_dir, f"the apply failed: {reason_of(exc)}")
            raise
        else:
            print("\n".join(lines))
            return EXIT_OK
    hold(state_dir, why)
    print(f"vakr: nothing applied: {why}; {BY_HAND}", file=sys.stderr)
    return EXIT_INVALID


def first_by_hand(state_dir: Path) -> str | None:
    """Say why a person has to apply a plan on this node before the timer does (E.43 #14).

    Args:
        state_dir: The state directory.

    Returns:
        str | None: The reason; ``None`` once somebody did, also since the last promotion.

    Raises:
        None
    """
    last = read_record(state_dir).applied_at
    if last is None:
        return "nobody has applied a plan on this node yet"
    promoted = (promotion(state_dir / ROLE_FILE) or {}).get("at")
    try:
        new = promoted and datetime.fromisoformat(promoted) > datetime.fromisoformat(last)
    except ValueError, TypeError:
        new = True  # a moment that can't be read starts nothing
    return "nobody has applied a plan since this node became the primary" if new else None


def _write(config: EffectiveConfig, settings: SourceSettings, actor: str) -> list[str]:
    """Write the plan of the kept bundle.

    Args:
        config: The effective configuration.
        settings: The source's settings.
        actor: Who applies, for audit.

    Returns:
        list[str]: The counts and the changes. What waits is for ``vakr inventory plan`` to list.

    Raises:
        HeldError: If the plan would stop too many devices; nothing is written.
        ValueError: If the kept bundle or a setting can't be used.
        DomainError, StorageUnavailableError: From storage.
    """
    state_dir = InstallPaths.from_environment().state_dir
    try:
        bundle, terms = kept_source(config)
    except PullError as exc:
        raise ValueError(str(exc)) from None
    if bundle is None:
        raise ValueError("the bundle that was just pulled is gone")
    store = require_store()
    try:
        plan = apply_kept(state_dir, sqlite_uow_factory(store), bundle, terms, actor,
                          SystemClock(), lambda p: brake(p, settings.stop_percent))  # fmt: skip
    finally:
        store.close()
    return source_lines(plan, time_text(bundle.generated_at, config), brief=True)
