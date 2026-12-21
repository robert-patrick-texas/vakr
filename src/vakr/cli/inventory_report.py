"""``vakr inventory report``: tell hirdir what vakr sees of its devices (META-023, E.43 #30 to #32).

``vakr inventory sync``, which the timer runs every hour, sends the same report. Run
by hand it proves that the token and the address work; ``--dry-run`` shows what
vakr would say, and sends nothing. The node remembers how the last report went, for
``vakr check health``.

Dependencies:
    vakr.inventory.source.report, exchange, send: The rows, and how hirdir takes them.
    vakr.cli.status_stores: What vakr sees, from both databases.

Safety:
    Runs as the ``vakr`` user, as the timer does. The token is never printed.

Example:
    $ sudo vakr inventory report --dry-run
"""

import argparse
import logging
import sys
from dataclasses import replace

from vakr.adapters.sqlite.metadata import sqlite_uow_factory
from vakr.app.collector.identity import identity_path, load_identity
from vakr.cli.cmd_tls import build_egress_settings
from vakr.cli.common import SubParsers
from vakr.cli.inventory_pull import configured_source
from vakr.cli.inventory_source import time_text
from vakr.cli.inventory_support import (
    EXIT_INVALID,
    EXIT_OK,
    StorageUnavailableError,
    emit,
    guarded,
    reason_of,
    require_store,
)
from vakr.cli.node_guard import primaries, refused_on_peer
from vakr.cli.status_stores import NoDataYetError, open_status
from vakr.config.loader import EffectiveConfig, load_effective_config
from vakr.credentials.errors import CredentialError
from vakr.credentials.provider import FileCredentialProvider
from vakr.domain.errors import StorageError
from vakr.domain.ids import CollectorId
from vakr.domain.model_catalog import ModelIndex
from vakr.domain.observed_identity import HARDWARE_SETS
from vakr.inventory.source.exchange import Exchange, ReportError
from vakr.inventory.source.kept import keep_record, stamp
from vakr.inventory.source.pull import PullError, last_bundle
from vakr.inventory.source.report import ReportFile, report_files
from vakr.inventory.source.report_hardware import model_notes
from vakr.inventory.source.report_text import (
    difference_lines,
    report_dict,
    report_lines,
    row_lines,
)
from vakr.inventory.source.seen import stored_sets
from vakr.inventory.source.send import Delivered, send_report
from vakr.inventory.source.settings import SourceSettings
from vakr.lifecycle.egress.errors import EgressError
from vakr.paths import InstallPaths
from vakr.ports.clock import SystemClock
from vakr.ports.migrations import MigrationError

_LOG = logging.getLogger(__name__)


def register_report(actions: SubParsers) -> None:
    """Add ``report`` to ``vakr inventory``.

    Args:
        actions: The subcommands of ``inventory``.

    Returns:
        None

    Raises:
        None
    """
    parser = actions.add_parser("report", help="tell hirdir what vakr sees of its devices")
    parser.add_argument("--dry-run", action="store_true", help="show the report; send nothing")
    parser.add_argument("--json", action="store_true", help="print JSON instead of text")
    parser.set_defaults(func=run_report)


@guarded
@refused_on_peer
def run_report(args: argparse.Namespace) -> int:
    """Send the report, or show it.

    Args:
        args: Parsed arguments.

    Returns:
        int: Exit status: 0 when hirdir took every file, also where it refused a row.

    Raises:
        ValueError: Without a source or a token for the report, or when a setting is wrong.
        StorageUnavailableError, StorageError: If a database can't be read.
    """
    config = load_effective_config(InstallPaths.from_environment().config_dir)
    settings = configured_source(config)
    if args.dry_run:
        try:
            files, unread, notes = _files(config, settings, differences=True)
        except ReportError as exc:
            raise ValueError(str(exc)) from None
        data = {"sent": False, "unread": unread, "files": [file.envelope for file in files],
                "differences": notes}  # fmt: skip
        lines = row_lines(files, unread, lambda at: time_text(at, config))
        emit(args, lines + difference_lines(notes), data)
        return EXIT_OK
    if not settings.report_token:
        raise ValueError("no report to hirdir is set up; name its token in "
                         "inventory.source.report_token")  # fmt: skip
    done = report_now(config, settings)
    if args.json:
        emit(args, [], report_dict(done))
    return say(done, quiet=args.json)


def report_now(config: EffectiveConfig, settings: SourceSettings) -> Delivered:
    """Send the report with the token and the HTTPS settings of this node, and remember it.

    Args:
        config: The effective configuration.
        settings: The source's settings, with a token for the report.

    Returns:
        Delivered: What hirdir took, and why it did not take the rest.

    Raises:
        Exception: If a database can't be read, or on an error in vakr; the node remembers why.
    """
    try:
        done = _send(config, settings)
    except ReportError as exc:
        done = Delivered(error=str(exc))
    except Exception as exc:
        _keep(report_error=reason_of(exc))
        raise
    good = {} if done.error else {"reported_at": stamp(SystemClock().now_utc()),
                                  "reported": done.rows}  # fmt: skip
    _keep(report_error=done.error, refused=done.refused, refused_first=done.first, **good)
    return done


def say(done: Delivered, *, quiet: bool = False) -> int:
    """Print how a report went.

    Args:
        done: The report.
        quiet: Print the failure alone.

    Returns:
        int: Exit status.

    Raises:
        None
    """
    if not quiet and (done.taken or done.error is None):
        print("\n".join(report_lines(done)))
    if done.error is None:
        return EXIT_OK
    print(f"vakr: the report failed: {done.error}", file=sys.stderr)
    return EXIT_INVALID


def _send(config: EffectiveConfig, settings: SourceSettings) -> Delivered:
    """Write the files and send them.

    Args:
        config: The effective configuration.
        settings: The source's settings.

    Returns:
        Delivered: How it went.

    Raises:
        ReportError: If nothing can be sent.
        StorageUnavailableError, StorageError: If a database can't be read.
    """
    paths = InstallPaths.from_environment()
    files, unread, _ = _files(config, settings)
    if not files:
        return Delivered()
    try:
        token = FileCredentialProvider(paths.secrets_dir).secret(settings.report_token)
        egress = build_egress_settings(paths, config)
    except (CredentialError, EgressError) as exc:
        raise ReportError(str(exc)) from None
    done = send_report(Exchange(settings.address, token, egress), files, settings.audience)
    return replace(done, unread=unread)


def _files(config: EffectiveConfig, settings: SourceSettings, differences: bool = False
           ) -> tuple[tuple[ReportFile, ...], str | None, list[dict[str, str]]]:  # fmt: skip
    """Write the files of the report from the kept bundle and what vakr sees now.

    Args:
        config: The effective configuration.
        settings: The source's settings.
        differences: Also read the catalog, for where hirdir's model or vendor is not the
            one that vakr recognizes. Only the dry run shows them (E.49 #6).

    Returns:
        tuple: The files that have a row; why vakr can't read what it saw, if so; and the
        differences, empty unless asked for.

    Raises:
        ReportError: Without a bundle that can be used.
        TooManyDevicesError: If vakr can't speak for all of its devices.
        StorageUnavailableError, StorageError: If a database can't be read.
    """
    paths = InstallPaths.from_environment()
    try:
        bundle = last_bundle(settings, paths.state_dir, SystemClock())
    except PullError as exc:
        raise ReportError(str(exc)) from None
    if bundle is None:
        raise ReportError("no bundle yet, so vakr can't tell which devices hirdir asks about; "
                          "run `vakr inventory pull`")  # fmt: skip
    try:
        stores = open_status(paths, "vakr inventory report", config)
    except (NoDataYetError, MigrationError, StorageError) as exc:
        raise StorageUnavailableError(str(exc)) from None
    try:
        seen = stores.queries.sights(_counted(config, paths))
    finally:
        stores.close()
    store = require_store()
    try:
        with sqlite_uow_factory(store)() as uow:
            joined = [sight.device for sight in seen.devices if sight.device.hid is not None]
            sets = stored_sets(uow, [d.id for d in joined], HARDWARE_SETS)
            index = ModelIndex(uow.model_catalog.load()) if differences else None
    finally:
        store.close()
    notes = [] if index is None else model_notes(joined, sets, index)
    return report_files(bundle, settings.audience, seen.devices, sets), seen.problem, notes


def _counted(config: EffectiveConfig, paths: InstallPaths) -> tuple[CollectorId, ...] | None:
    """Choose the collectors that know the devices as they are in this node's inventory.

    A second primary doesn't take this node's inventory, so it may still poll what a device
    was before: the old address of new hardware (E.43 #31).

    Args:
        config: The effective configuration.
        paths: Where the state is.

    Returns:
        tuple[CollectorId, ...] | None: This node's own beside a second primary, or none where
        it has none yet; ``None`` for all of them.

    Raises:
        StorageUnavailableError: If the file that names this node's collector can't be read.
    """
    if primaries(config, paths.state_dir) is None:
        return None
    try:
        own = load_identity(identity_path(paths.state_dir))
    except (OSError, ValueError) as exc:
        raise StorageUnavailableError(f"this node's collector is unknown: {exc}") from None
    return (own,) if own is not None else ()


def _keep(**changes: str | int | tuple[str, ...] | None) -> None:
    """Put how the report went in the record.

    Args:
        **changes: The fields and their new values.

    Returns:
        None. A record that can't be written is logged: the report is sent already.

    Raises:
        None
    """
    try:
        keep_record(InstallPaths.from_environment().state_dir, **changes)
    except OSError as exc:
        _LOG.warning(
            "the record of the report can't be written: %s",
            exc,
            extra={"event_id": "inventory.report_unsaved"},
        )
