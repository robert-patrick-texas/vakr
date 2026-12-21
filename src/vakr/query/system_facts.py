"""The system group in a device's summary: what its SNMP agent says of itself (DISC-004, E.52).

``vakr status DEVICE``, ``vakr tui`` and the web device page's Summary show
the ``system`` set that discovery stored (E.46 #2): ``sysName``,
``sysDescr``, ``sysObjectID``, ``sysContact`` and ``sysLocation``. A
missing value is "—" with its reason (DISC-008); a device that discovery never
read says "not discovered yet".

Dependencies:
    vakr.domain.observed: The system group from the stored set.
    vakr.inventory.source.render: ``plain``, the ``?`` for a character that can't print.
    vakr.query.labels, views: The reasons in words, and readings.

Safety:
    Each value comes from the agent, so it is untrusted. The summary puts it
    on one line, shows each character that can't be printed as "?", and cuts
    it to ``SHOWN_CHARS``. The web page escapes it as text too.

Example:
    >>> summary_line("Cisco IOS XE Software" + chr(10) + "Technical Support")
    'Cisco IOS XE Software Technical Support'
    >>> summary_line("core-1" + chr(27) + "[2J")
    'core-1?[2J'
"""

from vakr.domain.hardware import SystemGroup
from vakr.domain.ids import DeviceId
from vakr.domain.object_sets import SYSTEM_SET
from vakr.domain.observed import system_group
from vakr.domain.set_values import MissingReason
from vakr.inventory.source.render import plain
from vakr.ports.metadata import MetadataUnitOfWork
from vakr.query.labels import REASON_WORDS
from vakr.query.views import Reading, missing

SHOWN_CHARS = 255
"""Characters of one system value in a summary: a DisplayString's 255 (RFC 2579; E.52)."""

NOT_DISCOVERED = "not discovered yet"
"""The reason of each value of a device that discovery never read."""

_LABELS = (("System name", "name"), ("System description", "descr"), ("Object ID", "object_id"),
           ("Contact", "contact"), ("Location", "location"))  # fmt: skip


def read_system(uow: MetadataUnitOfWork, device_id: DeviceId) -> SystemGroup | None:
    """Read a device's stored system group: one query.

    Args:
        uow: An open unit of work.
        device_id: The device.

    Returns:
        SystemGroup | None: The values with their reasons; ``None`` when never read.

    Raises:
        StorageError: If the metadata store cannot be read.
    """
    stored = uow.inventory_values.sets([device_id], (SYSTEM_SET,)).get(device_id, {})
    found = stored.get(SYSTEM_SET)
    return None if found is None else system_group(found)


def summary_line(text: str) -> str:
    """Make an agent's text safe and short for a summary line.

    Args:
        text: The stored value, up to 1,024 characters (E.46).

    Returns:
        str: One line, each character that can't be printed as "?", at most
        ``SHOWN_CHARS`` characters, the last of a cut one "…".

    Raises:
        None
    """
    line = plain(" ".join(text.split()))
    return line if len(line) <= SHOWN_CHARS else line[: SHOWN_CHARS - 1] + "…"


def system_facts(system: SystemGroup | None) -> tuple[tuple[str, Reading], ...]:
    """Return the system group as labelled readings, in a fixed order.

    Args:
        system: The stored values, or ``None`` when discovery never read them.

    Returns:
        tuple: ``(label, reading)`` pairs for the name, the description, the
        object ID, the contact and the location.

    Raises:
        None
    """
    if system is None:
        return tuple((label, missing(NOT_DISCOVERED)) for label, _ in _LABELS)
    facts = []
    for label, key in _LABELS:
        value: str | None = getattr(system, key)
        why = REASON_WORDS[system.reasons.get(key, MissingReason.NOT_FOUND)]
        text = summary_line(value or "")
        facts.append((label, Reading(text, text) if value else missing(why)))
    return tuple(facts)
