"""Handlers for ``vakr config`` subcommands.

Operators use these during installs, upgrades, and incidents: to see what
vakr is actually running with and why, to check an edit before a restart,
and to learn what a release added (CONF-006, CONF-009, CFGM-001, CFGM-004,
CFGM-006). ``cmd_config`` defines the arguments; this module does the work,
but for ``upgrade``, which is in ``vakr.config.upgrading``.

Dependencies:
    vakr.config.project: vakr's catalog, layout, and rendered texts.
    vakr.config.start_check: The services' own check of the files.
    vakr.lifecycle.configmerge: Annotation and state tracking.
    vakr.query.settings: The master time zone, in which backups are named.

Safety:
    ``show-effective``, ``validate``, ``new-options`` (without
    ``--annotate``), ``defaults`` (without ``--output``), and ``template`` are
    read-only. Output masks credentials in URLs and never prints secrets.

Example:
    $ vakr config validate
    configuration valid: 1 operator file, config_version 1
"""

import argparse
import os
import sys
from collections.abc import Sequence
from datetime import datetime

from vakr.config import project
from vakr.config.loader import EffectiveConfig
from vakr.config.option_listing import brief_lines, described_lines
from vakr.config.start_check import RUNNING_ENV, host_notes, services_to_check, start_problem
from vakr.domain.plurals import counted
from vakr.lifecycle.configmerge import (
    Issue,
    UpgradeError,
    annotate,
    new_options,
    one_line,
    read_state,
    redact,
    toml_literal,
)
from vakr.paths import InstallPaths
from vakr.service.units import EX_CONFIG


def report(issues: Sequence[Issue | str], what: str) -> None:
    """Print validation problems to stderr, one ``file:line: key: message`` each.

    Args:
        issues: Problems to print, each on one line, whatever the files hold.
        what: Closing sentence, such as ``"configuration invalid"``.

    Returns:
        None

    Raises:
        None
    """
    for issue in issues:
        print(one_line(str(issue)), file=sys.stderr)
    print(f"{what}: {counted(len(issues), 'problem')}", file=sys.stderr)


def show_effective(args: argparse.Namespace) -> int:
    """Print every effective value as TOML, optionally with its source.

    Args:
        args: ``config_dir`` and ``sources``.

    Returns:
        int: 0 when the configuration is valid, 1 otherwise (values are
        still printed so the operator can see what would apply).

    Raises:
        OSError: If an operator file cannot be read.
    """
    result = project.inspect(args.config_dir or InstallPaths.from_environment().config_dir)
    catalog = project.catalog()
    print(f"config_version = {catalog.config_version}")
    for option in catalog.options:
        line = f"{option.key} = {toml_literal(redact(option.spec, result.values[option.key]))}"
        if args.sources:
            line += "  # " + ", ".join(str(origin) for origin in result.sources[option.key])
        print(line)
    if result.issues:
        report(result.issues, "configuration invalid")
    return 1 if result.issues else 0


def print_warnings(lines: Sequence[str]) -> None:
    """Print advice that changes no exit code.

    Args:
        lines: The advice.

    Returns:
        None

    Raises:
        None
    """
    for line in lines:
        print(f"warning: {line}")


def validate(args: argparse.Namespace, *, every: bool = False) -> int:
    """Check what the services check at their start, without starting anything (CONF-009).

    Args:
        args: ``config_dir``.
        every: Check for both services, also when nobody enabled them yet.

    Returns:
        int: 0 when the services take the files, 78 when one would refuse
        them, as its own exit status would be then.

    Raises:
        OSError: If an operator file cannot be read.
    """
    running = RUNNING_ENV in os.environ
    units = None if args.config_dir else services_to_check(running, every)  # ask systemd once
    if found := start_problem(args.config_dir, running_only=running, every=every, units=units):
        report(found[1], found[0])
        return EX_CONFIG
    # Lazy imports: the subsystem rules import vakr.config.loader themselves.
    from vakr.config.upgrading import old_record_notes

    config_dir = args.config_dir or InstallPaths.from_environment().config_dir
    result = project.inspect(config_dir)
    config = EffectiveConfig(result.nested(), result.sources)
    current = project.catalog().config_version
    from vakr.inventory.settings import inventory_warnings, places_note

    if units is not None:
        for note in host_notes(config, units):
            print(f"note: not checked: {note}")
    print_warnings(inventory_warnings(config, config_dir))
    for note in places_note(config, config_dir):
        print(note)
    for path, version in result.versions.items():
        if version < current:
            print(f"note: {path} is at config_version {version}; run `vakr config upgrade`")
    for note in old_record_notes(config, config_dir):
        print(note)
    files = counted(len(result.versions), "operator file")
    print(f"configuration valid: {files}, config_version {current}")
    return 0


def list_new_options(args: argparse.Namespace) -> int:
    """List options added since a release, optionally annotating operator files.

    Args:
        args: ``config_dir``, ``since`` (``None`` means the previously
            deployed release), ``describe``, and ``annotate``.

    Returns:
        int: 0 on success, 1 when annotation is refused, 2 for a bad
        ``--since``.

    Raises:
        OSError: If annotation cannot write; written files are rolled back.
    """
    paths = InstallPaths.from_environment()
    since = args.since
    if since is None:
        try:
            since = read_state(project.state_path(paths)).previous
        except ValueError, TypeError:
            since = None
    if since is None:
        print("no previous release recorded yet; pass --since VERSION", file=sys.stderr)
        return 0
    try:
        options = new_options(project.catalog(), since)
    except ValueError as exc:
        print(f"--since: {exc}", file=sys.stderr)
        return 2
    print(f"options added since {since}: {len(options)}")
    listing = described_lines(options) if args.describe else brief_lines(options, since)
    if listing:
        print("\n".join(listing))
    if not args.annotate or not options:
        return 0
    return _annotate(args, paths, options)


def _annotate(args: argparse.Namespace, paths: InstallPaths, options: Sequence) -> int:
    """Append the listed options as comments to the relevant operator files.

    Args:
        args: ``config_dir``.
        paths: Installation layout.
        options: Options to annotate.

    Returns:
        int: 0 on success, 1 when the configuration is invalid.

    Raises:
        OSError: If writing fails; written files are rolled back.
    """
    from vakr.query.settings import read_zone  # vakr.query imports vakr.config

    layout = project.layout(args.config_dir or paths.config_dir)
    now = datetime.now(read_zone(layout.config_dir)[0])  # the backup's name (ADR-039)
    try:
        result, added = annotate(project.catalog(), project.migrations(), layout, options,
                                 project.backup_root(paths), now)  # fmt: skip
    except UpgradeError as exc:
        report(exc.issues, "annotation refused, operator files unchanged")
        return 1
    for change in result.changes:
        print(f"annotated {change.path}")
    done = counted(len(added), "option")
    print(f"annotated {done}; {len(options) - len(added)} already set or noted")
    return 0


def write_defaults(args: argparse.Namespace) -> int:
    """Print the documented defaults, or write the packaged defaults directory.

    Args:
        args: ``output`` (directory or ``None`` for stdout) and ``markdown``.

    Returns:
        int: 0.

    Raises:
        OSError: If the output directory cannot be written.
    """
    if args.output is None:
        text = project.reference_markdown() if args.markdown else project.defaults_text()
        sys.stdout.write(text)
        return 0
    outputs = {
        project.DEFAULTS_FILE: project.defaults_text(),
        project.CATALOG_FILE: project.resource_text(project.CATALOG_FILE),
        project.MIGRATIONS_FILE: project.resource_text(project.MIGRATIONS_FILE),
        project.TEMPLATE_FILE: project.template_text(),
    }
    if args.markdown:
        outputs["configuration.md"] = project.reference_markdown()
    from vakr.policy.object_sets_file import OBJECTS_DIR, packaged_set_files  # no import cycle

    for name, text in packaged_set_files().items():  # the packaged object sets (ADR-038)
        outputs[f"{OBJECTS_DIR}/{name}"] = text
    (args.output / OBJECTS_DIR).mkdir(parents=True, exist_ok=True)
    for name, text in outputs.items():
        (args.output / name).write_text(text, encoding="utf-8")
        print(args.output / name)
    return 0


def print_template(args: argparse.Namespace) -> int:  # noqa: ARG001 - uniform handler signature
    """Print the starter ``config.toml`` that the package installs when none exists.

    Args:
        args: Parsed arguments (unused).

    Returns:
        int: 0.

    Raises:
        None
    """
    sys.stdout.write(project.template_text())
    return 0
