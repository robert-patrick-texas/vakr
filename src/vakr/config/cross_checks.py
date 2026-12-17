"""Cross-option rules that ``vakr config validate`` runs after the catalog's own (CONF-009).

The catalog checks each option alone: its type, range, or allowed values.
Some rules need a subsystem's own knowledge or span several options: a
``re:`` keyword that could backtrack catastrophically (POLICY-005), a
lateness threshold above the start delay (E.25), spool thresholds out of
order (E.24). Each subsystem owns its rule; this module lists them, so an
operator finds the problem when validating rather than when a service
refuses to start.

Dependencies:
    vakr.config.keyword_check, vakr.scheduler.settings, vakr.ingest.settings,
    vakr.inventory.settings, vakr.auth.settings, vakr.api.settings: The subsystem rules.

Safety:
    Read-only. Messages name options and values, never secrets.

Example:
    >>> [label for label, _ in rules()][:2]
    ['unsafe or invalid interface keyword', 'inconsistent scheduler settings']
"""

from collections.abc import Callable
from functools import partial
from pathlib import Path

from vakr.api.settings import api_problems
from vakr.auth.settings import auth_problems
from vakr.config.keyword_check import keyword_problems
from vakr.config.loader import EffectiveConfig
from vakr.config.node import node_problems
from vakr.ingest.settings import spool_problems
from vakr.inventory.settings import inventory_problems
from vakr.inventory.source.settings import source_problems
from vakr.scheduler.settings import scheduler_problems

type Rule = Callable[[EffectiveConfig], list[str]]


def rules(config_dir: Path | None = None) -> tuple[tuple[str, Rule], ...]:
    """List the rules as ``(what is wrong, rule)`` pairs, in the order they run.

    Args:
        config_dir: The configuration directory whose inventory file is
            checked (E.26 #5); ``None`` for the installed one.

    Returns:
        tuple[tuple[str, Rule], ...]: The pairs; the first failing rule is reported.

    Raises:
        None
    """
    return (
        ("unsafe or invalid interface keyword", keyword_problems),
        ("inconsistent scheduler settings", scheduler_problems),
        ("inconsistent spool settings", spool_problems),
        ("invalid inventory file", partial(inventory_problems, config_dir=config_dir)),
        ("inconsistent inventory source settings", source_problems),
        ("inconsistent auth settings", auth_problems),
        ("invalid api settings", api_problems),
        ("invalid node settings", node_problems),
    )


def first_problem(
    config: EffectiveConfig, config_dir: Path | None = None
) -> tuple[str, list[str]] | None:
    """Run the rules and return the first one that finds problems.

    Args:
        config: The effective configuration, already valid option by option.
        config_dir: The configuration directory it came from; ``None`` for the installed one.

    Returns:
        tuple[str, list[str]] | None: What is wrong and one line per
        problem, or ``None`` when every rule passes.

    Raises:
        None
    """
    for label, rule in rules(config_dir):
        if problems := rule(config):
            return label, problems
    return None
