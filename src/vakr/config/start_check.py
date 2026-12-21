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

from collections.abc import Sequence
from pathlib import Path

from vakr.config import project
from vakr.config.loader import EffectiveConfig
from vakr.lifecycle.configmerge import may_exist
from vakr.lifecycle.update.units import Unit
from vakr.paths import InstallPaths
from vakr.service.units import API, COLLECTOR, UNITS

type Problem = tuple[str, Sequence[str]]
"""What is wrong, and one line for each problem."""

RUNNING_ENV = "VAKR_CHECK_RUNNING_ONLY"
"""Set by the package's script and self-update; older releases ignore it."""
HOME = ("home", "root", "run/user")
"""What ``ProtectHome=yes`` hides: a service that must read a file there exits 78 (15.3)."""
TMP = ("tmp", "var/tmp")
"""What ``PrivateTmp`` hides: a file there looks as if it were missing, and the service starts."""


def start_problem(
    config_dir: Path | None = None,
    *,
    running_only: bool = False,
    every: bool = False,
    units: dict[str, Unit] | None = None,
) -> Problem | None:
    """Find the first thing in the files for which a service would refuse to start.

    Args:
        config_dir: Another directory to check, without the files that only
            an installed node has; ``None`` checks the installed node.
        running_only: Check only for the services that run now, which an
            update could stop. Otherwise for those that are enabled too.
        every: Check for both services, also when nobody enabled them yet.
        units: The services to check for, from ``services_to_check`` with the same
            flags; ``None`` asks systemd.

    Returns:
        Problem | None: What is wrong, or ``None`` when the services take the files.

    Raises:
        None
    """
    from vakr.config.cross_checks import first_problem  # the rules import vakr.config

    if config_dir:
        services = {}
    else:
        services = services_to_check(running_only, every) if units is None else units
    if running_only and not services:
        return None
    folder = config_dir or InstallPaths.from_environment().config_dir
    try:
        found = project.inspect(folder)
        if found.issues:
            return "configuration invalid", [str(issue) for issue in found.issues]
        config = EffectiveConfig(found.nested(), found.sources)
        if lines := _hidden(config, services):
            return "file hidden from the services by ProtectHome=yes", lines
        if problem := first_problem(config, config_dir):
            return f"configuration invalid: {problem[0]}", problem[1]
    except OSError as exc:
        where = exc.filename or folder
        return "configuration not readable", [f"cannot read {where}: {exc.strerror}"]
    api = _api_problem(config, services)
    return api or (_collector_problem() if COLLECTOR in services else None)


def rule_problems(config: EffectiveConfig) -> dict[str, list[str]]:
    """Run every rule between the options and the other files, for CONF-011.

    ``start_problem`` stops at the first rule that fails. A person who edits
    one file must see all, because the first may be about another file.

    Args:
        config: The effective configuration, already valid option by option.

    Returns:
        dict[str, list[str]]: For each rule, also one that passes, its problems.

    Raises:
        None
    """
    from vakr.config.cross_checks import rules  # the rules import vakr.config

    found = {"hidden inventory": _hidden(config, services_to_check(running_only=False, every=True))}
    return found | {label: rule(config) for label, rule in rules()}


def _hidden(config: EffectiveConfig, services: dict[str, Unit]) -> list[str]:
    """Say whether ``ProtectHome=yes`` hides the inventory from one of the services.

    Args:
        config: The effective configuration, which locates it.
        services: The services that count.

    Returns:
        list[str]: One line, or none.

    Raises:
        None
    """
    if any(unit.protect_home == "yes" for unit in services.values()):
        return _in_folders(config, HOME)
    return []


def _api_unit(services: dict[str, Unit]) -> Unit | None:
    """Return ``vakr-api``'s unit when the start check checks it (E.49 #25).

    Only a ``vakr-api`` that systemd says runs or is enabled counts: a node may
    run without the API, and without systemd's answer nothing is known.

    Args:
        services: The services that count, as ``services_to_check`` found them.

    Returns:
        Unit | None: The unit, or ``None`` when the API's settings stay notes.

    Raises:
        None
    """
    from vakr.health.service_check import wanted

    unit = services.get(API)
    return unit if unit is not None and (unit.up or wanted(unit)) else None


def _api_problem(config: EffectiveConfig, services: dict[str, Unit]) -> Problem | None:
    """Say why ``vakr-api`` could not open its port or its socket at its next start (E.49).

    Args:
        config: The effective configuration, already valid.
        services: The services that count; only an API that ``_api_unit`` gives is checked.

    Returns:
        Problem | None: What is wrong, or ``None`` when it can serve or doesn't count.

    Raises:
        None
    """
    from vakr.api.settings import api_settings_from_config
    from vakr.config.api_serve import BIND_RIGHT, serve_problems

    if (unit := _api_unit(services)) is None:
        return None
    paths = InstallPaths.from_environment()
    low = BIND_RIGHT in unit.ambient.lower()
    sandbox = (unit.protect_system, unit.writable)  # the drop-ins merged (E.50)
    lines = serve_problems(api_settings_from_config(config, paths), paths.run_dir,
                           api_up=unit.up, may_bind_low=low, sandbox=sandbox)  # fmt: skip
    return ("the API could not serve", lines) if lines else None


def services_to_check(running_only: bool, every: bool = False) -> dict[str, Unit]:
    """Find the services to check for; both when systemd does not answer.

    Args:
        running_only: Leave out a service that is enabled and does not run.
        every: Leave out none.

    Returns:
        dict[str, Unit]: Their units, with nothing known when there is no answer.

    Raises:
        None
    """
    from vakr.health.service_check import ask_systemd, wanted

    found = ask_systemd(UNITS)
    if found is None and running_only:
        return {}  # without systemd no service runs
    if not found:
        return dict.fromkeys(UNITS, Unit("", "", "", ""))
    return {n: u for n, u in found.items()
            if every or u.up or (not running_only and wanted(u))}  # fmt: skip


def _in_folders(config: EffectiveConfig, folders: tuple[str, ...]) -> list[str]:
    """Say whether the inventory, or what it links to, is in one of these folders.

    Args:
        config: The effective configuration, which locates it.
        folders: Folders, from the root.

    Returns:
        list[str]: One line, or none.

    Raises:
        None
    """
    from vakr.inventory.settings import configured_path

    paths = InstallPaths.from_environment()
    file = configured_path(config, paths.config_dir)
    return [f"{file}: the services' units hide {paths.root / name}; keep it in {paths.config_dir}"
            for name in folders if file.resolve().is_relative_to(paths.root / name)]  # fmt: skip


def host_notes(config: EffectiveConfig, units: dict[str, Unit]) -> list[str]:
    """Say what the files alone can't decide: a drop-in or the host may make it right.

    The API's address, port, and socket folder are notes unless ``start_problem``
    checked them, for the same units (E.49 #25).

    Args:
        config: The effective configuration, already valid.
        units: The services that ``start_problem`` checked for.

    Returns:
        list[str]: One line for each thing that could keep a service from starting.

    Raises:
        None
    """
    from vakr.api.settings import api_settings_from_config
    from vakr.collectors.snmp.config import SOURCE_KEYS
    from vakr.config.api_serve import bind_error

    api = api_settings_from_config(config, InstallPaths.from_environment())
    notes = _in_folders(config, HOME + TMP)
    for key in SOURCE_KEYS.values():  # the collector names a missing one at each poll (E.51)
        if (address := config.get(key)) and bind_error(address, 0) is not None:
            notes.append(f"{key}: this host can't use {address} now")
    if _api_unit(units) is not None:
        return notes  # start_problem checked it (E.49 #25)
    if config.get("api.socket_path") and not api.socket_path.parent.is_dir():
        notes.append(f"api.socket_path: {api.socket_path.parent} does not exist now")
    if api.listen_address and api.port < 1024:
        notes.append("api.port: a port below 1024 needs an extra right")
    if api.listen_address and bind_error(api.listen_address, 0) is not None:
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
        if may_exist(rules := paths.config_dir / POLICIES_FILE):
            load_policy_file(rules)
    except PreflightError as exc:
        return "credentials refused", [exc.message]
    except PolicyError as exc:
        return "collection rules invalid", [str(issue) for issue in exc.issues]
    return None
