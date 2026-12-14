"""The names of vakr's systemd units, for every command that restarts or watches them.

The files are in ``packaging/systemd``. ``vakr.target`` starts and stops the
services; the update timer stands apart, because an update restarts the
target, and so does the inventory timer, which needs no restart. A packaging
test compares the names with the files.

Dependencies:
    None.

Safety:
    Constants only.

Example:
    >>> UNITS
    ('vakr-collector.service', 'vakr-api.service')
"""

SYSTEMCTL = "/usr/bin/systemctl"
COLLECTOR = "vakr-collector.service"
API = "vakr-api.service"
UNITS = (COLLECTOR, API)
"""The services of ``vakr.target``: what collects and what serves."""

UPDATE_SERVICE = "vakr-update.service"
UPDATE_TIMER = "vakr-update.timer"
INVENTORY_SERVICE = "vakr-inventory.service"
INVENTORY_TIMER = "vakr-inventory.timer"
EX_CONFIG = 78
"""Exit status of a failed startup check; systemd does not try again (E.27)."""
