"""Refuse CLI metadata edits on a peer, naming the primary (MPOS-003, MPOS-T03).

A peer's metadata is a copy of its primary's, replaced at every pull, so a
local edit would be lost and would diverge meanwhile. ``refused_on_peer``
wraps the handlers that write replicated metadata (``vakr user`` changes,
``vakr inventory apply``, ``vakr device add|set|remove``, ``vakr site`` changes,
``vakr interface claim|annotate|tag``, identity-review decisions, and manual rediscovery);
it runs inside ``guarded``, which turns the refusal into ``vakr: <message>``
and exit status 1.

Dependencies:
    vakr.config: The effective configuration and the node rules.
    vakr.replication.conflict: Whether another node took over as the primary.

Safety:
    Reads the configuration and what this node knows of its partner; changes nothing.

Example:
    >>> refused_on_peer.__name__
    'refused_on_peer'
"""

import argparse
import functools
from collections.abc import Callable
from pathlib import Path

from vakr.config.loader import ConfigError, EffectiveConfig, load_effective_config
from vakr.config.node import node_settings
from vakr.paths import InstallPaths
from vakr.ports.clock import SystemClock
from vakr.query.settings import zone_from_config
from vakr.query.text import display_zone
from vakr.replication.conflict import Conflict, conflict_at

type Handler = Callable[[argparse.Namespace], int]


def peer_refusal(*, timer: bool = False) -> str | None:
    """Say why metadata edits are refused on this node, or ``None`` on a primary.

    Args:
        timer: Refuse on a primary that looks like the old one too (E.43 decision 19): what it
            writes is thrown away once somebody demotes it. A person may still write there.

    Returns:
        str | None: The refusal, naming the primary.

    Raises:
        None
    """
    paths = InstallPaths.from_environment()
    try:
        config = load_effective_config(paths.config_dir)
    except ConfigError:
        return None  # an unreadable configuration is reported by the command itself
    found = primaries(config, paths.state_dir) if timer else None
    return node_settings(config).refusal() or (found.text if found and found.here else None)


def primaries(config: EffectiveConfig, state_dir: Path) -> Conflict | None:
    """Say whether this node and its partner are both primaries (E.39).

    Args:
        config: The effective configuration.
        state_dir: The state directory.

    Returns:
        Conflict | None: What the node knows of it, with times in the master time zone.

    Raises:
        None
    """
    zone = display_zone(zone_from_config(config))
    return conflict_at(state_dir, node_settings(config), SystemClock().now_utc(), zone)


def refused_on_peer(run: Handler) -> Handler:
    """Wrap a handler so it refuses on a peer before it touches metadata.

    Args:
        run: The handler.

    Returns:
        Handler: The wrapped handler.

    Raises:
        None
    """

    @functools.wraps(run)
    def handler(args: argparse.Namespace) -> int:
        """Refuse on a peer, else run.

        Args:
            args: Parsed arguments.

        Returns:
            int: Exit status.

        Raises:
            ValueError: On a peer; ``guarded`` prints it.
        """
        if (refusal := peer_refusal()) is not None:
            raise ValueError(refusal)
        return run(args)

    return handler
