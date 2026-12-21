"""Current-state read models and freshness (STATE-001..004, TIME-005, Appendix E.3).

Current state is never just a status word. It says which observation it
came from, when that was, how old it is now, which collector saw it, what
quality flags it carried, and whether it is still fresh, so a dashboard can
never present a two-hour-old "up" as current (TIME-006). Each state belongs
to one collector; positions are kept apart (STATE-004).

"Latest valid" means the newest observation that is real evidence about the
target: observations flagged ``NOT_ATTEMPTED`` (the collector never polled)
are skipped, and ties on timestamp go to the larger observation UUID so
every backend picks the same one (DB-005).

This module is also the import point for the other read models:
``TimeWindow``, ``Metric``, ``Series`` and friends (``vakr.domain.series``),
``PageRequest`` and ``Page`` (``vakr.domain.paging``), and ``RollupBucket``
(``vakr.domain.rollups``) are re-exported here.

Dependencies:
    vakr.domain.observations: The evidence a state carries.
    vakr.domain.series, paging, rollups: Re-exported read models.

Safety:
    Read models hold UUIDs and values only; never backend row IDs (API-002).

The freshness rule (E.3, TIME-006) lives here, once: ``FreshnessRule``, with
``freshness.stale_multiplier`` and ``freshness.min_margin`` as its settings.
Every view, the E.2 status, and the collector health check judge with it.

Example:
    >>> from datetime import timedelta
    >>> FreshnessRule().threshold_s(60), FreshnessRule().judge(timedelta(seconds=151), 60)
    (150.0, <Freshness.STALE: 'stale'>)
"""

from dataclasses import dataclass
from datetime import datetime, timedelta

from vakr.domain.checks import require_enum, require_instance, require_int, require_uuid
from vakr.domain.enums import Freshness
from vakr.domain.errors import ValidationError
from vakr.domain.ids import CollectorId, DeviceId, InterfaceId
from vakr.domain.observations import (
    DevicePoll,
    IcmpObservation,
    InterfaceObservation,
    SnmpDeviceObservation,
)
from vakr.domain.paging import DEFAULT_PAGE_LIMIT, MAX_PAGE_LIMIT, Page, PageRequest
from vakr.domain.quality import Quality
from vakr.domain.rollups import ROLLUP_BUCKET_SECONDS, RollupBucket
from vakr.domain.series import (
    MAX_SERIES_POINTS,
    Metric,
    Series,
    SeriesPoint,
    SeriesResolution,
    TimeWindow,
)
from vakr.domain.timestamps import require_utc

__all__ = [
    "DEFAULT_EFFECTIVE_INTERVAL_S",
    "DEFAULT_FRESHNESS",
    "DEFAULT_PAGE_LIMIT",
    "MAX_PAGE_LIMIT",
    "MAX_SERIES_POINTS",
    "ROLLUP_BUCKET_SECONDS",
    "CurrentDeviceState",
    "CurrentInterfaceState",
    "FreshnessRule",
    "Metric",
    "Page",
    "PageRequest",
    "RollupBucket",
    "Series",
    "SeriesPoint",
    "SeriesResolution",
    "TimeWindow",
]

DEFAULT_EFFECTIVE_INTERVAL_S = 60
"""Interval assumed for freshness when no poll record says otherwise (E.3)."""


STALE_MULTIPLIER = 2.5
"""``freshness.stale_multiplier`` default (E.3)."""
STALE_MIN_MARGIN_S = 30.0
"""``freshness.min_margin`` default in seconds (E.3)."""


@dataclass(frozen=True, slots=True)
class FreshnessRule:
    """When an observation stops counting as current (E.3, TIME-005, TIME-006).

    Data is stale when its age exceeds ``max(multiplier x interval, interval +
    min_margin_s)``: 150 s at the 60 s default, so one late or missed poll
    passes and two do not. A negative age (a future timestamp) is never stale
    (E.17 #14).

    Attributes:
        multiplier: ``freshness.stale_multiplier``, 1 to 10.
        min_margin_s: ``freshness.min_margin`` in seconds, 0 to 600.
    """

    multiplier: float = STALE_MULTIPLIER
    min_margin_s: float = STALE_MIN_MARGIN_S

    def __post_init__(self) -> None:
        """Validate the rule.

        Args:
            None

        Returns:
            None

        Raises:
            ValidationError: If a setting is outside its range.
        """
        if not 1 <= self.multiplier <= 10:
            raise ValidationError("the stale multiplier must be 1 to 10", field="multiplier")
        if not 0 <= self.min_margin_s <= 600:
            raise ValidationError("the minimum margin must be 0 to 600 s", field="min_margin_s")

    def threshold_s(self, interval_s: float) -> float:
        """Return the age in seconds beyond which data is stale.

        Args:
            interval_s: Effective poll interval in seconds.

        Returns:
            float: ``max(multiplier x interval, interval + min_margin_s)``.

        Raises:
            ValueError: If the interval is not positive.
        """
        if interval_s <= 0:
            raise ValueError("interval_s must be positive")
        return max(self.multiplier * interval_s, interval_s + self.min_margin_s)

    def judge(self, age: timedelta, interval_s: float) -> Freshness:
        """Classify an observation's age as fresh or stale.

        Args:
            age: Time since the observation; negative when its clock ran ahead.
            interval_s: Effective poll interval in seconds.

        Returns:
            Freshness: ``STALE`` when ``age`` exceeds the threshold; an age
            exactly at it is still fresh.

        Raises:
            ValueError: If the interval is not positive.
        """
        stale = age.total_seconds() > self.threshold_s(interval_s)
        return Freshness.STALE if stale else Freshness.FRESH


DEFAULT_FRESHNESS = FreshnessRule()
"""E.3's rule with its defaults."""


def _require_state(observed_at: datetime, interval: int, quality: Quality) -> None:
    """Check the fields both current-state models share.

    Args:
        observed_at: Time of the newest evidence.
        interval: Effective interval used for freshness.
        quality: Quality of the evidence.

    Returns:
        None

    Raises:
        ValidationError: If a field breaks its rule.
    """
    require_utc(observed_at, "observed_at")
    require_int(interval, "effective_interval_s", minimum=1)
    require_enum(quality, Quality, "quality")


@dataclass(frozen=True, slots=True)
class CurrentDeviceState:
    """A device's latest valid evidence from one collector (STATE-003).

    Attributes:
        device_id: The device.
        collector_id: The collector whose evidence this is.
        observed_at: Time of the newest valid ICMP or SNMP observation.
        age: ``now - observed_at`` at query time (negative if clocks disagree); the
            query layer judges its freshness with ``FreshnessRule`` (E.3, TIME-005).
        effective_interval_s: Interval used for freshness (from ``poll``, else 60).
        quality: Union of the quality of ``icmp`` and ``snmp``.
        icmp: Latest valid ICMP observation, if any.
        snmp: Latest valid SNMP device observation, if any.
        poll: Latest poll record of any outcome, if any; shows not-attempted polls.
    """

    device_id: DeviceId
    collector_id: CollectorId
    observed_at: datetime
    age: timedelta
    effective_interval_s: int
    quality: Quality
    icmp: IcmpObservation | None
    snmp: SnmpDeviceObservation | None
    poll: DevicePoll | None

    def __post_init__(self) -> None:
        """Validate the state.

        Args:
            None

        Returns:
            None

        Raises:
            ValidationError: If a field breaks its rule or there is no evidence.
        """
        require_uuid(self.device_id, "device_id")
        require_uuid(self.collector_id, "collector_id")
        _require_state(self.observed_at, self.effective_interval_s, self.quality)
        require_instance(self.icmp, IcmpObservation, "icmp", optional=True)
        require_instance(self.snmp, SnmpDeviceObservation, "snmp", optional=True)
        require_instance(self.poll, DevicePoll, "poll", optional=True)
        if self.icmp is None and self.snmp is None:
            raise ValidationError("a device state needs ICMP or SNMP evidence", field="icmp")


@dataclass(frozen=True, slots=True)
class CurrentInterfaceState:
    """An interface's latest valid sample from one collector (STATE-003).

    Attributes:
        interface_id: The interface.
        device_id: Its device.
        collector_id: The collector whose evidence this is.
        observed_at: Time of the sample.
        age: ``now - observed_at`` at query time; judged with ``FreshnessRule``.
        effective_interval_s: Interval used for freshness (from the sample's poll, else 60).
        quality: Quality of the sample.
        observation: The sample itself.
    """

    interface_id: InterfaceId
    device_id: DeviceId
    collector_id: CollectorId
    observed_at: datetime
    age: timedelta
    effective_interval_s: int
    quality: Quality
    observation: InterfaceObservation

    def __post_init__(self) -> None:
        """Validate the state.

        Args:
            None

        Returns:
            None

        Raises:
            ValidationError: If a field breaks its rule.
        """
        for name in ("interface_id", "device_id", "collector_id"):
            require_uuid(getattr(self, name), name)
        _require_state(self.observed_at, self.effective_interval_s, self.quality)
        require_instance(self.observation, InterfaceObservation, "observation")
