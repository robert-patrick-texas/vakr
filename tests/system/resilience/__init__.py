"""The resilience system-test harness, MVP-ACC-06 (blueprint 27.6, Appendix E.36).

``run.sh`` runs two groups of scenarios side by side (``group.sh``), each with a
systemd node and a simulated fleet of its own in containers. One node goes
through a self-update from the previous release while it collects
(``update.sh``), a service restart, and a host reboot; the other through the
telemetry store unavailable, and an abrupt power loss. ``probe.py``,
``faults.py`` and ``early_gaps.py`` run inside the node with the packaged
interpreter; ``accounting.py`` decides on the host whether any expected poll was
silently lost. See
``docs/development/resilience-tests.md``.

Dependencies:
    None at package level; see each module.

Example:
    $ make resilience-test DEB=dist/vakr_1.4.0_amd64.deb
"""
