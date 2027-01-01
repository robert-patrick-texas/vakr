"""Run one ``vakr`` command that takes a stopped collector as gone after seconds (MPOS-T11, T12).

vakr takes a collector as gone when its last report is 10 minutes old, and no option changes that
(Appendix E.89). A system test can't wait that long three times. So the harness runs the two
commands that look at it, ``collector retire`` and ``collector add``, through this script, as a unit
test passes its own times. The services of the nodes are as they are in production.

Dependencies:
    vakr.cli.main, vakr.inventory.collector_list: The command, and the time.

Safety:
    Changes this one process alone.

Example:
    $ /opt/vakr/venv/bin/python /mpos/soon.py collector retire west
"""

import sys
from datetime import timedelta

from vakr.cli.main import main
from vakr.inventory import collector_list

GONE = timedelta(seconds=5)

if __name__ == "__main__":
    collector_list.REPORTS_WITHIN = GONE
    sys.exit(main(sys.argv[1:]))
