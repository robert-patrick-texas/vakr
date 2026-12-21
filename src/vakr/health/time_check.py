"""Self-health check of the host clock's time sync (SVC-007, E.52).

vakr stamps each poll with this host's clock. A clock that no time service
keeps in step moves poll times, graphs and the schedule report, and the two
positions of a site disagree. So ``vakr doctor`` and ``vakr check health``
ask systemd's ``timedatectl`` whether the kernel's clock is synchronized.
The question stays on this host: no packet leaves it, and any account may ask.

- OK: the clock is synchronized.
- WARNING: it is not. Collection goes on: a clock out of step is trouble of
  this host, never of a device.
- OK, with "not known" and the reason: no answer could be read, as the
  ``services`` check does when systemd does not answer (E.27 decision 19).

Dependencies:
    vakr.lifecycle.update.process: Runs the command, bounded in time.
    vakr.health.service_check: The time that systemd has for an answer.

Safety:
    Read-only, as any user, and bounded by ``ANSWER_S``. The summary holds
    fixed words only, never the command's output.

Example:
    $ vakr doctor
    [OK      ] time_sync: the clock is synchronized
"""

from vakr.health.model import CheckResult, Status
from vakr.health.service_check import ANSWER_S
from vakr.lifecycle.update.process import run_command

NAME = "time_sync"
TIMEDATECTL = "/usr/bin/timedatectl"
QUESTION = (TIMEDATECTL, "show", "--property=NTPSynchronized")
"""The kernel's own flag, which systemd-timedated reads for chrony and timesyncd alike."""
UNREAD = {
    127: "this host has no timedatectl",
    124: f"timedatectl did not answer within {ANSWER_S:g} s",
}
"""Why no answer was read, by ``run_command``'s exit status; any other gives no reason."""


def check_time_sync() -> CheckResult:
    """Report whether this host's clock is synchronized.

    Args:
        None

    Returns:
        CheckResult: As the module docstring describes.

    Raises:
        None
    """
    answer = run_command(QUESTION, timeout=ANSWER_S)
    said = answer.stdout.strip() if answer.returncode == 0 else ""
    if said == "NTPSynchronized=yes":
        return CheckResult(NAME, Status.OK, "the clock is synchronized")
    if said == "NTPSynchronized=no":
        why = "the clock is not synchronized, so poll times may be wrong; see `timedatectl status`"
        return CheckResult(NAME, Status.WARNING, why)
    why = UNREAD.get(answer.returncode, "timedatectl gave no answer")
    return CheckResult(NAME, Status.OK, f"not known: {why}")
