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
import sys

from vakr.cli.cmd_tls import build_egress_settings
from vakr.cli.common import SubParsers
from vakr.cli.inventory_support import EXIT_INVALID, EXIT_OK, emit, guarded
from vakr.cli.node_guard import refused_on_peer
from vakr.config.loader import EffectiveConfig, load_effective_config
from vakr.credentials.errors import CredentialError
from vakr.credentials.provider import FileCredentialProvider
from vakr.inventory.source.kept import stamp
from vakr.inventory.source.pull import PullError, failed, pull
from vakr.inventory.source.settings import SourceSettings, source_problems, source_settings
from vakr.lifecycle.egress.errors import EgressError
from vakr.paths import InstallPaths
from vakr.ports.clock import SystemClock
from vakr.query.settings import zone_from_config
from vakr.query.text import display_zone, local_time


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
        raise ValueError('no inventory source; set inventory.source.kind = "hirdir" first')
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
    paths = InstallPaths.from_environment()
    config = load_effective_config(paths.config_dir)
    settings = configured_source(config)
    token = egress = None
    try:
        if settings.over_https:
            token = FileCredentialProvider(paths.secrets_dir).secret(settings.token)
            egress = build_egress_settings(paths, config)
        bundle = pull(settings, token, egress, paths.state_dir, SystemClock())
    except (PullError, CredentialError, EgressError) as exc:
        why = str(exc)
        if not isinstance(exc, PullError):
            failed(paths.state_dir, SystemClock(), why)
        print(f"vakr: the pull failed: {why}\nthe last good bundle and the inventory stay as "
              "they are", file=sys.stderr)  # fmt: skip
        if args.json:
            emit(args, [], {"pulled": False, "error": why})
        return EXIT_INVALID
    counts = {kind: len(getattr(bundle, kind)) for kind in ("regions", "sites", "devices",
                                                             "circuits")}  # fmt: skip
    said = ", ".join(f"{n} {kind}" for kind, n in counts.items())
    when = local_time(bundle.generated_at, display_zone(zone_from_config(config)))
    emit(args, [f"{bundle.producer} {bundle.version}, bundle of {when}: "
                f"{said}", "see what it would change: vakr inventory plan"],
         {"pulled": True, "generated_at": stamp(bundle.generated_at), **counts})  # fmt: skip
    return EXIT_OK
