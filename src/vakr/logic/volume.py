"""Octets that a counter grew by, and the time they were counted over (E.60 #13, #14, RATE-006).

A rate alone says nothing of a volume: it needs the time over which the counter
grew. ``Tally`` adds up one direction of an interface, sample by sample. A
sample counts only if it has a rate, for then the collector compared it with the
sample before it (9.7): a first sample, a reset or a restart adds neither octets
nor time. The octets are the difference of the two stored counters, so they are
exact. Where the sample before is not at hand, the rate and its time give them
back, to about one part in a hundred million.

Dependencies:
    None beyond the standard library.

Safety:
    Pure. Nothing measured gives no octets and no time, never 0 octets over an hour.

Example:
    >>> t = Tally()
    >>> t.sample(1_000, None, None, 1 << 64)
    >>> t.sample(4_000, 400.0, 60_000_000, 1 << 64)
    >>> t.octets, t.measured_us
    (3000, 60000000)
"""

from dataclasses import dataclass

WIDE, NARROW = 1 << 64, 1 << 32
"""Where a 64-bit and a 32-bit counter start again at 0."""
_US = 1_000_000
_NEAR = 1e-6
"""How far a stored rate may be from the counters it came from: the time is stored in whole
microseconds. A larger difference means that another sample stood between the two."""


@dataclass(slots=True)
class Tally:
    """The octets of one direction, added up in time order.

    Attributes:
        octets: What the counter grew by.
        measured_us: The time that the octets were counted over.
        before: The counter of the last sample that had one.
    """

    octets: int = 0
    measured_us: int = 0
    before: int | None = None

    def sample(self, counter: int | None, rate_bps: float | None, elapsed_us: int | None,
               modulus: int, *, counts: bool = True) -> None:  # fmt: skip
        """Add one sample.

        Args:
            counter: The raw octet counter, if it was read.
            rate_bps: The sample's rate; ``None`` after a reset or for a first sample.
            elapsed_us: The time since the sample that the rate compares it with.
            modulus: ``WIDE`` or ``NARROW``.
            counts: False for a sample before the window: only its counter is remembered.

        Returns:
            None

        Raises:
            None
        """
        before = self.before
        if counter is not None:
            self.before = counter
        if not counts or rate_bps is None or elapsed_us is None:
            return
        about = rate_bps * elapsed_us / (8 * _US)
        grown = round(about)
        if counter is not None and before is not None:
            exact = (counter - before) % modulus
            if abs(exact - about) <= 1 + about * _NEAR:
                grown = exact
        self.octets += grown
        self.measured_us += elapsed_us

    def bucket(self, mean_bps: float | None, valid: int, expected: int, inside_us: int) -> None:
        """Add a rollup bucket, over the share of it that was measured.

        Args:
            mean_bps: The mean of the rates; ``None`` without one.
            valid: Samples that had a rate.
            expected: Samples that the schedule meant.
            inside_us: How much of the bucket lies in the window.

        Returns:
            None

        Raises:
            None
        """
        if mean_bps is None or valid <= 0 or inside_us <= 0:
            return
        measured = round(inside_us * min(1.0, valid / max(expected, 1)))
        self.octets += round(mean_bps * measured / (8 * _US))
        self.measured_us += measured
