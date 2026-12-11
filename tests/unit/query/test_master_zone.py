"""The master time zone: one zone for every person and view, named wherever a time is shown.

Covers TIME-002 and TIME-003 as ADR-039 decides them. TIME-T01: the zone
comes from ``time.timezone`` alone, ``America/New_York`` by default, and
never from the host. TIME-T04: a time in a file name is in the master zone
with its offset, so the hour that comes twice in autumn still gives two
names, while the file's content stays in UTC (TIME-004). TIME-T05: command
output names the zone on the 24-hour clock.

Dependencies:
    tests.unit.query.history_testkit: A fleet with one interface graph.

Example:
    $ uv run pytest tests/unit/query/test_master_zone.py
"""

import csv
import io
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest

from tests.unit.query.history_testkit import history, minutes, physical_fleet
from vakr.api.settings import ApiSettings, api_settings_from_config
from vakr.cli.times import shown
from vakr.config import project
from vakr.config.loader import EffectiveConfig
from vakr.domain.timestamps import file_stamp
from vakr.paths import InstallPaths
from vakr.query.export import ExportFormat, export_view
from vakr.query.history_limits import RangePreset
from vakr.query.history_requests import GraphKind, GraphRequest, TimeRange
from vakr.query.settings import QuerySettings, zone_from_config
from vakr.query.text import display_zone, local_time
from vakr.query.zone import DEFAULT_ZONE, zone_name

NEW_YORK = ZoneInfo("America/New_York")
FIRST_0130 = datetime(2026, 11, 1, 5, 30, tzinfo=UTC)
"""01:30 EDT on the day clocks go back."""
SECOND_0130 = FIRST_0130 + timedelta(hours=1)
"""01:30 EST, the same wall time one hour later."""


def test_time_t01_the_setting_alone_names_the_zone(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """TIME-T01, TIME-002: ``time.timezone``, America/New_York by default; the host plays no part.

    Args:
        monkeypatch: Sets the host zone the code must ignore.
        tmp_path: An install root for the API settings.

    Returns:
        None

    Raises:
        None
    """
    monkeypatch.setenv("TZ", "Asia/Tokyo")
    option = project.catalog().option("time.timezone")
    assert option is not None
    assert option.default == DEFAULT_ZONE == "America/New_York"
    assert QuerySettings().timezone == ApiSettings().timezone == DEFAULT_ZONE
    assert zone_from_config(EffectiveConfig({})) == DEFAULT_ZONE
    berlin = EffectiveConfig({"time": {"timezone": "Europe/Berlin"}})
    assert zone_from_config(berlin) == "Europe/Berlin"
    assert (
        api_settings_from_config(berlin, InstallPaths.under(tmp_path)).timezone == "Europe/Berlin"
    )
    assert zone_name("Not/AZone") == zone_name("") == "UTC"  # only unvalidated input gets here
    when = datetime(2026, 12, 10, 19, 3, 22, tzinfo=UTC)
    assert local_time(when, display_zone("")) == "2026-12-10 19:03:22 UTC"  # never Tokyo
    assert local_time(when, display_zone(DEFAULT_ZONE)) == "2026-12-10 14:03:22 EST"
    summer = datetime(2026, 7, 1, 12, 0, tzinfo=UTC)
    assert local_time(summer, display_zone(DEFAULT_ZONE)) == "2026-07-01 08:00:00 EDT"
    assert local_time(when, display_zone("America/Chicago")) == "2026-12-10 13:03:22 CST"


def test_time_t04_file_names_carry_the_master_zone_and_its_offset() -> None:
    """TIME-T04: hirdir's form, and two names for the hour that comes twice.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    assert file_stamp(datetime(2026, 11, 13, 2, 0, tzinfo=UTC), NEW_YORK) == "20261112T210000-0500"
    assert file_stamp(FIRST_0130, NEW_YORK) == "20261101T013000-0400"
    assert file_stamp(SECOND_0130, NEW_YORK) == "20261101T013000-0500"
    assert file_stamp(FIRST_0130, UTC) == "20261101T053000+0000"


def test_time_t04_export_names_use_the_master_zone_and_the_content_stays_utc() -> None:
    """TIME-T04, TIME-004, API-012: the download's name is local; its rows are UTC.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    fleet, _, iface = physical_fleet()
    minutes(fleet, iface, range(5, 0, -1), in_bps=1_000.0)
    hour = GraphRequest(TimeRange(RangePreset.H1))
    graph = history(fleet).interface_graph(iface.id, GraphKind.TRAFFIC, hour)
    assert graph is not None
    shown = replace(graph, window=replace(graph.window, timezone=DEFAULT_ZONE))
    exported = export_view(shown, ExportFormat.CSV)
    assert exported.filename.endswith("-20261020T070000-0400-20261020T080000-0400.csv")
    rows = list(csv.reader(io.StringIO(exported.body.decode())))
    assert rows[1][0] == "2026-10-20T11:55:00Z"


def test_time_t05_cli_text_names_the_zone_on_the_24_hour_clock() -> None:
    """TIME-T05, TIME-003: times, state-file texts, and missing times in command output.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    zone = ZoneInfo(DEFAULT_ZONE)
    assert shown(datetime(2026, 12, 10, 19, 3, 22, tzinfo=UTC), zone) == "2026-12-10 14:03:22 EST"
    assert shown("2026-10-27T11:20:05+00:00", zone) == "2026-10-27 07:20:05 EDT"
    assert shown(None, zone) == "never"
    assert shown(None, zone, "an unknown fork point") == "an unknown fork point"
    assert shown("not a time", zone) == "not a time"
    assert shown("2026-10-27T11:20:05", zone) == "2026-10-27T11:20:05"  # no zone: left as is
