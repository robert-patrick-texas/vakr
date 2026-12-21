"""Files outside the configuration directory, and links (CFGM-007, CFGM-T12).

A rollback restores the configuration directory only, and the previous
release's collector does not start on an inventory at a newer version. So
``vakr config upgrade`` leaves such a file alone unless a person asks.

Dependencies:
    pytest; vakr.cli.main; the collector's startup check.

Example:
    $ uv run pytest tests/unit/config/test_outside_files.py
"""

import os
from pathlib import Path

import pytest

from vakr.app.collector.preflight import check_config
from vakr.cli.main import main
from vakr.config import project
from vakr.paths import InstallPaths

OLD = '# one\n[[sites]]\nname = "dal1"\ntimezone = "UTC"  # kept\n'
NEW = '# one\n[[sites]]\nname = "dal1"\ntime_zone = "UTC"  # kept\n'
RULES = '[[interface_policy.rules]]\nname = "a"\nexclude_provider_patterns = ["x"]\n'


@pytest.fixture
def outside(root: InstallPaths, tmp_path: Path) -> Path:
    """Keep the inventory in another directory, as ``inventory.file`` allows.

    Args:
        root: Relocated installation, whose own files are current.
        tmp_path: Holds the other directory.

    Returns:
        Path: The inventory file, at the old version.

    Raises:
        None
    """
    path = tmp_path / "srv/config.toml"  # the worst name it could have
    path.parent.mkdir()
    path.write_text(OLD)
    (root.config_dir / "conf.d/10-inventory.toml").write_text(
        f'config_version = 2\n[inventory]\nfile = "{path}"\n'
    )
    return path


def test_cfgm_t12_an_inventory_outside_is_not_opened_or_rewritten(
    root: InstallPaths, outside: Path, capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:  # fmt: skip
    """CFGM-T12: the upgrade says so in one line, and the collector still starts on the old file.

    Args:
        root: Relocated installation.
        outside: The inventory.
        capsys: Captures output.
        monkeypatch: Fails the test when the upgrade opens the file.

    Returns:
        None

    Raises:
        None
    """
    real = os.open

    def guarded(path: str | Path, *args: int, **kwargs: int) -> int:
        """Open a file that is not the inventory.

        Args:
            path: The file.
            *args: Flags and mode.
            **kwargs: The same, by name.

        Returns:
            int: The descriptor.

        Raises:
            AssertionError: For the inventory.
        """
        assert str(path) != str(outside), "the upgrade opened a file outside /etc/vakr"
        return real(path, *args, **kwargs)

    for argv in (["--dry-run"], []):
        with monkeypatch.context() as patched:
            patched.setattr(os, "open", guarded)
            assert main(["config", "upgrade", *argv]) == 0
        out = capsys.readouterr().out
        (note,) = [line for line in out.splitlines() if line.startswith("note: ") and "srv" in line]
        assert note == (
            f"note: {outside} is outside {root.config_dir}, so it was not checked or upgraded; "
            "vakr reads an older file as it is. To rewrite it, run "
            "`vakr config upgrade --include-outside`"
        )
    assert outside.read_text() == OLD
    check_config(root.config_dir)
    assert main(["config", "validate"]) == 0
    assert (
        f"note: {outside} is at config_version 1; run `vakr config upgrade --include-outside`\n"
        in capsys.readouterr().out
    )


def test_cfgm_t12_a_person_can_ask_for_it(
    root: InstallPaths, outside: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """CFGM-T12: ``--include-outside`` rewrites it; its backup cannot replace ``config.toml``'s.

    Args:
        root: Relocated installation.
        outside: The inventory.
        capsys: Captures output.

    Returns:
        None

    Raises:
        None
    """
    (root.config_dir / "inventory.toml").write_text("not read\n")
    (root.config_dir / "config.toml").write_text("config_version = 2  # main\n")
    assert main(["config", "upgrade", "--include-outside"]) == 0
    assert "note: " + str(outside) not in capsys.readouterr().out
    assert outside.read_text() == f"config_version = 5\n\n{NEW}"
    (backup,) = (root.state_dir / "config-backups").iterdir()
    assert (backup / outside.relative_to("/")).read_text() == OLD
    assert (backup / "config.toml").read_text() == "config_version = 2  # main\n"


@pytest.mark.parametrize(
    ("name", "old", "new"),
    [
        ("inventory.toml", OLD, f"config_version = 5\n\n{NEW}"),
        ("policies.toml", RULES, "config_version = 5\n\n" + RULES.replace("provider", "carrier")),
        ("config.toml", "config_version = 2\n", "config_version = 5\n"),
    ],
)
def test_cfgm_t12_a_link_stays_and_only_a_file_inside_is_rewritten(
    root: InstallPaths, tmp_path: Path, capsys: pytest.CaptureFixture[str],
    name: str, old: str, new: str,
) -> None:  # fmt: skip
    """CFGM-T12: the upgrade writes through a link, and treats one that leads outside as outside.

    Args:
        root: Relocated installation.
        tmp_path: Holds a directory outside the configuration.
        capsys: Captures output.
        name: The linked file.
        old: Its content.
        new: Its content after the upgrade.

    Returns:
        None

    Raises:
        None
    """
    link = root.config_dir / name
    for directory, options, expected in (
        (root.config_dir / "shared", [], new),
        (tmp_path / "repo", [], old),
        (tmp_path / "repo", ["--include-outside"], new),
    ):
        directory.mkdir(exist_ok=True)
        target = directory / name
        target.write_text(old)
        link.unlink(missing_ok=True)
        link.symlink_to(target)
        assert main(["config", "upgrade", *options]) == 0
        out = capsys.readouterr().out
        assert (f"note: {link} is outside" in out) == (expected == old)
        assert (link.is_symlink(), target.read_text()) == (True, expected)


def test_config_validate_notes_old_files_of_records(
    root: InstallPaths, capsys: pytest.CaptureFixture[str]
) -> None:
    """CFGM-007: an older inventory or rules file is noted as an older ``config.toml`` is.

    Args:
        root: Relocated installation.
        capsys: Captures output.

    Returns:
        None

    Raises:
        None
    """
    inventory, policies = (root.config_dir / n for n in ("inventory.toml", "policies.toml"))
    inventory.write_text(OLD)
    policies.write_text(f"config_version = 2\n{RULES}")
    assert main(["config", "validate"]) == 0
    out = capsys.readouterr().out
    assert f"note: {inventory} is at config_version 1; run `vakr config upgrade`\n" in out
    assert f"note: {policies} is at config_version 2; run `vakr config upgrade`\n" in out
    assert main(["config", "upgrade"]) == 0
    capsys.readouterr()
    assert main(["config", "validate"]) == 0
    assert "config_version 1" not in (after := capsys.readouterr().out)
    assert "config_version 2" not in after


def test_config_upgrade_refuses_an_inventory_file_that_is_not_text(
    root: InstallPaths, capsys: pytest.CaptureFixture[str]
) -> None:
    """CFGM-002, CONF-009: ``file = 5`` is refused with 78 and a message, never a traceback.

    Args:
        root: Relocated installation.
        capsys: Captures output.

    Returns:
        None

    Raises:
        None
    """
    version = project.catalog().config_version
    drop_in = root.config_dir / "conf.d/10-inventory.toml"
    drop_in.write_text(f"config_version = {version}\n[inventory]\nfile = 5\n")
    assert main(["config", "validate"]) == 78
    refused = capsys.readouterr().err
    assert main(["config", "upgrade"]) == 78
    err = capsys.readouterr().err
    assert "config upgrade refused, operator files unchanged" in err
    assert f"{drop_in}:3: inventory.file" in refused
    assert f"{drop_in}:3: inventory.file" in err


def test_config_validate_checks_the_inventory_of_the_folder_it_is_given(
    root: InstallPaths, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """CONF-009, E.26 #5: ``--config-dir DIR`` checks DIR's inventory, never the installed one.

    Args:
        root: Relocated installation.
        tmp_path: Holds the other folder.
        capsys: Captures output.

    Returns:
        None

    Raises:
        None
    """
    denied = '[[devices]]\nname = "edge1"\naddress = "169.254.169.254"\n'
    other = tmp_path / "candidate"
    other.mkdir()
    (other / "config.toml").write_text(project.template_text())
    (root.config_dir / "inventory.toml").write_text(denied)
    assert main(["config", "validate"]) == 78
    assert main(["config", "validate", "--config-dir", str(other)]) == 0
    (other / "inventory.toml").write_text(denied)
    capsys.readouterr()
    assert main(["config", "validate", "--config-dir", str(other)]) == 78
    assert f"{other / 'inventory.toml'}:3: devices[0].address" in capsys.readouterr().err  # E.50
