"""CONF-010, E.52, E.55: what a reload applies, what waits for a restart, and what the log says.

A reload names each changed option in ``collector.reloaded``, by key and never
by value. A ``restart`` option keeps the value the collector runs with until a
restart, so a shorter retention or another primary never counts early. Each
``live`` option takes effect at the reload, and none deletes stored data.

Dependencies:
    vakr.app.collector.reload; a relocated install for the running service.

Example:
    $ uv run pytest tests/unit/app/collector/test_reload_restart_keys.py
"""

import asyncio
import threading
import time
from pathlib import Path

import pytest

from tests.integration.collector.collector_lab import make_root
from vakr.app.collector import preflight
from vakr.app.collector.build import build_parts
from vakr.app.collector.reload import build_reload, reload_text
from vakr.app.collector.rollup_job import collector_job
from vakr.app.collector.service import CollectorService
from vakr.config import project
from vakr.config.loader import EffectiveConfig
from vakr.lifecycle.configmerge import LoadResult

REVIEWED = {
    "update": {"repository", "channel", "hold_version", "health_settle_seconds"},
    "network": {"tls_strict_x509"},
    "interface_classification": {"use_default_keywords", "keywords"},
    "polling": {"default_interval", "reachability_strategy"},
    "icmp": {"probes", "spacing", "timeout", "impaired_loss_percent", "impaired_rtt_ms"},
    "snmp": {"port", "source_ipv4", "source_ipv6", "timeout", "retries", "max_varbinds",
             "max_repetitions", "max_walk_rows", "mtu", "rediscovery_interval",
             "capability_reprobe_interval"},
    "inventory": {"file"},
    "inventory.source": {"bundle", "audience", "token", "report_token", "default_credential",
                         "apply", "auto_stop_percent"},
    "security": {"allowed_target_cidrs", "denied_target_addresses", "allow_loopback_targets"},
    "rates": {"max_gap_intervals", "plausibility_factor"},
}  # fmt: skip
"""The ``live`` options, by table: a person checked that a reload deletes nothing with each."""

SETTINGS: dict[str, object] = {
    "polling.default_interval": "120s",
    "polling.reachability_strategy": "snmp_fallback",
    "icmp.probes": 7,
    "icmp.spacing": "300ms",
    "icmp.timeout": "2s",
    "icmp.impaired_loss_percent": 20.0,
    "icmp.impaired_rtt_ms": 50.0,
    "snmp.port": 1161,
    "snmp.source_ipv4": "192.0.2.77",
    "snmp.source_ipv6": "2001:db8::77",
    "snmp.timeout": "3s",
    "snmp.retries": 2,
    "snmp.max_varbinds": 20,
    "snmp.max_repetitions": 10,
    "snmp.mtu": 1280,
    "snmp.max_walk_rows": 5000,
    "snmp.rediscovery_interval": "12h",
    "snmp.capability_reprobe_interval": "3d",
    "security.allowed_target_cidrs": ["198.51.100.0/24"],
    "security.denied_target_addresses": ["198.51.100.7/32"],
    "security.allow_loopback_targets": True,
    "rates.max_gap_intervals": 4.0,
    "rates.plausibility_factor": 1.5,
}
"""A new value of each ``live`` option that the collector polls and discovers with."""


def options(**changes: object) -> EffectiveConfig:
    """Build a full configuration: the packaged defaults with some options changed.

    Args:
        **changes: New values by option key.

    Returns:
        EffectiveConfig: The configuration.

    Raises:
        None
    """
    values = {option.key: option.default for option in project.catalog().options}
    return EffectiveConfig(LoadResult(values | changes).nested())


def test_conf010_a_new_retention_waits_for_a_restart() -> None:
    """CONF-010, E.10, E.52: both retention options wait, and keep the running value.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    shorter = {"telemetry.native_retention_days": 7, "telemetry.rollup_retention_days": 90}
    loaded = build_reload(options(), options(**shorter))
    assert (loaded.applied, loaded.waiting) == ((), tuple(shorter))
    assert [loaded.config.get(key) for key in shorter] == [30, 400]


def test_conf010_no_live_option_deletes_stored_data() -> None:
    """CONF-010, E.55 #3: the class ``restart`` is the refusal, so each ``live`` option is reviewed.

    Before you add an option to ``REVIEWED``, check that a reload that changes it
    deletes or shortens no stored data. If it does, it is a ``restart`` option.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    live = {option.key for option in project.catalog().options if option.reload == "live"}
    assert live == {f"{table}.{name}" for table, names in REVIEWED.items() for name in names}


def test_conf010_each_live_setting_of_the_collector_takes_effect() -> None:
    """CONF-010, E.55: a reload that changes one ``live`` setting gives new settings, and says so.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    tables = ("polling", "icmp", "snmp", "security", "rates")
    assert SETTINGS.keys() == {f"{table}.{name}" for table in tables for name in REVIEWED[table]}
    old = options()
    before = build_reload(old, old)
    for key, value in SETTINGS.items():
        after = build_reload(old, options(**{key: value}))
        assert (after.applied, after.waiting) == ((key,), ())
        assert (before.icmp, before.snmp, before.rates, before.scheduler) != (
            after.icmp, after.snmp, after.rates, after.scheduler,
        ), key  # fmt: skip


def test_conf010_the_line_names_keys_in_catalog_order_and_no_value() -> None:
    """CONF-010, SEC-003, E.55 #2: one line with every changed key fits, whatever changed.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    changes = SETTINGS | {"scheduler.workers": 7, "network.https_proxy": "http://192.0.2.88:3128"}
    loaded = build_reload(options(), options(**dict(reversed(changes.items()))))
    keys = [option.key for option in project.catalog().options]
    assert list(loaded.applied) == [key for key in keys if key in SETTINGS]
    assert loaded.waiting == ("network.https_proxy", "scheduler.workers")
    text = reload_text(loaded.applied, loaded.waiting)
    assert "192.0.2." not in text
    assert "198.51.100." not in text
    assert text.endswith("; needs a restart: network.https_proxy, scheduler.workers")
    assert reload_text((), ()) == "configuration reloaded; no option changed"
    assert len(reload_text(keys, ())) < 4096


def test_conf010_a_restart_option_waits_at_each_reload_until_the_restart(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    """CONF-010, E.55 #4: a running service uses the old value, and every later reload says so.

    Before, the first reload replaced the whole configuration. The next one then
    forgot the option, and a peer pulled from a new primary before any restart.

    Args:
        tmp_path: Test directory.
        caplog: Captures the log.

    Returns:
        None

    Raises:
        None
    """
    paths = make_root(tmp_path, 161)
    dropin = paths.config_dir / "conf.d" / "10-test.toml"
    dropin.parent.mkdir()
    waits = '[node]\npeer_url = "https://vakr-west.example.net"\n[scheduler]\nworkers = 7\n'

    async def scenario() -> None:
        """Reload five times without running the loop.

        Args:
            None

        Returns:
            None

        Raises:
            None
        """
        parts = await build_parts(paths)
        service = CollectorService(parts)
        workers = parts.config.get("scheduler.workers")
        job = collector_job(parts, service.clock, service.ingester)
        for text in (waits, waits + "[rates]\nmax_gap_intervals = 4.0\n", waits):
            dropin.write_text(text)
            assert await service.reload()
            assert service.parts.config.get("node.peer_url") == ""
            assert service.parts.config.get("scheduler.workers") == workers
            assert service.parts.scheduler.workers == workers
        dropin.write_text('[polling]\ndefault_interval = "300s"\n')
        assert await service.reload()
        assert job._settings.fallback_interval_s() == 300  # RET-009: the expected samples follow
        assert await service.reload()
        await parts.spool.close()
        await parts.close()

    caplog.set_level("INFO", logger="vakr.app.collector.reload")
    asyncio.run(scenario())
    said = [r.getMessage().removeprefix("configuration reloaded; ") for r in caplog.records]
    waiting = "needs a restart: node.peer_url, scheduler.workers"
    assert said == [
        waiting,
        f"applied: rates.max_gap_intervals; {waiting}",
        f"applied: rates.max_gap_intervals; {waiting}",
        "applied: polling.default_interval",
        "no option changed",
    ]
    assert {getattr(r, "event_id", "") for r in caplog.records} == {"collector.reloaded"}


def test_cfg003_invalid_rules_refuse_the_whole_reload(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    """CFG-003, CONF-003, E.55 #1: the options and ``policies.toml`` change together or not at all.

    Before, the options applied while the rules and the keywords stayed.

    Args:
        tmp_path: Test directory.
        caplog: Captures the log.

    Returns:
        None

    Raises:
        None
    """
    paths = make_root(tmp_path, 161)
    rules = paths.config_dir / "policies.toml"

    async def scenario() -> None:
        """Reload with a broken rules file, then with a sound one.

        Args:
            None

        Returns:
            None

        Raises:
            None
        """
        parts = await build_parts(paths)
        service = CollectorService(parts)
        running, rates = parts.config, service.snmp_step.rates
        dropin = paths.config_dir / "conf.d" / "10-test.toml"
        dropin.parent.mkdir()
        dropin.write_text('[[interface_classification.keywords]]\nkeyword = "TRANSIT"\n'
                          'tag = "transit"\n[rates]\nmax_gap_intervals = 4.0\n')  # fmt: skip
        rules.write_text("[[interface_policy.rules]]\n" * 7)
        assert not await service.reload()
        assert parts.config is running
        assert service.snmp_step.rates is rates
        rules.write_text("")
        assert await service.reload()
        assert service.snmp_step.rates.max_gap_intervals == 4.0
        await parts.spool.close()
        await parts.close()

    caplog.set_level("INFO", logger="vakr.app.collector.reload")
    asyncio.run(scenario())
    (event, refused), applied = (
        (getattr(r, "event_id", ""), r.getMessage()) for r in caplog.records
    )
    assert event == "collector.reload_refused"
    assert "the running configuration stays: policies: invalid collection rules: " in refused
    assert f"{rules}:1: interface_policy.rules[0]" in refused
    assert refused.endswith(" more); run `vakr policy validate`")  # bounded, as at the start
    assert applied == (
        "collector.reloaded",
        "configuration reloaded; applied: interface_classification.keywords, "
        "rates.max_gap_intervals",
    )


def test_conf003_reloads_run_in_turn(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """CONF-003: two reloads close together end with the files as they were read last.

    Before, both ran at once, so a first one that took longer put its older
    values over the newer ones.

    Args:
        tmp_path: Test directory.
        monkeypatch: Holds the first reload back once it has read the files.

    Returns:
        None

    Raises:
        None
    """
    paths = make_root(tmp_path, 161)
    dropin = paths.config_dir / "conf.d" / "10-test.toml"
    dropin.parent.mkdir()
    read, overtaken, load = threading.Event(), threading.Event(), preflight.check_config

    def slow_first(config_dir: Path) -> EffectiveConfig:
        """Load the files; the first caller then waits for a second one to overtake it.

        Args:
            config_dir: The configuration directory.

        Returns:
            EffectiveConfig: The configuration as read.

        Raises:
            None
        """
        found = load(config_dir)
        if read.is_set():
            overtaken.set()
        else:
            read.set()
            if overtaken.wait(0.2):  # in turn, no second one comes
                time.sleep(0.05)
        return found

    async def scenario() -> None:
        """Send two reloads, with an edit between them.

        Args:
            None

        Returns:
            None

        Raises:
            None
        """
        parts = await build_parts(paths)
        service = CollectorService(parts)
        monkeypatch.setattr(preflight, "check_config", slow_first)
        dropin.write_text("[rates]\nmax_gap_intervals = 4.0\n")
        service.request_reload()
        assert await asyncio.to_thread(read.wait, 10)
        dropin.write_text("[rates]\nmax_gap_intervals = 5.0\n")
        service.request_reload()
        await asyncio.gather(*service.reloads)
        assert parts.config.get("rates.max_gap_intervals") == 5.0
        await parts.spool.close()
        await parts.close()

    asyncio.run(scenario())
