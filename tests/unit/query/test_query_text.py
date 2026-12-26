"""Operator formats and words: rates, ages, uptimes, times, quality flags (18.3, TIME-004).

Dependencies:
    pytest; vakr.query.text, vakr.query.labels.

Example:
    $ uv run pytest tests/unit/query/test_query_text.py
"""

from datetime import UTC, datetime, timedelta, timezone

import pytest

from vakr.config.loader import EffectiveConfig
from vakr.domain.enums import IfAdminStatus, IfOperStatus
from vakr.domain.quality import Quality
from vakr.paths import InstallPaths
from vakr.query.labels import QUALITY_WORDS, if_state_text, quality_words
from vakr.query.settings import QuerySettings, refresh_from_config, settings_from_config
from vakr.query.text import (
    age_text,
    bits_per_second,
    display_zone,
    local_time,
    milliseconds,
    packets_per_second,
    percent,
    utc_iso,
)


@pytest.mark.parametrize(
    ("bps", "text"),
    [(0, "0 b/s"), (950, "950 b/s"), (999.4, "999 b/s"), (999.6, "1.00 kb/s"),
     (12_340, "12.3 kb/s"), (9_996_000, "10.0 Mb/s"), (99_972_000, "100 Mb/s"),
     (123_456_789, "123 Mb/s"), (10e9, "10.0 Gb/s"), (4e12, "4.00 Tb/s"),
     (5e15, "5000 Tb/s")],
)  # fmt: skip
def test_bit_rates_use_si_prefixes(bps: float, text: str) -> None:
    """A measured zero prints as zero; missing values never reach the formatter.

    Args:
        bps: Bits per second.
        text: Expected text.

    Returns:
        None

    Raises:
        None
    """
    assert bits_per_second(bps) == text


@pytest.mark.parametrize(
    ("seconds", "text"),
    [(0, "0 s"), (119.9, "119 s"), (120, "2 min"), (3599, "59 min"), (3600, "1 h"),
     (7500, "2 h 5 min"), (86_400, "1 d"), (90_000, "1 d 1 h"), (-5, "5 s ahead")],
)  # fmt: skip
def test_ages_are_coarse_and_future_times_are_shown(seconds: float, text: str) -> None:
    """E.17 #14: a future timestamp is shown as ahead, not hidden.

    Args:
        seconds: Age.
        text: Expected text.

    Returns:
        None

    Raises:
        None
    """
    assert age_text(seconds) == text


def test_a_rate_above_zero_never_reads_as_zero() -> None:
    """12.5, TUI-005, E.54 #5: a rate that rounds to 0 says "under 1"; only a measured zero is 0.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    assert packets_per_second(0) == "0 pps"
    assert packets_per_second(0.17) == "under 1 pps"
    assert packets_per_second(0.6) == "1 pps"
    assert bits_per_second(0.4) == "under 1 b/s"


@pytest.mark.parametrize(
    ("share", "text"),
    [(0, "0.0%"), (0.00097, "under 0.1%"), (0.04, "under 0.1%"), (0.0999, "under 0.1%"),
     (0.1, "0.1%"), (0.96, "1.0%"), (37.25, "37.2%"), (263.21, "263.2%")],
)  # fmt: skip
def test_e73_1_a_share_above_zero_never_reads_as_zero(share: float, text: str) -> None:
    """E.73 #1, RATE-008: 97 kb/s of 10 Gb/s is "under 0.1%"; "0.0%" is a measured zero.

    Args:
        share: Percent.
        text: Expected text.

    Returns:
        None

    Raises:
        None
    """
    assert percent(share) == text


def test_small_formats() -> None:
    """Milliseconds, packets, interface states, and UTC timestamps (TIME-004).

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    assert [milliseconds(v) for v in (900, 45_600, 812_000)] == ["0.90 ms", "45.6 ms", "812 ms"]
    assert [milliseconds(v) for v in (9_996, 99_960)] == ["10.0 ms", "100 ms"]
    assert packets_per_second(1_200) == "1.20 kpps"
    assert if_state_text(IfAdminStatus.UP, IfOperStatus.LOWER_LAYER_DOWN) == "up/lower-layer-down"
    assert if_state_text(None, None) == "?/?"
    when = datetime(2026, 10, 20, 14, 3, 22, tzinfo=timezone(timedelta(hours=-5)))
    assert utc_iso(when) == "2026-10-20T19:03:22Z"
    assert utc_iso(None) is None


def test_display_zone_follows_time_timezone() -> None:
    """TIME-002/003, TIME-T11: an IANA zone, else the default zone; never the host's.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    when = datetime(2026, 10, 20, 19, 0, tzinfo=UTC)
    assert local_time(when, display_zone("America/Chicago")) == "2026-10-20 14:00:00 CDT"
    assert local_time(when, display_zone("Not/AZone")) == "2026-10-20 15:00:00 EDT"
    assert local_time(when, display_zone("")) == "2026-10-20 15:00:00 EDT"
    assert local_time(when, display_zone("localtime")) == "2026-10-20 15:00:00 EDT"  # ADR-039


def test_every_quality_flag_has_words() -> None:
    """18.3: each flag an observation can carry is explained in operator language.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    named = {flag for flag in Quality if flag is not Quality.NONE}
    assert named == set(QUALITY_WORDS)
    assert quality_words(Quality.RETRIED | Quality.PARTIAL_RESPONSE) == (
        "SNMP reply was partial",
        "SNMP needed retries",
    )


def test_settings_come_from_configuration() -> None:
    """E.25, E.1, E.29: defaults, then operator values.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    defaults = settings_from_config(EffectiveConfig({}))
    assert defaults == QuerySettings(spool=defaults.spool)
    assert defaults.spool is not None  # E.50
    assert defaults.spool.root == InstallPaths.from_environment().state_dir / "spool"
    assert refresh_from_config(EffectiveConfig({})) == 10.0
    custom = EffectiveConfig(
        {
            "polling": {"default_interval": "2m", "reachability_strategy": "snmp_only"},
            "icmp": {"impaired_rtt_ms": 150.0},
            "time": {"timezone": "Europe/Berlin"},
            "tui": {"refresh_interval": "30s"},
        }
    )
    s = settings_from_config(custom)
    assert (s.default_interval_s, s.strategy.value, s.timezone) == (
        120,
        "snmp_only",
        "Europe/Berlin",
    )
    assert s.icmp_policy.impaired_rtt_ms == 150.0
    assert refresh_from_config(custom) == 30.0
