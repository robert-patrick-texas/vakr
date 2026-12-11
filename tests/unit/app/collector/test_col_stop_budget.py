"""The longest stop fits the collector unit's stop timeout (SVC-T06, SVC-003, 16.4 step 9).

systemd kills the collector when its stop takes longer than the unit's
``TimeoutStopSec``. A stop takes ``scheduler.shutdown_grace`` plus the stop
budget (Appendix E.27, "Shutdown budget"). So the option's maximum plus the
budget must stay below the timeout. The test reads each number where it is
set, so none of them can change alone (E.27 decision 18).

Dependencies:
    vakr.config.project: The option catalog.
    vakr.app.collector.timings: The stop budget.

Example:
    $ uv run pytest tests/unit/app/collector/test_col_stop_budget.py
"""

import re
from pathlib import Path

from vakr.app.collector.timings import ServiceTimings
from vakr.config import project

UNIT = Path(__file__).resolve().parents[4] / "packaging/systemd/vakr-collector.service"


def test_svc_t06_the_longest_stop_fits_the_unit_stop_timeout() -> None:
    """SVC-T06, SVC-003, E.27: the largest valid grace plus the stop budget ends before the kill.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    option = project.catalog().option("scheduler.shutdown_grace")
    assert option is not None
    longest_grace_s = option.spec.maximum
    assert longest_grace_s is not None  # an unbounded grace can always outlast the timeout
    timeout = re.search(r"^TimeoutStopSec=(\d+)s$", UNIT.read_text(encoding="utf-8"), re.M)
    assert timeout is not None, "write TimeoutStopSec in whole seconds, such as 120s"
    assert longest_grace_s + ServiceTimings().stop_budget_s < int(timeout[1])
