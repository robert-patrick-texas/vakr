"""What an order by traffic or by use reads of a sample: its two rates, and if it is sound (E.66).

A list in such an order compares the newest sample of every port in scope and shows a page of
them. Decoding a whole sample checks each of its fields, which cost most of the time of the
list. Here SQLite makes the same checks while it reads the two rates. A sample that does not
pass is decoded in full, so a damaged one gives its reason as before (invariant 2).

Dependencies:
    vakr.adapters.sqlite.telemetry.layout, vocab: The columns, and the pinned codes.
    vakr.domain: The largest values, and the flags that rule out a rate.

Safety:
    Builds fixed SQL from this module's own column names; no value of a caller is in it. Each
    check mirrors one of ``decode_interface`` or ``InterfaceObservation``: change them together.
    A rate of -0.0 alone passes here and not there: SQLite takes it for 0.0, and vakr cannot
    write one.

Example:
    >>> rates_list("obs_iface_hot", ()).startswith("series_key, in_bps, out_bps, (")
    True
"""

import sys
from collections.abc import Collection
from datetime import UTC, datetime

from vakr.adapters.sqlite.telemetry.layout import DISCARD_COLUMNS
from vakr.adapters.sqlite.telemetry.vocab import CODES
from vakr.domain.enums import BaselineState, CounterFamily, IfAdminStatus, IfOperStatus
from vakr.domain.interfaces import MAX_IF_INDEX
from vakr.domain.quality import BASELINE_INVALIDATING
from vakr.domain.timestamps import to_epoch_us

_I64 = (-(1 << 63), (1 << 63) - 1)
_U32 = (0, (1 << 32) - 1)
_PACKETS = ("in_octets", "out_octets", "in_packets", "out_packets")
_COUNTERS = ("in_errors", "out_errors", "in_discards", "out_discards")
_DELTAS = ("in_error_delta", "out_error_delta", "in_discard_delta", "out_discard_delta")
_RATES = (
    "in_bps", "out_bps", "in_pps", "out_pps", "in_error_rate", "out_error_rate",
    "in_discard_rate", "out_discard_rate",
)  # fmt: skip
_BOUNDS = {
    "ts_us": (0, to_epoch_us(datetime.max.replace(tzinfo=UTC))),
    "ifindex_observed": (1, MAX_IF_INDEX),
    "baseline_state": (1, len(CODES[BaselineState])),
    "quality_flags": _I64,
}
"""Whole numbers that every sample has."""
_OPTIONAL = {
    "admin_status": (min(IfAdminStatus), max(IfAdminStatus)),
    "oper_status": (min(IfOperStatus), max(IfOperStatus)),
    "counter_family": (1, len(CODES[CounterFamily])),
    "sample_elapsed_us": (1, _I64[1]),
    "counter_discontinuity_ticks": _U32,
} | dict.fromkeys((*_PACKETS, *_COUNTERS, *_DELTAS), _I64)
"""Whole numbers that a sample may lack. A counter is stored in 64 bits with a sign (E.21)."""


def rates_list(table: str, narrow: Collection[str]) -> str:
    """Return what to select of a sample: its series key, its two rates, and if it is sound.

    Args:
        table: The staging table of ``obs_iface``, or one of its day partitions.
        narrow: Its partitions without ``DISCARD_COLUMNS`` (``discards.narrow_tables``).

    Returns:
        str: Four columns; the last is 1 for a sample that decodes, else 0.

    Raises:
        None
    """
    lacks = DISCARD_COLUMNS if table in narrow else ()
    optional = {c: span for c, span in _OPTIONAL.items() if c not in lacks}
    rates = [c for c in _RATES if c not in lacks]
    derived = ", ".join([*rates, *(c for c in _DELTAS if c not in lacks)])
    checks = [f"typeof({c}) = 'blob' AND length({c}) = 16"
              for c in ("observation_uuid", "poll_uuid")]  # fmt: skip
    checks += [_whole(c, span) for c, span in _BOUNDS.items()]
    checks += [f"({c} IS NULL OR {_whole(c, span)})" for c, span in optional.items()]
    # Text and blobs sort above every number, so the upper bound refuses them too.
    checks += [f"({c} IS NULL OR {c} BETWEEN 0.0 AND {sys.float_info.max!r})" for c in rates]
    legacy = CODES[CounterFamily][CounterFamily.LEGACY32.value]
    checks += [f"(counter_family IS NOT {legacy} OR {c} IS NULL OR {c} BETWEEN 0 AND {_U32[1]})"
               for c in _PACKETS]  # fmt: skip
    valid = CODES[BaselineState][BaselineState.VALID.value]
    checks += [
        f"CASE baseline_state WHEN {valid} THEN quality_flags & {int(BASELINE_INVALIDATING)} = 0 "
        f"ELSE coalesce({derived}) IS NULL END",
        # The ports asked for are of known devices, so a sample of the same one names no lost key.
        "device_key IS (SELECT device_key FROM dict_interface WHERE interface_key = series_key)",
    ]
    return f"series_key, in_bps, out_bps, ({' AND '.join(checks)})"


def _whole(column: str, span: tuple[int, int]) -> str:
    """Return the check that a column holds a whole number within bounds.

    Args:
        column: The column.
        span: The smallest and the largest value.

    Returns:
        str: SQL; it is 0, not ``NULL``, for a missing value.

    Raises:
        None
    """
    if span == _I64:
        return f"typeof({column}) = 'integer'"
    return f"typeof({column}) = 'integer' AND {column} BETWEEN {span[0]} AND {span[1]}"
