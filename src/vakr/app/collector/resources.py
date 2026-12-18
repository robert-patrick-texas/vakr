"""The collector's and the host's CPU and memory, read from ``/proc`` (OBS-001, E.45 #37).

Each health report carries the kernel boot ID, the collector's CPU in
percent of one processor and the host's in percent of all its processors,
both over the report's period, and the collector's resident memory beside
the host's memory in use and in all. The Health page draws them, so an
operator can tell a busy collector from a busy host.

A CPU share needs two readings, so the first report after a start has
none. A file that is missing or cut short, or a counter that went back,
gives no value for that period: missing, never zero (invariant 1).

Dependencies:
    pathlib, uuid: Files and the boot ID.
    vakr.metrics.process: The collector's own CPU time and resident memory, as
        its ``/metrics`` reads them.

Safety:
    Reads counters only: never another process's command line or environment.
    Every read is a small file; the caller runs ``sample`` in a worker thread.

Example:
    >>> from pathlib import Path
    >>> ResourceSampler("", Path("/nonexistent")).sample(0.0) == Measures()
    True
"""

from dataclasses import dataclass
from pathlib import Path
from uuid import UUID

from vakr.metrics.process import process_stats

_PROC = Path("/proc")


@dataclass(frozen=True, slots=True)
class Measures:
    """The resource measures of one health report; ``None`` where unread.

    Attributes:
        boot_id: The kernel boot.
        process_cpu_pct: The collector's CPU, percent of one processor.
        host_cpu_pct: The host's CPU, percent of all its processors.
        process_rss_bytes: The collector's resident memory.
        host_memory_used_bytes: The host's memory in use (total less available).
        host_memory_total_bytes: The host's memory.
    """

    boot_id: UUID | None = None
    process_cpu_pct: float | None = None
    host_cpu_pct: float | None = None
    process_rss_bytes: int | None = None
    host_memory_used_bytes: int | None = None
    host_memory_total_bytes: int | None = None


def parse_boot_id(text: str) -> UUID | None:
    """Read the kernel's boot ID.

    Args:
        text: The content of ``/proc/sys/kernel/random/boot_id``, or ``""``.

    Returns:
        UUID | None: The ID, or ``None`` when empty or not a UUID.

    Raises:
        None
    """
    try:
        return UUID(text.strip())
    except ValueError:
        return None


def _read(path: Path) -> str | None:
    """Read a small text file.

    Args:
        path: The file.

    Returns:
        str | None: Its text, or ``None`` when it cannot be read.

    Raises:
        None
    """
    try:
        return path.read_text(encoding="ascii", errors="replace")
    except OSError:
        return None


def host_ticks(root: Path) -> tuple[int, int] | None:
    """Return the host's busy and total CPU time over all processors, in clock ticks.

    Args:
        root: ``/proc`` or a test directory.

    Returns:
        tuple[int, int] | None: ``(busy, total)``; idle and I/O wait are not busy.

    Raises:
        None
    """
    line = next((x for x in (_read(root / "stat") or "").splitlines() if x.startswith("cpu ")), "")
    try:
        # user nice system idle iowait irq softirq steal; guest time is inside user already.
        ticks = [int(x) for x in line.split()[1:9]]
    except ValueError:
        return None
    if len(ticks) < 5:
        return None
    total = sum(ticks)
    return total - ticks[3] - ticks[4], total


def host_memory(root: Path) -> tuple[int, int] | None:
    """Return the host's memory in use and in all.

    Args:
        root: ``/proc`` or a test directory.

    Returns:
        tuple[int, int] | None: ``(used, total)`` bytes, or ``None`` when unread.

    Raises:
        None
    """
    found: dict[str, int] = {}
    for line in (_read(root / "meminfo") or "").splitlines():
        name, _, rest = line.partition(":")
        if name in {"MemTotal", "MemAvailable"} and rest.split()[:1]:
            try:
                found[name] = int(rest.split()[0]) * 1024
            except ValueError:
                return None
    total, available = found.get("MemTotal"), found.get("MemAvailable")
    if total is None or available is None or not 0 <= available <= total:
        return None
    return total - available, total


def _pct(part: float, whole: float) -> float | None:
    """Return a share in percent, or ``None`` when a counter went back or no time passed.

    Args:
        part: The change of the measured counter.
        whole: The change of what it is measured against.

    Returns:
        float | None: Percent, to two decimals.

    Raises:
        None
    """
    if part < 0 or whole <= 0:
        return None
    return round(100.0 * part / whole, 2)


class ResourceSampler:
    """Reads the measures once a health period; keeps the last CPU counters."""

    def __init__(self, boot_id: str = "", root: Path = _PROC) -> None:
        """Start with no earlier reading.

        Args:
            boot_id: The boot ID the collector read at its start.
            root: ``/proc``, or a test directory.

        Returns:
            None

        Raises:
            None
        """
        self._boot, self._root = parse_boot_id(boot_id), root
        self._last: tuple[float, float | None, tuple[int, int] | None] | None = None

    def sample(self, monotonic: float) -> Measures:
        """Read the measures; the CPU shares cover the time since the last call.

        Args:
            monotonic: The monotonic clock now, in seconds.

        Returns:
            Measures: The readings; each is ``None`` when it cannot be read.

        Raises:
            None
        """
        mine, host = process_stats(self._root / "self", self._root), host_ticks(self._root)
        cpu = host_cpu = None
        if self._last is not None:
            then, old_cpu, old_host = self._last
            if mine.cpu_s is not None and old_cpu is not None:
                cpu = _pct(mine.cpu_s - old_cpu, monotonic - then)
            if host is not None and old_host is not None:
                host_cpu = _pct(host[0] - old_host[0], host[1] - old_host[1])
                host_cpu = None if host_cpu is None or host_cpu > 100.0 else host_cpu
        self._last = (monotonic, mine.cpu_s, host)
        memory = host_memory(self._root)
        return Measures(self._boot, cpu, host_cpu, mine.rss_bytes,
                        *(memory if memory is not None else (None, None)))  # fmt: skip
