"""What systemd says of a collector whose last report is not current (OPS-001, OPS-T03, E.95).

``silence`` is asked only then. It tells a collector that somebody stopped from one that
starts, that cannot start, and that runs without a report, and it names the next command.

Dependencies:
    vakr.health.service_check: The question to systemd.
    vakr.lifecycle.update.units: The unit's state.

Safety:
    Read-only, as any user.

Example:
    >>> last_report(-7200.0)
    "the last report of the collector has a time 2 h ahead of this host's clock"
"""

from dataclasses import dataclass

from vakr.health.service_check import ask_systemd, wanted
from vakr.lifecycle.update.units import Unit
from vakr.query.text import age_text
from vakr.service.units import COLLECTOR

TARGET = "vakr.target"
"""The unit that starts the services at boot: a service that is enabled without it stays down."""
TRIES = 3
"""Starts by systemd itself after which a start that is under way is no good sign any more."""
SETTLES_S = 180.0
"""A collector that has run this long has sent three reports."""


@dataclass(frozen=True, slots=True)
class Silence:
    """Why there is no current report.

    Attributes:
        text: The sentence for a person; ``None`` when another check has it.
        runs: Whether the collector runs, or systemd tries to start it.
    """

    text: str | None
    runs: bool


def last_report(age_s: float) -> str:
    """Word the time of the last report.

    Args:
        age_s: Its age in seconds; negative when the clock was set back since.

    Returns:
        str: The words.

    Raises:
        None
    """
    if age_s < 0:
        ahead = age_text(-age_s)
        return f"the last report of the collector has a time {ahead} ahead of this host's clock"
    return f"the last report of the collector is {age_text(age_s)} old"


def silence(age_s: float, *, peer: bool) -> Silence | None:
    """Ask systemd why a collector that has reported does not report now.

    Args:
        age_s: Age of its last report.
        peer: Whether this node is a peer: a stopped one never hears that it is retired.

    Returns:
        Silence | None: ``None`` when it starts, or has just started, and nothing is wrong.

    Raises:
        None
    """
    found, last = ask_systemd((COLLECTOR, TARGET)) or {}, last_report(age_s)
    unit = found.get(COLLECTOR)
    if unit is None or not unit.enabled:  # no systemd, no answer from it, or no such unit
        return Silence(f"{last}; if it does not run, no device is polled", runs=False)
    see = f"`sudo journalctl -u {COLLECTOR}`"
    if unit.up or unit.state == "activating" or unit.queued:
        trouble = _in_vain(unit)
        return Silence(f"{trouble}; {last}; see {see}", runs=True) if trouble else None
    if unit.failed and wanted(unit):
        return Silence(None, runs=False)  # the services check is CRITICAL, with the reason
    start = _start(unit, found.get(TARGET))
    what = f"{COLLECTOR} does not run, so no device is polled; {last}; run {start}"
    if unit.failed:
        what = (f"{COLLECTOR} failed ({unit.reason}), so no device is polled; {last}; see {see}, "
                f"then run {start}")  # fmt: skip
    gone = ", or remove vakr here if this collector was retired" if peer else ""
    return Silence(f"{what}{gone}", runs=False)


def _in_vain(unit: Unit) -> str | None:
    """Say that a collector that runs or starts does no work.

    Args:
        unit: The collector.

    Returns:
        str | None: The sentence; ``None`` while it may still be at its start.

    Raises:
        None
    """
    if unit.up:
        long = unit.active_s is not None and unit.active_s > SETTLES_S
        return f"{COLLECTOR} runs, but it sends no report" if long else None
    if unit.tries < TRIES:
        return None
    return (f"systemd has tried {unit.tries} times to start {COLLECTOR} again, and no device is "
            "polled")  # fmt: skip


def _start(unit: Unit, target: Unit | None) -> str:
    """Name the command that starts the collector now and at each boot.

    Args:
        unit: The collector, which does not run.
        target: ``vakr.target``, if systemd knows it.

    Returns:
        str: One command, or two for a masked unit.

    Raises:
        None
    """
    if wanted(unit) and (target is None or wanted(target)):
        return f"`sudo systemctl start {COLLECTOR}`"
    start = f"`sudo systemctl enable --now {COLLECTOR} {TARGET}`"
    if not unit.enabled.startswith("masked"):
        return start
    runtime = " --runtime" if unit.enabled == "masked-runtime" else ""
    return f"`sudo systemctl unmask{runtime} {COLLECTOR}`, then {start}"
