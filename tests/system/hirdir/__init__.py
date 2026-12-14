"""The system test of vakr with the real hirdir, CFG-025 (blueprint E.43, ADR-037).

``run.sh`` starts hirdir, a pair of vakr nodes and a simulated fleet in
containers. It joins a vakr that runs already to hirdir, and then changes
hirdir's inventory as people would. ``inv.py`` is what those people do in
hirdir; ``fleet.py`` writes the simulated devices on the host.
See ``docs/development/hirdir-tests.md``.

Dependencies:
    None at package level; see each module.

Example:
    $ make hirdir-test HIRDIR_DEB=../../hirdir/hirdir/dist/hirdir_0.9.23_amd64.deb
"""
