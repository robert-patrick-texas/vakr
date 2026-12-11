# Copyright 2026 Robert Patrick
# SPDX-License-Identifier: Apache-2.0
"""A pytest plugin that testrun loads into each run, so its processes exit at once.

When a pytest process ends, the Python interpreter collects the garbage of
every object the tests left. On a suite of a few thousand tests that took
each pytest-xdist worker more than a second, and the run waits for the
slowest worker to exit. Freezing
the garbage collector at exit skips that pass. The process ends right after,
so the operating system frees the memory instead.

Dependencies:
    atexit, gc: Freeze the garbage collector when the interpreter exits.

Safety:
    The freeze runs at interpreter exit: after every test, report, and
    pytest's own garbage collection, which reports exceptions raised in
    finalizers. It changes no test and no result.

Example:
    $ python -m pytest -p testrun_plugin -n 8
"""

import atexit
import gc


def pytest_configure() -> None:
    """Freeze the garbage collector when this process exits.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    atexit.register(gc.freeze)
