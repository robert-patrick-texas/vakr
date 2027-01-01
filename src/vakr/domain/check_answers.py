"""What a check on demand found at each collector: one ping and one SNMP read (MPOS-011, ADR-042).

``vakr.domain.operations.Operation`` of the kind ``check`` carries one
``CheckAnswer`` for each collector that was asked. An answer says what was
measured, or why there is none. It never says that a device is down: a
collector that could not be asked has ``error`` and no ping and no SNMP.

Dependencies:
    vakr.domain.checks, timestamps: Shared invariant checks.
    vakr.domain.object_sets: The longest text that vakr keeps of a device.

Safety:
    An answer may come from the other node, so every text and number has a
    limit. ``error`` holds operator words; no field holds a secret.

Example:
    >>> PingAnswer(1, rtt_us=850).error is None, PingAnswer(3, error="no answer").rtt_us
    (True, None)
"""

from dataclasses import dataclass
from datetime import datetime

from vakr.domain.checks import require_instance, require_int, require_text, require_uuid
from vakr.domain.errors import ValidationError
from vakr.domain.ids import CollectorId
from vakr.domain.object_sets import MAX_VALUE_CHARS
from vakr.domain.operation_results import MAX_ERROR_LENGTH
from vakr.domain.timestamps import require_utc

MAX_PINGS = 3
"""Pings of one check: one, and up to two more when the first gets no answer."""
_MAX_RTT_US = 60_000_000
_MAX_TICKS = 2**32 - 1


def _require_outcome(rtt_us: int | None, error: str | None, what: str) -> None:
    """Require a time or a reason, and never both.

    Args:
        rtt_us: The time of the answer in microseconds.
        error: Why there is none.
        what: ``ping`` or ``snmp``, for the message.

    Returns:
        None

    Raises:
        ValidationError: If both or neither are there, or one is out of bounds.
    """
    require_int(rtt_us, f"{what}.rtt_us", minimum=0, maximum=_MAX_RTT_US, optional=True)
    if (rtt_us is None) == (error is None):
        raise ValidationError(f"{what} needs a time or an error, not both", field=what)
    _require_error(error, f"{what}.error")


def _require_error(error: str | None, field: str) -> None:
    """Require a reason of 1 to ``MAX_ERROR_LENGTH`` characters, if there is one.

    Args:
        error: The reason.
        field: Field name for the message.

    Returns:
        None

    Raises:
        ValidationError: If it is empty, too long, or no text.
    """
    if error is None:
        return
    require_text(error, field)
    if not 0 < len(error) <= MAX_ERROR_LENGTH:
        raise ValidationError(f"{field} must be 1 to {MAX_ERROR_LENGTH} characters", field=field)


@dataclass(frozen=True, slots=True)
class PingAnswer:
    """The ping of a check.

    Attributes:
        sent: Pings sent, 0 when vakr may not ping the address.
        rtt_us: The time of the first answer in microseconds.
        error: Why there is no answer, in operator words.
    """

    sent: int
    rtt_us: int | None = None
    error: str | None = None

    def __post_init__(self) -> None:
        """Validate the ping.

        Args:
            None

        Returns:
            None

        Raises:
            ValidationError: If a field breaks its rule.
        """
        require_int(self.sent, "ping.sent", minimum=0, maximum=MAX_PINGS)
        _require_outcome(self.rtt_us, self.error, "ping")
        if self.rtt_us is not None and self.sent == 0:
            raise ValidationError("a ping that was not sent has no time", field="ping.sent")


@dataclass(frozen=True, slots=True)
class SnmpAnswer:
    """The SNMP read of a check: one request for what the device says of itself.

    Attributes:
        rtt_us: The time of the answer in microseconds.
        error: Why there is no answer, such as a wrong passphrase.
        name: ``sysName``.
        description: ``sysDescr``.
        uptime_ticks: ``sysUpTime`` in hundredths of a second.
        object_id: ``sysObjectID``, which has the maker's number.
    """

    rtt_us: int | None = None
    error: str | None = None
    name: str | None = None
    description: str | None = None
    uptime_ticks: int | None = None
    object_id: str | None = None

    def __post_init__(self) -> None:
        """Validate the read.

        Args:
            None

        Returns:
            None

        Raises:
            ValidationError: If a field breaks its rule, or a read without an answer has values.
        """
        _require_outcome(self.rtt_us, self.error, "snmp")
        require_int(self.uptime_ticks, "snmp.uptime_ticks", minimum=0, maximum=_MAX_TICKS,
                    optional=True)  # fmt: skip
        for field in ("name", "description", "object_id"):
            text = getattr(self, field)
            if text is None:
                continue
            require_text(text, f"snmp.{field}")
            if len(text) > MAX_VALUE_CHARS:
                raise ValidationError(f"snmp.{field} holds at most {MAX_VALUE_CHARS} characters",
                                      field=f"snmp.{field}")  # fmt: skip
        values = (self.name, self.description, self.uptime_ticks, self.object_id)
        if self.error is not None and any(v is not None for v in values):
            raise ValidationError("a read without an answer has no values", field="snmp")


@dataclass(frozen=True, slots=True)
class CheckAnswer:
    """What one collector found, or why it found nothing.

    Attributes:
        collector_id: The collector.
        asked_at: When it was asked (UTC).
        ping: Its ping.
        snmp: Its SNMP read.
        error: Why the collector itself gave no answer, such as the other node that can't be
            reached. It says nothing of the device.
    """

    collector_id: CollectorId
    asked_at: datetime
    ping: PingAnswer | None = None
    snmp: SnmpAnswer | None = None
    error: str | None = None

    def __post_init__(self) -> None:
        """Validate the answer.

        Args:
            None

        Returns:
            None

        Raises:
            ValidationError: If a field breaks its rule, or it has neither both halves nor an
                error.
        """
        require_uuid(self.collector_id, "collector_id")
        require_utc(self.asked_at, "asked_at")
        require_instance(self.ping, PingAnswer, "ping", optional=True)
        require_instance(self.snmp, SnmpAnswer, "snmp", optional=True)
        _require_error(self.error, "error")
        missing = self.error is not None
        if (self.ping is None) != missing or (self.snmp is None) != missing:
            raise ValidationError("a collector gives a ping and an SNMP read, or an error",
                                  field="error")  # fmt: skip
