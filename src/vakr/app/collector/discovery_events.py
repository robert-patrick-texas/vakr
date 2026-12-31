"""What the log and the Health page say of a device's discoveries (DISC-008, OBS-002, E.75).

``announce`` logs a change of state once: a discovery got no result and works
again, or came back incomplete and is complete again. A daily discovery that
stops early keeps the stored values of what did not arrive, so without a word
new ports and new descriptions would be missed in silence.

Incomplete means that a table was not read to its end (``incomplete_tables``).
A missing address prefix or a missing system value is normal and says nothing.
Each incomplete discovery also renews the device's row in the recent problems,
which holds it for 24 hours. The collector stays healthy: it is the device's
trouble (E.44). A discovery stopped by the collector's own socket or credential
has a log line and no such row, and so has a device in maintenance.

Dependencies:
    logging: The four events, under the name of the discovery runner.
    vakr.app.collector: The outcome kept for each device, and the attempt.

Safety:
    Names of devices, tables and columns, and operator messages; never a
    secret. A device has eight columns in its largest table.

Example:
    >>> from vakr.discovery.model import SubtableResult, SubtableStatus
    >>> tables_text([SubtableResult("ifXTable", SubtableStatus.PARTIAL, 9, ("ifAlias",))])
    'ifXTable (ifAlias)'
"""

import logging
from collections.abc import Callable, Iterable

from vakr.app.collector.discovery_attempt import FAILED, OK, Attempt
from vakr.app.collector.discovery_due import Outcome
from vakr.discovery.model import SubtableResult
from vakr.scheduler.targets import PollTarget

_LOG = logging.getLogger("vakr.app.collector.discovery")

type DeviceFault = Callable[[str, str], None]
"""Takes a problem's kind and the device's name, as ``FaultTally.device_fault`` does."""


def tables_text(tables: Iterable[SubtableResult]) -> str:
    """Name tables, and the columns of each that did not arrive in full.

    Args:
        tables: The tables.

    Returns:
        str: Such as ``ifXTable (ifAlias), ipAddressTable (ipAddressPrefix)``.

    Raises:
        None
    """
    return ", ".join(f"{t.name} ({', '.join(t.failed_columns)})" if t.failed_columns else t.name
                     for t in tables)  # fmt: skip


def announce(
    outcome: Outcome, target: PollTarget, done: Attempt, retry_max_s: float,
    device_fault: DeviceFault | None,
) -> None:  # fmt: skip
    """Log what changed since the device's last discovery, before it is counted.

    Args:
        outcome: What is known of the device's discoveries; its ``incomplete`` is updated.
        target: The device.
        done: How this discovery ended.
        retry_max_s: The longest wait between two tries, for the text.
        device_fault: Puts a row in the recent problems, or ``None``.

    Returns:
        None

    Raises:
        None
    """
    name = target.device.name
    if done.status == FAILED and not outcome.failures:
        _LOG.warning("discovery of %s got no result: %s; retrying with backoff up to %g s",
                     name, done.why, retry_max_s,
                     extra={"event_id": "discovery.no_result"})  # fmt: skip
    if done.status != OK:
        return
    if outcome.failures:
        _LOG.info("discovery of %s works again", name, extra={"event_id": "discovery.recovered"})
    tables = () if done.found is None else done.found.incomplete_tables
    before, outcome.incomplete = outcome.incomplete, tables_text(tables)
    if before and not tables:
        _LOG.info("discovery of %s is complete again", name,
                  extra={"event_id": "discovery.complete_again"})  # fmt: skip
    elif outcome.incomplete != before:
        why = next((f": {t.error.message}" for t in tables if t.error), "")
        _LOG.warning("discovery of %s is incomplete, in %s%s; vakr keeps the values it had, and "
                     "may miss new ports and new descriptions", name, outcome.incomplete, why,
                     extra={"event_id": "discovery.incomplete"})  # fmt: skip
    ours = any(t.error is not None and t.error.collector_side for t in tables)  # invariant 2
    if tables and not ours and not target.maintenance and device_fault is not None:
        device_fault(f"discovery incomplete ({', '.join(t.name for t in tables)})", name)
