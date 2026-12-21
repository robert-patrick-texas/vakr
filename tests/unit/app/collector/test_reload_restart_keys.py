"""CONF-010, E.52: a reload names each changed option that waits for a restart.

The collector's telemetry store takes its retention when it opens, and a
reload does not open it again. So both retention options are ``restart``
options: a reload that changes one says it needs a restart, and the
retention pass keeps the old horizon until then.

Dependencies:
    vakr.app.collector.reload.

Example:
    $ uv run pytest tests/unit/app/collector/test_reload_restart_keys.py
"""

from vakr.app.collector.reload import restart_changes
from vakr.config.loader import EffectiveConfig


def test_conf010_a_new_retention_waits_for_a_restart() -> None:
    """CONF-010, E.10, E.52: both retention options are named, and an unchanged one is not.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    days = {"native_retention_days": 30, "rollup_retention_days": 400}
    old = EffectiveConfig({"telemetry": days})
    new = EffectiveConfig({"telemetry": {key: 2 * value for key, value in days.items()}})
    assert restart_changes(old, new) == [
        "telemetry.native_retention_days",
        "telemetry.rollup_retention_days",
    ]
    assert restart_changes(old, old) == []
