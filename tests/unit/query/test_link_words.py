"""``vakr status`` and ``vakr tui`` say the state of a port in the API's words (E.56 #7, 12.8).

Dependencies:
    pytest; tests.unit.query.query_testkit, test_interface_links.

Example:
    $ uv run pytest tests/unit/query/test_link_words.py
"""

import re

from tests.unit.query.query_testkit import NOW, Fleet
from tests.unit.query.test_interface_links import HIGH, HOUR, port
from vakr.cli.status_render import render_detail
from vakr.domain.enums import IcmpState, IfAdminStatus
from vakr.query.detail_views import DeviceDetailView
from vakr.tui.columns import INTERFACE_COLUMNS, interface_columns, link_cell
from vakr.tui.device_screen import summary_lines


def view_of(fleet: Fleet, name: str) -> DeviceDetailView:
    """Return a device's screen.

    Args:
        fleet: The stores.
        name: The device.

    Returns:
        DeviceDetailView: The view.

    Raises:
        LookupError: If there is no such device.
    """
    view = fleet.queries().device_detail(name)
    if view is None:
        raise LookupError(name)
    return view


def test_e56_7_the_terminal_says_the_word_the_pair_and_the_ages() -> None:
    """E.56 #7, TUI-005: never a bare pair; how long it is down, and how long ago data passed.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    fleet = Fleet()
    core = fleet.device("core1")
    fleet.poll(core)
    port(fleet, core, "Gi1", traffic=30)
    port(fleet, core, "Gi2", down_for=2 * HOUR, traffic=3 * HOUR, annotation=HIGH)
    port(fleet, core, "Gi3", down_for=HOUR, admin_status=IfAdminStatus.DOWN)
    view = view_of(fleet, "core1")
    table = [line for line in render_detail(view).splitlines() if line.startswith("Gi")]
    lines = {cells[0]: cells[3:6] for cells in (re.split(r"\s{2,}", line) for line in table)}
    assert lines == {"Gi1": ["Up", "—", "30 s"], "Gi2": ["Down (up/down)", "2 h", "3 h"],
                     "Gi3": ["Admin down (down/down)", "1 h", "—"]}  # fmt: skip
    assert "  - last traffic not known: no sample of the last 10 d shows any" in render_detail(view)
    rows = {r.name: r for r in view.interfaces}
    cells = {n: (link_cell(r).plain, str(link_cell(r).style)) for n, r in rows.items()}
    assert cells == {"Gi1": ("Up", "green"), "Gi2": ("Down (up/down)", "bold dark_orange"),
                     "Gi3": ("Admin down (down/down)", "")}  # fmt: skip
    columns = {c.key: c for c in interface_columns(NOW)}
    assert list(columns)[3:6] == ["state", "since", "traffic"]
    assert len(columns) == len(INTERFACE_COLUMNS) + 2
    assert columns["since"].cell(rows["Gi2"]).plain == "2 h"
    assert columns["traffic"].cell(rows["Gi3"]).plain == "—"


def test_e56_7_an_unknown_port_shows_its_last_read_pair() -> None:
    """E.56 #7, TIME-006: the pair stays in sight, and says that it is an old one.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    fleet = Fleet()
    core = fleet.device("core1")
    fleet.poll(core, ago=600)
    port(fleet, core, "Gi1", traffic=600)
    fleet.interface(core, "Gi2")
    view = view_of(fleet, "core1")
    assert "Unknown (last read up/up)" in render_detail(view)
    rows = {r.name: r for r in view.interfaces}
    column = next(c for c in INTERFACE_COLUMNS if c.key == "state")
    assert column.cell(rows["Gi1"]).plain == "Unknown (last read up/up)"
    assert column.cell(rows["Gi1"]).cell_len <= column.max_width
    assert column.cell(rows["Gi2"]).plain == "Unknown"  # it was never read


def test_e56_11_a_device_that_is_down_says_for_how_long() -> None:
    """E.56 #11: beside the status, in ``vakr status DEVICE`` and in the TUI's summary.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    fleet = Fleet()
    core = fleet.device("core1")
    fleet.poll(core, ago=900)
    for ago in range(840, 0, -60):
        fleet.poll(core, ago=ago, icmp=IcmpState.UNREACHABLE, snmp=None)
    view = view_of(fleet, "core1")
    assert render_detail(view).startswith("core1 — ✖ Down for 14 min\n")
    assert "✖ Down for 14 min" in summary_lines(view)[0]
    well = fleet.device("sw1")
    fleet.poll(well)
    assert render_detail(view_of(fleet, "sw1")).startswith("sw1 — ✔ OK\n")
