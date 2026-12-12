"""What stops a service at its start, of all that the operator's files decide (16.3, CONF-009).

The collector and the API read ``/etc/vakr`` once, at their start, and exit
with 78 when they refuse a file. A running service does not notice a
mistake that somebody saved since. So everything that restarts the services,
or migrates the database that they use, makes the same check first (E.14
decision 8): the package's script and self-update through ``vakr config
validate``, and ``vakr db migrate``.

Dependencies:
    vakr.config.project, cross_checks: The options and the rules of both services.
    vakr.app.collector.preflight, vakr.policy.files: What only the collector checks.
    vakr.health.service_check: Which services are wanted on this node.

Safety:
    Read-only. Run as the ``vakr`` user it also finds a file that the
    services cannot read. Messages name files and keys, never secrets.

Example:
    $ sudo vakr config validate
    configuration valid: 1 operator file(s), config_version 3
"""

import errno
import socket
from collections.abc import Sequence
from pathlib import Path

from vakr.config import project
from vakr.config.loader import EffectiveConfig
from vakr.paths import InstallPaths
from vakr.service.units import API, COLLECTOR, UNITS

type Problem = tuple[str, Sequence[str]]
"""What is wrong, and one line for each problem."""


HIDDEN = ("home", "root", "run/user", "tmp", "var/tmp")
"""What ``ProtectHome`` and ``PrivateTmp`` in both units hide from the services (15.3)."""


def start_problem(config_dir: Path | None = None) -> Problem | None:
    """Find the first thing in the files for which a service would refuse to start.

    Not checked, because the answer could be wrong here: whether the API may
    use its port and write in its socket's folder.

    Args:
        config_dir: Another directory to check, without the files that only
            an installed node has; ``None`` checks the installed node.

    Returns:
        Problem | None: What is wrong, or ``None`` when both services take the files.

    Raises:
        None
    """
    from vakr.config.cross_checks import first_problem  # the rules import vakr.config

    folder = config_dir or InstallPaths.from_environment().config_dir
    try:
        found = project.inspect(folder)
        if found.issues:
            return "configuration invalid", [str(issue) for issue in found.issues]
        config = EffectiveConfig(found.nested(), found.sources)
        if not config_dir and (lines := _hidden_files(config)):
            return "files hidden from the services", lines
        if problem := first_problem(config):
            return f"configuration invalid: {problem[0]}", problem[1]
    except OSError as exc:
        where = exc.filename or folder
        return "configuration not readable", [f"cannot read {where}: {exc.strerror}"]
    return None if config_dir else _node_problem(config)


def _hidden_files(config: EffectiveConfig) -> list[str]:
    """Find files that this process can read and the services cannot.

    Args:
        config: The effective configuration, which locates the inventory.

    Returns:
        list[str]: One line for each file, or link to one, in a hidden folder.

    Raises:
        None
    """
    from vakr.inventory.settings import configured_path
    from vakr.policy.files import POLICIES_FILE

    paths = InstallPaths.from_environment()
    files = (configured_path(config, paths.config_dir), paths.config_dir / POLICIES_FILE)
    return [
        f"{file}: the services can't see files under {paths.root / name}; keep it in "
        f"{paths.config_dir}"
        for file in files
        for name in HIDDEN
        if file.resolve().is_relative_to(paths.root / name)
    ]


def _node_problem(config: EffectiveConfig) -> Problem | None:
    """Check what only one of the services needs, where that one is wanted.

    Args:
        config: The effective configuration.

    Returns:
        Problem | None: What is wrong for a service that runs or is enabled.

    Raises:
        None
    """
    from vakr.health.service_check import ask_systemd, wanted

    found = ask_systemd(UNITS)
    here = {name for name, unit in (found or {}).items()
            if wanted(unit) or unit.state in ("active", "activating")}  # fmt: skip
    if API in here and (line := _api_place_problem(config)):
        return "configuration invalid: invalid api settings", [line]
    # Without an answer from systemd the collector may be wanted.
    return _collector_problem() if not found or COLLECTOR in here else None


def _api_place_problem(config: EffectiveConfig) -> str | None:
    """Check that this host has the API's address and its socket's folder.

    Args:
        config: The effective configuration.

    Returns:
        str | None: What is missing.

    Raises:
        None
    """
    from vakr.api.settings import api_settings_from_config

    settings = api_settings_from_config(config, InstallPaths.from_environment())
    if not (folder := settings.socket_path.parent).is_dir():
        return f"api.socket_path: {folder} does not exist"
    if address := settings.listen_address:
        family = socket.AF_INET6 if ":" in address else socket.AF_INET
        try:
            with socket.socket(family, socket.SOCK_STREAM) as probe:
                probe.bind((address, 0))  # any free port: the running API holds its own
        except OSError as exc:
            if exc.errno == errno.EADDRNOTAVAIL:
                return f"api.listen_address: this host does not have the address {address}"
    return None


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
