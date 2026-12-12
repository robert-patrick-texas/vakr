"""What stops a service at its start, of all that the operator's files decide (16.3, CONF-009).

The collector and the API read ``/etc/vakr`` once, at their start, and exit
with 78 when they refuse a file. A running service does not notice a
mistake that somebody saved since. So everything that restarts the services,
or migrates the database that they use, makes the same check first (E.14
decision 8): the package's script and self-update through ``vakr config
validate``, and ``vakr db migrate``. They check only for the services that
run, so nothing blocks an update for one that does not.

Dependencies:
    vakr.config.project, cross_checks: The options and the rules of both services.
    vakr.app.collector.preflight, vakr.policy.files: What only the collector checks.
    vakr.health.service_check: Which services run, or are enabled.

Safety:
    Read-only. Run as the ``vakr`` user it also finds a file that the
    services cannot read. Messages name files and keys, never secrets.

Example:
    $ sudo vakr config validate
    configuration valid: 1 operator file(s), config_version 3
"""

import socket
from collections.abc import Sequence
from pathlib import Path

from vakr.config import project
from vakr.config.loader import EffectiveConfig
from vakr.paths import InstallPaths
from vakr.service.units import COLLECTOR, UNITS

type Problem = tuple[str, Sequence[str]]
"""What is wrong, and one line for each problem."""

RUNNING_ENV = "VAKR_CHECK_RUNNING_ONLY"
"""Set by the package's script and self-update; older releases ignore it."""
HIDDEN = ("home", "root", "run/user", "tmp", "var/tmp")
"""What ``ProtectHome`` and ``PrivateTmp`` in both units hide from the services (15.3)."""


def start_problem(config_dir: Path | None = None, *, running_only: bool = False) -> Problem | None:
    """Find the first thing in the files for which a service would refuse to start.

    Args:
        config_dir: Another directory to check, without the files that only
            an installed node has; ``None`` checks the installed node.
        running_only: Check only for the services that run now, which an
            update could stop. Otherwise for those that are enabled too.

    Returns:
        Problem | None: What is wrong, or ``None`` when the services take the files.

    Raises:
        None
    """
    from vakr.config.cross_checks import first_problem  # the rules import vakr.config

    services = frozenset[str]() if config_dir else _services(running_only)
    if running_only and not services:
        return None
    folder = config_dir or InstallPaths.from_environment().config_dir
    try:
        found = project.inspect(folder)
        if found.issues:
            return "configuration invalid", [str(issue) for issue in found.issues]
        if problem := first_problem(EffectiveConfig(found.nested(), found.sources)):
            return f"configuration invalid: {problem[0]}", problem[1]
    except OSError as exc:
        where = exc.filename or folder
        return "configuration not readable", [f"cannot read {where}: {exc.strerror}"]
    return _collector_problem() if COLLECTOR in services else None


def _services(running_only: bool) -> frozenset[str]:
    """Find the services to check for; both when systemd does not answer.

    Args:
        running_only: Leave out a service that is enabled and does not run.

    Returns:
        frozenset[str]: Their units.

    Raises:
        None
    """
    from vakr.health.service_check import ask_systemd, wanted

    found = ask_systemd(UNITS)
    if found is None and running_only:
        return frozenset()  # without systemd no service runs
    if not found:
        return frozenset(UNITS)
    return frozenset(n for n, u in found.items() if u.up or (not running_only and wanted(u)))


def host_notes(config: EffectiveConfig) -> list[str]:
    """Say what the files alone can't decide: a drop-in or the host may make it right.

    Args:
        config: The effective configuration, already valid.

    Returns:
        list[str]: One line for each thing that could keep a service from starting.

    Raises:
        None
    """
    from vakr.api.settings import api_settings_from_config
    from vakr.inventory.settings import configured_path
    from vakr.policy.files import POLICIES_FILE

    paths = InstallPaths.from_environment()
    api = api_settings_from_config(config, paths)
    files = (configured_path(config, paths.config_dir), paths.config_dir / POLICIES_FILE)
    notes = [f"{file}: the units hide {paths.root / name} from the services" for file in files
             for name in HIDDEN if file.resolve().is_relative_to(paths.root / name)]  # fmt: skip
    if config.get("api.socket_path") and not api.socket_path.parent.is_dir():
        notes.append(f"api.socket_path: {api.socket_path.parent} does not exist now")
    if api.listen_address and api.port < 1024:
        notes.append("api.port: a port below 1024 needs an extra right")
    if api.listen_address:
        family = socket.AF_INET6 if ":" in api.listen_address else socket.AF_INET
        try:
            socket.create_server((api.listen_address, 0), family=family).close()
        except OSError:
            notes.append(f"api.listen_address: this host can't use {api.listen_address} now")
    return notes


def _collector_problem() -> Problem | None:
    """Check the two files that only the collector reads at its start.

    Args:
        None

    Returns:
        Problem | None: What is wrong with the credentials or the rules.

    Raises:
        None
    """
    from vakr.app.collector.preflight import PreflightError, open_credentials
    from vakr.policy.errors import PolicyError
    from vakr.policy.files import POLICIES_FILE, load_policy_file

    paths = InstallPaths.from_environment()
    try:
        open_credentials(paths.secrets_dir, development=False)
        if (rules := paths.config_dir / POLICIES_FILE).is_file():
            load_policy_file(rules)
    except PreflightError as exc:
        return "credentials refused", [exc.message]
    except PolicyError as exc:
        return "collection rules invalid", [str(issue) for issue in exc.issues]
    return None
