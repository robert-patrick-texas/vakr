"""Configuration migration 4 to 5: one rate fills the blank direction (META-007, E.41 #18).

Until version 5 one rate alone counted in both directions. Now a blank rate
takes the port speed, so the migration copies the one rate, and a file keeps
its numbers.

Dependencies:
    pytest, tomlkit; vakr.cli.main; the inventory reader; configmerge.

Example:
    $ uv run pytest tests/unit/config/test_circuit_rates_upgrade.py
"""

import pytest
import tomlkit

from vakr.cli.main import main
from vakr.inventory.files import parse_inventory
from vakr.lifecycle.configmerge.migrations import Operation
from vakr.lifecycle.configmerge.operations import apply_operation
from vakr.paths import InstallPaths

HEAD = 'config_version = 4\n[[devices]]\nname = "edge1"\naddress = "192.0.2.10"\n'
ENTRY = '\n[[interface_annotations]]\ndevice = "edge1"\nifname = "{}"\n{}'
ROWS = {  # interface: the rate lines of its entry
    "Gi0/0": "down_mbps = 100  # the carrier's rate\n",
    "Gi0/1": "up_mbps = 40\nport_mbps = 1000\n",
    "Gi0/2": "down_mbps = 200\nup_mbps = 20\n",
    "Gi0/3": "port_mbps = 1000\n",
    "Gi0/4": "sticky = true\n",
}
INVENTORY = HEAD + "".join(ENTRY.format(name, lines) for name, lines in ROWS.items())
M = 1_000_000
RATES = [
    (None, 100 * M, 100 * M),
    (1000 * M, 40 * M, 40 * M),
    (None, 200 * M, 20 * M),
    (1000 * M, None, None),
    (None, None, None),
]


def _rates(text: str) -> list[tuple[int | None, ...]]:
    """Read the port speed and both rates of each entry.

    Args:
        text: An inventory file.

    Returns:
        list[tuple[int | None, ...]]: Port, download and upload, in bit/s.

    Raises:
        None
    """
    found = parse_inventory(text.encode(), "inventory.toml").annotations
    return [(a.port_bps, a.down_bps, a.up_bps) for a in found]


def test_cfgm007_one_rate_fills_the_blank_direction(
    root: InstallPaths, capsys: pytest.CaptureFixture[str]
) -> None:
    """CFGM-002, CFGM-007, E.41 #18: the numbers stay; two rates, or none, stay as they are.

    Args:
        root: Relocated installation.
        capsys: Captures output.

    Returns:
        None

    Raises:
        None
    """
    path = root.config_dir / "inventory.toml"
    path.write_text(INVENTORY)
    assert _rates(INVENTORY) == RATES  # read through the migration
    assert main(["config", "upgrade"]) == 0, capsys.readouterr().err
    now = path.read_text()
    assert _rates(now) == RATES
    assert now == INVENTORY.replace("config_version = 4", "config_version = 5").replace(
        "down_mbps = 100  # the carrier's rate\n",
        "down_mbps = 100  # the carrier's rate\nup_mbps = 100\n",
    ).replace("up_mbps = 40\n", "up_mbps = 40\ndown_mbps = 40\n")


def test_cfgm002_fill_leaves_a_key_that_is_set() -> None:
    """CFGM-002: ``fill`` writes only a missing key, on the line below its source.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    doc = tomlkit.parse("a = 1  # one\nc = 3\n")
    apply_operation(doc, Operation("fill", {"key": "b", "from": "a"}))
    apply_operation(doc, Operation("fill", {"key": "c", "from": "a"}))
    apply_operation(doc, Operation("fill", {"key": "d", "from": "missing"}))
    assert doc.as_string() == "a = 1  # one\nb = 1\nc = 3\n"
