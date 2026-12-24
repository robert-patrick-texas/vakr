"""Port for traffic volume: octets counted, and the time they were counted over (E.60 #13, #14).

Semantics every backend reproduces:

- **Native samples.** A sample with a rate was compared with the sample before
  it. Its octets are the difference of the two counters, and its time is the time
  between them (``logic.volume``). A sample without a rate (a first sample, a
  reset, a restart) adds neither octets nor time. A sample belongs to the window
  that its time lies in; the counter before the first one is looked for within
  ``LOOK_BACK``.
- **Rollups.** Before the native horizon, a 15-minute bucket adds its mean rate
  over the share of the bucket whose samples had a rate, and no more.
- **Two directions apart.** A counter that is missing in one direction leaves the
  other one as it is.

Dependencies:
    vakr.domain: IDs and windows.

Safety:
    Bounded by the interfaces and the window that the caller names.

Example:
    >>> SideCount(0, 0).seconds
    0.0
"""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Protocol

from vakr.domain.ids import CollectorId, InterfaceId
from vakr.domain.series import TimeWindow
from vakr.ports.telemetry import TelemetryBackend

LOOK_BACK = timedelta(hours=1)
"""How far before a window the counter of an earlier sample is looked for (E.60 #13)."""


@dataclass(frozen=True, slots=True)
class SideCount:
    """What was counted in one direction.

    Attributes:
        octets: The octets.
        measured_us: The time that they were counted over; 0 when nothing was measured.
    """

    octets: int
    measured_us: int

    @property
    def seconds(self) -> float:
        """The measured time in seconds.

        Args:
            None

        Returns:
            float: Seconds.

        Raises:
            None
        """
        return self.measured_us / 1_000_000


@dataclass(frozen=True, slots=True)
class VolumeCount:
    """What one collector counted of one interface.

    Attributes:
        inbound: Octets in.
        outbound: Octets out.
    """

    inbound: SideCount
    outbound: SideCount


class VolumeQuery(Protocol):
    """Octets of several interfaces over a window."""

    def volumes(
        self, collector_id: CollectorId, interfaces: Sequence[InterfaceId], window: TimeWindow
    ) -> dict[InterfaceId, VolumeCount]:
        """Count the octets of each interface.

        Args:
            collector_id: The collector.
            interfaces: The interfaces.
            window: The window.

        Returns:
            dict[InterfaceId, VolumeCount]: Every interface asked for; zero time where
            nothing was measured.

        Raises:
            StorageError: If the store cannot be read.
        """
        ...

    def exact_from(self) -> datetime | None:
        """Return where single samples begin.

        Args:
            None

        Returns:
            datetime | None: The native horizon; ``None`` when nothing expired yet.

        Raises:
            StorageError: If the store cannot be read.
        """
        ...


class VolumeBackend(TelemetryBackend, Protocol):
    """A telemetry backend that also counts volume."""

    @property
    def volumes(self) -> VolumeQuery:
        """The volume reads.

        Args:
            None

        Returns:
            VolumeQuery: The port.

        Raises:
            None
        """
        ...
