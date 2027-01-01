"""Run one ``vakr`` command that takes late records as settled after seconds (MVP-ACC-10, E.92).

``vakr acceptance gaps`` judges a window that ends five minutes before now, so a record that is
still in the spool is not taken for a gap (Appendix E.35). No option changes that. The harness of
the resilience test has already waited for the newest records: its accounting reads the store 45 s
after its own window ends. So it runs the report through this script, as a unit test passes its own
times, and does not wait out the five minutes. The report, its rules and its evidence are those of
the package under test.

A shorter time can only show more gaps, never fewer: the window ends later, and a record that is
still on its way counts as missing. So this can fail a good run and can't pass a bad one.

Dependencies:
    vakr.cli.main, vakr.query.acceptance: The command, and the time.

Safety:
    Read-only. Changes this one process alone. Stops when the package has no such time, because the
    report would then end five minutes ago and leave out the last scenario.

Example:
    $ /opt/vakr/venv/bin/python /acc06/early_gaps.py 45 acceptance gaps --window 1h
"""

import sys
from datetime import timedelta

from vakr.cli.main import main
from vakr.query import acceptance


def run(seconds: int, argv: list[str]) -> int:
    """Run ``vakr`` with the reports' settle time set to ``seconds``.

    Args:
        seconds: How long before now the judged window ends.
        argv: The arguments of ``vakr``.

    Returns:
        int: The command's exit status.

    Raises:
        SystemExit: If the package's reports have no settle time to change.
    """
    if not isinstance(getattr(acceptance, "SETTLE", None), timedelta):
        raise SystemExit("early_gaps: vakr.query.acceptance has no SETTLE; correct this script")
    acceptance.SETTLE = timedelta(seconds=seconds)
    return main(argv)


if __name__ == "__main__":
    sys.exit(run(int(sys.argv[1]), sys.argv[2:]))
