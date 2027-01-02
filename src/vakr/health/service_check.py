"""Self-health check of vakr's systemd services (OPS-001, SVC-009, E.27 decision 19).

A collector that systemd no longer starts cannot report its own trouble,
and the other checks see it late: the spool stays quiet after a clean stop,
and a missing API socket is normal on a node without the API. So ``vakr
check health`` asks systemd itself.

- CRITICAL: the collector or the API is ``failed``: systemd gave up on it.
- OK: everything else. The ``collector`` check warns when the collector does not
  run any more, whoever stopped it (E.95). A service that a person stopped, one that is
  starting, stopping, or between two tries, and one that is disabled,
  masked, or not installed raise no alarm. Neither does a host without
  systemd, nor a systemd that does not answer; the summary says so.

The daily update is no service that collects. When its run failed, the
``update`` check warns, with the words of ``failed_daily_run``.

Dependencies:
    vakr.lifecycle.update.units: The question to systemd, shared with self-update.
    vakr.service.units: The units' names.

Safety:
    Read-only, as any user, and bounded by ``ANSWER_S``.

Example:
    $ vakr check health
    VAKR CRITICAL - services: vakr-collector.service failed (start-limit-hit); see ...
"""

from vakr.health.model import CheckResult, Status
from vakr.lifecycle.update.process import run_command
from vakr.lifecycle.update.units import Unit, read_units
from vakr.paths import InstallPaths
from vakr.service.units import EX_CONFIG, SYSTEMCTL, UNITS, UPDATE_SERVICE, UPDATE_TIMER

NAME = "services"
ANSWER_S = 2.0
"""Seconds that systemd has for its answer, which takes about 0.01 s (E.27)."""


def ask_systemd(units: tuple[str, ...]) -> dict[str, Unit] | None:
    """Ask systemd for the state of some units, where it runs.

    Args:
        units: The units.

    Returns:
        dict[str, Unit] | None: The units, empty when systemd did not
        answer; ``None`` on a host that systemd did not boot.

    Raises:
        None
    """
    booted = InstallPaths.from_environment().run_dir.parent / "systemd/system"  # sd_booted(3)
    return read_units(run_command, SYSTEMCTL, units, ANSWER_S) if booted.is_dir() else None


def wanted(unit: Unit) -> bool:
    """Say whether somebody wants the service to run.

    Args:
        unit: The service.

    Returns:
        bool: ``False`` when it is disabled, masked, or not installed.

    Raises:
        None
    """
    return unit.enabled.startswith("enabled")


def _shown(name: str, unit: Unit) -> str:
    """Word a service that raises no alarm.

    Args:
        name: Its name.
        unit: Its state.

    Returns:
        str: Such as ``vakr-api.service inactive``; a failed one says why it does not count.

    Raises:
        None
    """
    aside = f" ({unit.enabled or 'not installed'})" if unit.failed else ""
    return f"{name} {unit.state}{aside}"


def check_services() -> CheckResult:
    """Report a collector or an API that systemd gave up on.

    Args:
        None

    Returns:
        CheckResult: As the module docstring describes. A CRITICAL one names
        each service, systemd's reason, and the commands to run next.

    Raises:
        None
    """
    found = ask_systemd(UNITS)
    if found is None:
        return CheckResult(NAME, Status.OK, "systemd does not run here")
    if not found:
        why = f"not known: systemd did not answer within {ANSWER_S:g} s"
        return CheckResult(NAME, Status.OK, why)
    failed = {name: unit for name, unit in found.items() if unit.failed and wanted(unit)}
    if not failed:
        states = ", ".join(_shown(name, unit) for name, unit in found.items())
        return CheckResult(NAME, Status.OK, states)
    what = ", ".join(f"{name} failed ({unit.reason})" for name, unit in failed.items())
    refused = any(unit.reason == f"exit code {EX_CONFIG}" for unit in failed.values())
    step = f"{_refusal_step()}, then" if refused else "see"
    journal = " ".join(f"-u {name}" for name in failed)
    commands = f"`sudo systemctl status {' '.join(failed)}` and `sudo journalctl {journal}`"
    return CheckResult(NAME, Status.CRITICAL, f"{what}; {step} {commands}")


def _refusal_step() -> str:
    """Name why a service refused its start, and the command that shows it (E.50).

    Args:
        None

    Returns:
        str: The cause and the command, from the check of the saved files.

    Raises:
        None
    """
    from vakr.health.next_start import refusal_step  # it imports the start check, which imports us

    return refusal_step()


def failed_daily_run() -> str | None:
    """Say that the update timer's last run failed, while the timer is on.

    Args:
        None

    Returns:
        str | None: What failed and where to look, or ``None``.

    Raises:
        None
    """
    found = ask_systemd((UPDATE_TIMER, UPDATE_SERVICE)) or {}
    timer, run = found.get(UPDATE_TIMER), found.get(UPDATE_SERVICE)
    if timer is None or run is None or timer.state != "active" or not run.failed:
        return None
    return f"the daily run failed ({run.reason}); see `sudo journalctl -u {UPDATE_SERVICE}`"
