"""What the field kit collects names no region, site, carrier, circuit, or operator: FIELD-005.

The kit maps device names and addresses to pseudonyms. It knows nothing of a
region, a circuit or what hirdir says of a device (META-016), so no command
that it runs may print one. The commands
come from the kit's own configuration, and run here on a node whose records
carry a marker in each such field.

Dependencies:
    pytest; tools/fieldkit/fieldkit.toml; vakr.cli.

Example:
    $ uv run pytest tests/unit/test_fieldkit_commands.py
"""

import contextlib
import tomllib
from pathlib import Path
from uuid import UUID

import pytest

from tests.contract import contract_samples as s
from tests.unit.adapters.sqlite.sqlite_testkit import raw_write
from tests.unit.test_cmd_acceptance import seed
from vakr.adapters.sqlite.metadata import METADATA_FILE, SqliteMetadataStore, sqlite_uow_factory
from vakr.cli.main import main
from vakr.domain.interfaces import InterfaceAnnotation
from vakr.domain.paging import PageRequest

KIT = tomllib.loads(
    (Path(__file__).parents[2] / "tools/fieldkit/fieldkit.toml").read_text(encoding="utf-8")
)["fieldkit"]
COMMANDS = [*KIT["app"]["commands"],
            [*KIT["acceptance"]["command"], "--window", "2h", "--limit", "1000"]]  # fmt: skip
HID = "0193a8e2-6c1f-7a10-8b2c-3d4e5f001001"
MARKERS = ("MARK-REGION", "MARK-SITE", "MARK-CODE", "MARK-CARRIER", "MARK-CKT", "MARK-ENT",
           "MARK-HOST", "MARK-FQDN", "MARK-OPERATOR", HID)  # fmt: skip


@pytest.fixture
def node(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Set up a node with two hours of polls, and a marker in each field and in the file.

    Args:
        tmp_path: Install root.
        monkeypatch: Sets ``VAKR_ROOT``.

    Returns:
        Path: The install root.

    Raises:
        None
    """
    monkeypatch.setenv("VAKR_ROOT", str(tmp_path))
    state = tmp_path / "var/lib/vakr"
    state.mkdir(parents=True)
    seed(state)
    region = s.region("MARK-REGION")
    site = s.site("MARK-SITE", code="MARK-CODE", region_id=region.id)
    note = InterfaceAnnotation(is_wan_circuit=True, carrier="MARK-CARRIER",
                               carrier_circuit_id="MARK-CKT", enterprise_circuit_id="MARK-ENT",
                               site_override=site.id)  # fmt: skip
    store = SqliteMetadataStore(state / METADATA_FILE)
    with sqlite_uow_factory(store)() as uow:
        uow.regions.add(region)
        uow.sites.add(site)
        device = uow.devices.list_page(PageRequest()).items[0]
        uow.interfaces.add(s.interface(device.id, "Gi9/9", annotation=note))
        uow.commit()
    store.close()
    raw_write(state / METADATA_FILE, "UPDATE device SET hid = ?, hostname = 'MARK-HOST', "
              "fqdn = 'MARK-FQDN', operator = 'MARK-OPERATOR' WHERE id = ?",
              (UUID(HID).bytes, device.id.bytes))  # fmt: skip
    etc = tmp_path / "etc/vakr"
    etc.mkdir(parents=True)
    (etc / "inventory.toml").write_text(
        'config_version = 3\n[[regions]]\nname = "MARK-REGION"\n[[sites]]\nname = "MARK-SITE"\n'
        'code = "MARK-CODE"\nregion = "MARK-REGION"\n'
    )
    return tmp_path


@pytest.mark.parametrize("argv", COMMANDS, ids=" ".join)
def test_field005_no_command_of_the_kit_prints_a_place_or_a_circuit(
    node: Path, capsys: pytest.CaptureFixture[str], argv: list[str]
) -> None:
    """FIELD-005: each command prints something, and none of the markers.

    Args:
        node: The node.
        capsys: Captures output.
        argv: A command that the kit runs.

    Returns:
        None

    Raises:
        None
    """
    with contextlib.suppress(SystemExit):  # ``--version`` exits by itself
        main(argv)
    output = "".join(capsys.readouterr())
    assert output.strip(), node
    assert [m for m in MARKERS if m in output] == []
