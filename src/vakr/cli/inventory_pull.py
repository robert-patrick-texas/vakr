"""``vakr inventory pull``: get hirdir's bundle, check it and keep it (META-017, E.43).

Dependencies:
    vakr.inventory.source.pull: The steps of a pull.
    vakr.cli.cmd_tls: The shared HTTPS settings.

Safety:
    Runs as the ``vakr`` user, as the timer does, so a pull by hand proves that the
    timer can read the bundle. The token is never printed.

Example:
    $ sudo vakr inventory pull && sudo vakr inventory plan
"""

import argparse
import logging
import sys

from vakr.adapters.sqlite.metadata import sqlite_uow_factory
from vakr.cli.cmd_tls import build_egress_settings
from vakr.cli.common import SubParsers
from vakr.cli.inventory_support import (
    EXIT_INVALID,
    EXIT_OK,
    emit,
    guarded,
    local_actor,
    require_store,
)
from vakr.cli.node_guard import refused_on_peer
from vakr.config.loader import EffectiveConfig, load_effective_config
from vakr.credentials.errors import CredentialError
from vakr.credentials.provider import FileCredentialProvider
from vakr.inventory.source.catalog import keep_catalog, over_lines
from vakr.inventory.source.kept import stamp
from vakr.inventory.source.pull import PullError, failed, pull
from vakr.inventory.source.records import Bundle
from vakr.inventory.source.settings import SourceSettings, source_problems, source_settings
from vakr.lifecycle.egress.errors import EgressError
from vakr.paths import InstallPaths
from vakr.ports.clock import SystemClock
from vakr.query.settings import zone_from_config
from vakr.query.text import display_zone, local_time

NO_SOURCE = 'no inventory source; set inventory.source.kind = "hirdir" first'
_LOG = logging.getLogger(__name__)


def register_source(actions: SubParsers) -> None:
    """Add ``pull`` to ``vakr inventory``.

    Args:
        actions: The subcommands of ``inventory``.

    Returns:
        None

    Raises:
        None
    """
    parser = actions.add_parser("pull", help="get and check hirdir's bundle ([inventory.source])")
    parser.add_argument("--json", action="store_true", help="print JSON instead of text")
    parser.set_defaults(func=run_pull)


def configured_source(config: EffectiveConfig) -> SourceSettings:
    """Return the source's settings, if there is a source and they agree.

    Args:
        config: The effective configuration.

    Returns:
        SourceSettings: The settings.

    Raises:
        ValueError: Without a source, or naming each setting that is wrong.
    """
    if problems := source_problems(config):
        raise ValueError("; ".join(problems))
    if (settings := source_settings(config)) is None:
        raise ValueError(NO_SOURCE)
    return settings


@guarded
@refused_on_peer
def run_pull(args: argparse.Namespace) -> int:
    """Get the bundle, check it and keep it. The inventory does not change.

    Args:
        args: Parsed arguments.

    Returns:
        int: Exit status.

    Raises:
        ValueError: Without a source, or when a setting is wrong.
    """
    config = load_effective_config(InstallPaths.from_environment().config_dir)
    try:
        bundle = pull_now(config, configured_source(config))
    except PullError as exc:
        print(f"vakr: the pull failed: {exc}\nthe last good bundle and the inventory stay as "
              "they are", file=sys.stderr)  # fmt: skip
        if args.json:
            emit(args, [], {"pulled": False, "error": str(exc)})
        return EXIT_INVALID
    data = {"pulled": True, "generated_at": stamp(bundle.generated_at), **_counts(bundle),
            "catalog_over": {name: count for name, count, _ in bundle.catalog_over}}  # fmt: skip
    emit(args, [pulled_text(bundle, config), "see what it would change: vakr inventory plan"], data)
    return EXIT_OK


def pull_now(config: EffectiveConfig, settings: SourceSettings, actor: str | None = None) -> Bundle:
    """Get the bundle with the token and the HTTPS settings of this node, and keep it.

    A bundle with a model catalog replaces vakr's copy in ``metadata.db`` (E.47 #2). A
    catalog over a limit leaves the copy as it was, with a warning (E.49 #5).

    Args:
        config: The effective configuration.
        settings: The source's settings.
        actor: Who pulls, for audit; the person at the terminal by default.

    Returns:
        Bundle: The bundle that the node keeps now.

    Raises:
        PullError: If the pull failed; the node remembers why.
        StorageUnavailableError: If the catalog can't be kept; the bundle is kept.
    """
    paths, token, egress = InstallPaths.from_environment(), None, None
    try:
        if settings.over_https:
            token = FileCredentialProvider(paths.secrets_dir).secret(settings.token)
            egress = build_egress_settings(paths, config)
    except (CredentialError, EgressError) as exc:
        raise failed(paths.state_dir, SystemClock(), str(exc)) from None
    bundle = pull(settings, token, egress, paths.state_dir, SystemClock())
    if bundle.catalog_over:  # counts only: no text from the bundle (E.49 #5)
        _LOG.warning("catalog over a limit (%s); kept the last copy",
                     ", ".join(f"{name} {count:,}" for name, count, _ in bundle.catalog_over),
                     extra={"event_id": "inventory.source.catalog_skipped"})  # fmt: skip
    if bundle.catalog is not None:
        store = require_store()
        try:
            keep_catalog(sqlite_uow_factory(store), bundle.catalog, actor or local_actor(),
                         SystemClock())  # fmt: skip
        finally:
            store.close()
    return bundle


def pulled_text(bundle: Bundle, config: EffectiveConfig) -> str:
    """Say what a pull brought.

    Args:
        bundle: The bundle.
        config: The effective configuration, for the master time zone (TIME-002).

    Returns:
        str: One line, then a warning for a catalog over a limit (E.49 #5).

    Raises:
        None
    """
    said = ", ".join(f"{n} {kind if n != 1 else kind[:-1]}" for kind, n in _counts(bundle).items())
    when = local_time(bundle.generated_at, display_zone(zone_from_config(config)))
    return "\n".join([f"{bundle.producer} {bundle.version}, bundle of {when}: {said}",
                      *over_lines(bundle.catalog_over)])  # fmt: skip


def _counts(bundle: Bundle) -> dict[str, int]:
    """Count the records of a bundle.

    Args:
        bundle: The bundle.

    Returns:
        dict[str, int]: By kind.

    Raises:
        None
    """
    return {kind: len(getattr(bundle, kind))
            for kind in ("regions", "sites", "devices", "circuits")}  # fmt: skip
