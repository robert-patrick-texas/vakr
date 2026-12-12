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
from vakr.paths import InstallPaths

type Problem = tuple[str, Sequence[str]]
"""What is wrong, and one line for each problem."""


def start_problem(config_dir: Path | None = None) -> Problem | None:
    """Find the first thing in the files for which a service would refuse to start.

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
        if problem := first_problem(EffectiveConfig(found.nested(), found.sources)):
            return f"configuration invalid: {problem[0]}", problem[1]
    except OSError as exc:
        where = exc.filename or folder
        return "configuration not readable", [f"cannot read {where}: {exc.strerror}"]
    return None if config_dir else _collector_problem()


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
